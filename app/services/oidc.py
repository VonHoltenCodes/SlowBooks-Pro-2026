"""Server-side OpenID Connect configuration and authorization."""

import importlib
import os
import json
from app.models.users import VALID_ROLES
from urllib.parse import urlsplit
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Config:
    issuer: str
    client_id: str
    secret: str = field(repr=False)
    redirect: str
    scopes: str
    claim: str
    lifetime: int
    label: str
    mapping: dict[str, str]

    def __post_init__(self):
        for url in (self.issuer, self.redirect):
            u = urlsplit(url)
            if (
                u.scheme != "https"
                or not u.hostname
                or u.username is not None
                or u.query
                or u.fragment
            ):
                raise ValueError(
                    "OIDC requires HTTPS URLs without credentials, query or fragment"
                )
        if (
            not self.client_id.strip()
            or not self.secret.strip()
            or not self.claim.strip()
            or self.lifetime <= 0
            or "openid" not in self.scopes.split()
            or not self.redirect.endswith("/api/auth/oidc/callback")
        ):
            raise ValueError("Invalid OIDC client, scopes, callback, claim or lifetime")


def settings():
    if os.getenv("OIDC_ENABLED", "false").lower() != "true":
        return None
    return Config(
        os.environ["OIDC_ISSUER"],
        os.environ["OIDC_CLIENT_ID"],
        os.environ["OIDC_CLIENT_SECRET"],
        os.environ["OIDC_REDIRECT_URI"],
        os.getenv("OIDC_SCOPES", "openid profile email groups"),
        os.getenv("OIDC_GROUPS_CLAIM", "groups"),
        int(os.getenv("OIDC_SESSION_MAX_AGE_SECONDS", "3600")),
        os.getenv("OIDC_BUTTON_LABEL", "Sign in with SSO"),
        parse_mapping(os.environ["OIDC_GROUP_ROLE_MAP"]),
    )


# joserfc first: Authlib needs it too, so its absence would read as Authlib's
_LIBRARIES = (
    ("joserfc", ("joserfc.jwt", "joserfc.jwk")),
    ("Authlib", ("authlib.oidc.core", "authlib.integrations.httpx_client")),
)


def require_libraries():
    """Refuse to start rather than fail at the first person's sign-in."""
    for package, modules in _LIBRARIES:
        try:
            for module in modules:
                importlib.import_module(module)
        except ImportError:
            raise RuntimeError(
                f"FATAL: OIDC_ENABLED is true but the {package} package is missing "
                "or cannot be loaded; install it from requirements.txt, or set "
                "OIDC_ENABLED=false, and start SlowBooks Pro again."
            ) from None


def validate_server(https, multiple):
    if not settings():
        return
    if not https or multiple:
        raise ValueError("OIDC requires FORCE_HTTPS and one company")
    require_libraries()


def parse_mapping(raw):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("Repeated OIDC group")
        return dict(pairs)

    mapping = json.loads(raw, object_pairs_hook=unique)
    if (
        not isinstance(mapping, dict)
        or not mapping
        or any(not k.strip() or v not in VALID_ROLES for k, v in mapping.items())
    ):
        raise ValueError("Expected a nonempty OIDC group to role mapping")
    return mapping


def mapped_role(config, claims):
    groups = claims.get(config.claim)
    if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
        return None
    roles = {config.mapping[g] for g in groups if g in config.mapping}
    return roles.pop() if len(roles) == 1 else None


def can_sign_in_here(user):
    """The provider that vouched for this user is the one in use now."""
    cfg = settings()
    return bool(cfg and user.oidc_issuer == cfg.issuer)


def current_session(session, user, now):
    cfg = settings()
    started = session.get("oidc_started")
    return bool(
        cfg
        and started
        and 0 <= now - started < cfg.lifetime
        and can_sign_in_here(user)
        and session.get("oidc_issuer") == cfg.issuer
    )

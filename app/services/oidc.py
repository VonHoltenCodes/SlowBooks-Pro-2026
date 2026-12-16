"""Server-side OpenID Connect configuration and authorization."""

import os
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
    )

"""Made-up credentials for tests, generated each run.

Nothing that looks like a key, a token or a password is written in this
repository, a made-up one included: a scanner cannot tell it from a real
one, and neither can the next reader.
"""

import secrets


def _word(n: int = 24) -> str:
    return secrets.token_hex(n // 2)


def stripe_key(kind: str = "sk", mode: str = "test") -> str:
    """A Stripe key by its shape: sk, rk or pk, test or live."""
    return f"{kind}_{mode}_{_word()}"


def signing_secret() -> str:
    return "whsec_" + _word()


def password() -> str:
    return secrets.token_urlsafe(12)

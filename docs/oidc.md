# Sign in through OpenID Connect

Single sign-on is for the server edition of SlowBooks Pro: one company on an
HTTPS server with FORCE_HTTPS=true. It is off until you turn it on, and an
install without it is unchanged. Multi-factor sign-in is your identity
provider's job: SlowBooks Pro accepts the provider's answer and asks for no
second factor of its own.

Turning it on needs two Python packages, Authlib and joserfc. Both are in
`requirements.txt`, so a normal install has them. If one is missing while
OIDC_ENABLED=true, the server refuses to start and names it.

Back up the company, finish local setup and verify a local administrator can
sign in before enabling SSO. Keep that account available for recovery: while
SSO is on, one administrator with a password and no end date must remain. The
host still needs its usual key to open an encrypted company. Desktop and
multi-company SSO are unsupported.

## Connect the identity provider

1. Register a confidential web client with authorization code flow, S256 PKCE
   and client_secret_basic. Register exactly the public HTTPS callback URL
   ending in `/api/auth/oidc/callback`. Suppress query strings on this path
   in proxy and trace logs. They contain short-lived authorization codes.
2. Configure the provider to include complete LDAP group membership in the
   signed ID token as an array of strings. Use provider-controlled values
   that members cannot edit. Resolve nested memberships at the provider.
   Supported signing algorithms are RS256, ES256 and PS256.
3. Copy the OIDC settings from `.env.example` into the server environment.
   Use the exact discovery issuer, the registered client ID, secret and URL.
   Keep secrets out of version control. Adjust scopes if the provider uses a
   custom scope or includes groups by default. Keep the openid scope.
4. Set OIDC_GROUPS_CLAIM to the top-level claim name. Map exact, case-sensitive
   group values (including any paths) in OIDC_GROUP_ROLE_MAP. Valid roles are
   admin, bookkeeper, accountant and readonly. Unrelated groups are ignored.
   Missing, malformed, unmatched or conflicting roles deny access. Multiple
   matches for the same role are fine. Start with a readonly test group.
5. Set OIDC_ENABLED=true and restart all workers with the same settings and
   SESSION_SECRET_KEY. For Docker Compose, put the OIDC variables in a private
   file named oidc.env and include this override with your existing Compose
   files using an additional `-f compose.oidc.yml` before `up -d`.

```yaml
services:
  slowbooks:
    env_file:
      - ./oidc.env
```

## Verify and operate

Choose **Sign in with SSO** and check the role under Settings → Users and security → Users as
an administrator. Verify an unmapped user cannot enter. Each issuer and
subject pair gets a separate account on first mapped login. A matching
local name or email never links accounts. Existing passwords keep working.
Local administrators can disable SSO users or set an end date. The username is
the provider's `preferred_username` when it is free and not one SlowBooks Pro
uses itself (such as admin, operator or system), else a name starting `sso-`.
A change to the company file's encryption that asks for your password needs an
administrator who signs in with one.

Start each sign-in from the SlowBooks Pro sign-in screen. A link to it from
another site, such as a provider's app list, opens that screen instead of
signing in.

OIDC_SESSION_MAX_AGE_SECONDS defaults to 3600. Activity does not extend it.
The normal idle timeout also applies. At expiry, sign in again for fresh
claims. The provider may still have a session. Group changes take effect at
the next OIDC sign-in after directory synchronization. When that sign-in is
refused, the account becomes readonly under Users, its sessions end, and the
AI assistant tokens it made stop working. API tokens made for other programs
keep working until an administrator revokes them. To remove access
immediately, deactivate the account locally. Logout ends the SlowBooks Pro session
only. To turn off SSO, set OIDC_ENABLED=false and restart all workers.
Use local administrator login during an outage. Retain the identity columns
when rolling back because dropping them loses account bindings.

## When a sign-in fails

The sign-in screen says so in one sentence, and the server log names the step
that stopped (discovery, token exchange, ID-token check or user lookup) and the
kind of error. Codes, tokens and claims are never logged. The clocks of the
server and the provider may differ by up to 60 seconds. The provider's
discovery document and keys are kept for ten minutes, so a change there can
take that long to be noticed; a new signing key is picked up at once.

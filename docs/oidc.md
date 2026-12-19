# Sign in through OpenID Connect

Use one company on an HTTPS server with FORCE_HTTPS=true. Back up the company,
finish local setup and verify a local administrator can sign in before enabling
SSO. Keep that account available for recovery. The host still needs its usual
key to open an encrypted company. Desktop and multi-company SSO are unsupported.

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
Local administrators can disable SSO users or set an end date.

OIDC_SESSION_MAX_AGE_SECONDS defaults to 3600. Activity does not extend it.
The normal idle timeout also applies. At expiry, sign in again for fresh
claims. The provider may still have a session. Group changes take effect at
the next OIDC sign-in after directory synchronization. To remove access
immediately, deactivate the account locally. Logout ends the SlowBooks session
only. To turn off SSO, set OIDC_ENABLED=false and restart all workers.
Use local administrator login during an outage. Retain the identity columns
when rolling back because dropping them loses account bindings.

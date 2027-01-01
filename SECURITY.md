# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| Latest release (`main` branch) | Yes |
| Release candidates (`release-candidate` branch) | Pre-release: fixed in the next candidate |

## Reporting a Vulnerability

If you discover a security vulnerability in SlowBooks Pro, please report it responsibly:

1. **Do NOT open a public issue** for security vulnerabilities
2. Use GitHub's [private vulnerability reporting](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/security/advisories/new) to submit a report
3. Or email **trentonvonholten@gmail.com** with details

### What to include

- Description of the vulnerability
- Steps to reproduce
- Potential impact
- Suggested fix (if any)

### Response timeline

- **Acknowledgment**: Within 48 hours
- **Assessment**: Within 1 week
- **Fix**: As soon as practical, depending on severity

## Scope

This policy applies to the SlowBooks Pro 2026 codebase. Security issues in third-party dependencies should be reported to those projects directly (though we appreciate a heads-up).

## Security measures in place

**Authentication & sessions**
- **Single-user session authentication** — Argon2id password hash, session cookie with `same_site=strict`, 30-day TTL
- **`Secure` cookie flag** — set automatically when `FORCE_HTTPS=true` (default in production)
- **Login rate limit** — 5 attempts per minute per IP via slowapi
- **Firm profile sign-in** (desktop app and Windows Server Edition) — one Argon2id hash per person, kept in the install's data folder and not in any company file; before sign-in the server names no company, username or logo; 10 failed attempts lock a username for 15 minutes, and a locked, unknown or wrong sign-in get one answer after one hash check; turning a person off ends their open sessions in every company on the next request; API tokens and the AI assistant cannot reach the firm profile or Firm Staff
- **Atomic secret file writes** — session key uses `mkstemp` + `os.replace()` to prevent race conditions

**Transport security**
- **App-level HTTPS redirect** — `HTTPSRedirectMiddleware` is added when `FORCE_HTTPS=true`; behind a TLS proxy this is a no-op
- **HSTS** — `Strict-Transport-Security: max-age=63072000; includeSubDomains; preload` (2-year preload-list minimum)
- **Database TLS** — startup fails hard in production if `DATABASE_URL` does not include `sslmode=require` (or stronger)

**Response headers**
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`
- **Content-Security-Policy** — default-src self, frame-ancestors none, object-src none, form-action self, base-uri self
- Routes can opt into stricter values (e.g. portal pages use `Referrer-Policy: no-referrer`)

**Data at rest**
- **Field-level encryption** — bank routing/account numbers encrypted with Fernet (AES-128-CBC + HMAC-SHA256), key derived via PBKDF2-SHA256 at 480k iterations
- **Versioned ciphertext** — `v1:` prefix lets us rotate `PAYROLL_ENCRYPTION_SECRET` without downtime (set `PAYROLL_ENCRYPTION_SECRET_PREV` during transition)
- **Encrypted API keys** — AI provider keys (OpenAI, Anthropic) encrypted with the same Fernet scheme
- **Sensitive key filtering** — password hashes and session secrets never returned from the settings API

**Self-service portal**
- **192-bit tokens** — `secrets.token_urlsafe(24)`, unique-constrained
- **Token expiration** — 1-year hard expiry + 90-day idle sliding window
- **Rate limiting** — 30/min GET, 10/min POST per endpoint
- **No-referrer + no-store** — portal pages do not leak the URL token via `Referer` or shared caches

**Input validation & injection**
- **SQLAlchemy ORM throughout** — no user input concatenated into SQL
- One raw `CREATE DATABASE` is guarded by an allowlist regex (alphanumeric + underscore/hyphen only)
- **MIME and extension validation** — file uploads checked against allowlists
- **Path traversal protection** — backup and attachment endpoints validated with `Path.is_relative_to()`
- **CSV formula injection protection** — exported CSVs neutralize `=`, `+`, `-`, `@` cell prefixes

**Other**
- **CORS lockdown** — explicit origin allowlist (no wildcards), defaults to localhost
- **SSRF protection** — AI provider URLs validated against private IP ranges, localhost, link-local, and metadata endpoints
- **Non-root Docker** — container runs as UID 1000, not root
- **Pinned dependencies** — all `requirements.txt` entries have upper-bound version caps
- **Constant-time auth** — Cloudflare Worker gateway uses byte-wise constant-time comparison

For the engineering log of the production hardening pass (with file pointers, OWASP coverage, and the production deployment checklist), see [`docs/security-hardening.md`](docs/security-hardening.md).

## Fixed advisories

Reports that came in through private vulnerability reporting, with the
release that fixed them. Thank you to the reporters.

| Advisory | Reported by | Fixed in | What |
|---|---|---|---|
| GHSA-rh68-48w8-pj8r | @hongshengy | 2.9.2 | bookkeeper could mint any employee's self-service portal token |
| GHSA-rh75-6834-f66j | @hongshengy | 2.9.2 | bookkeeper could rewrite direct-deposit accounts and export NACHA |
| GHSA-pwj7-6qq3-h4fj | @hongshengy | 2.9.2 | read-only could download pay stubs, W-2s and employee documents |
| GHSA-rm5h-555g-vpjj | @furkan-arslan-sec | 2.9.2 | batch and bill payments took no row lock on the invoice or bill (PostgreSQL race) |
| CodeQL alert 58 (py/full-ssrf), #104 | code scanning | 2.9.3 | SimpleFIN bridge request could be steered by DNS rebinding between the guard's lookup and the connection |

## Known considerations

- SlowBooks is designed to run on a **local network or single machine** — session auth provides single-user protection but is not a substitute for network-level security on the public internet. Run behind a TLS-terminating reverse proxy for external access
- Keys and passwords you save in Settings (Stripe, PayPal and Square keys, a bank feed's access, the SMTP password) are stored in the settings table encrypted, under a key kept outside the database: the `SETTINGS_ENCRYPTION_KEY` environment variable, the `.slowbooks-master.key` file, or one derived from `PAYROLL_ENCRYPTION_SECRET`. A backup carries them in that encrypted form, and the install that made it can open them, so keep backups and that key as you would the database
- A customer's payment page and an employee's portal are opened by the token in their address. The access log and a support request leave those addresses out, and neither is given to a read-only or accountant sign-in; treat one as you would a password reset link
- The session secret is auto-generated to `.slowbooks-session.key` on first run — do not commit this file
- Portal tokens appear in URLs; the `no-referrer` header + token expiration mitigate the main leak vectors, but treat the token URL as you would a password reset link

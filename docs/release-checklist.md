# Release / Production Deployment Checklist

Before exposing SlowBooks Pro 2026 to anyone other than localhost, walk
this list. Everything here is enforced or documented somewhere in the
codebase — this file is the index, not the source of truth.

## Before tagging

- Add the release's entry to `app/static/whats-new.json` (version key must equal `app/__init__.py` `__version__`; one line per headline change — the splash and About dialog show it) and move the CHANGELOG `### Unreleased` items under a `### v<version> — <title>` heading. On `main` the empty `### Unreleased` heading stays above it, so the next merge of `main` into `release-candidate` (whose own `### v<next>` section sits above its `### Unreleased`) does not conflict at that line.
- **The docs pass — every release, not only the big ones.**
  - `README.md`: *What's New* holds the current feature release (x.y.0) only: a new minor replaces it, and a patch release leaves it as it is; the "N operations in vX.Y" line uses the count from the gated checkout (`app.openapi()`: paths × methods); the *Documentation* table if a doc was added.
  - `docs/features.md`: the feature described, and its rows in the API tables. A doc line that names a feature must point at a route that exists.
  - `CONTRIBUTING.md` if the process or a project rule changed.
  - The site (`~/Projects/slowbookspro.com`): version stamps on every page, the changelog entry and release-list item, the test count, and the **LLM-facing docs** — `htdocs/llms.txt`, `htdocs/ai/agents-template.md` (house rules and the endpoints table), the tally on `htdocs/ai/index.html` — describing the new surface the way an agent needs it: dry-run first, field names, the gotchas the gate found.
  - A feature that takes a file ships a **template** for it (`htdocs/downloads/` on the site, linked from the product's dialog).
  - The gate's SHIPPED note is not written until this is done.
- **Which line.** A 2.32.x fix release is tagged on `main`. A release candidate is tagged on `release-candidate` as `v<version>-rc.<n>` (`v2.33.0-rc.1`): `app/__init__.py` carries the version it is a candidate OF (`2.33.0`), the build workflows mark its GitHub release a pre-release, and `scripts/publish-latest.sh` publishes release tags only (it skips a pre-release tag and refuses one that is named), so the update check never offers it. When a candidate has passed the gate, `release-candidate` is merged into `main` and that commit is tagged `v<version>`. Before that final tag, take the release-candidate notice out of `app/static/whats-new.json`, the README's What's New and the CHANGELOG section: they share the final version's key and heading, so a notice left there shows to everyone on the release.
- **Publishing the update manifest.** After the release's Windows installer is checked on a real machine, run `scripts/publish-latest.sh v<version>` on the LAN. It needs `gh` signed in: it reads the release's assets, downloads `SlowBooksPro-Setup-x64.exe` (and `SlowBooksPro-macos-arm64.dmg` when the release has one), computes each SHA-256 from the downloaded file, checks it against `SHA256SUMS.windows` / `SHA256SUMS.macos`, and writes `windows_installer_url` / `windows_installer_sha256` (and the `macos_` pair) into `latest.json` beside `version`, `download_url` and `notes_url`. It refuses to publish when the Windows installer or a checksum file is missing or a checksum disagrees; a release with no macOS asset is published without the macOS fields. These are what Update now (#765) downloads and checks, so publish only from the final release tag, after both platforms' assets are attached.
- Three-platform gate in [SlowBooks-Pro-Testing](https://github.com/VonHoltenCodes/SlowBooks-Pro-Testing): the tag is cut from the SHA `reports/<version>/GATE.md` names.

## 1. Secrets — generate fresh, never commit

```bash
export PAYROLL_ENCRYPTION_SECRET=$(openssl rand -base64 32)
export SESSION_SECRET_KEY=$(openssl rand -hex 32)
export POSTGRES_PASSWORD=$(openssl rand -hex 24)
```

- `PAYROLL_ENCRYPTION_SECRET` — symmetric key for bank PII. Losing it means
  losing access to every encrypted field. Back it up somewhere separate
  from the database.
- `SESSION_SECRET_KEY` — cookie signer. Losing it just invalidates every
  current session; not catastrophic, but inconvenient.
- The setup wizard collects the operator password on first boot. Argon2id
  hashes it; you never need to set it via env var.

## 2. Database

- Postgres 16+ (we tested against 17). SQLite is supported but only for
  dev / tests.
- `DATABASE_URL` MUST include `sslmode=require` or `sslmode=verify-full`.
  The app refuses to start in production without it.
- Apply migrations once: `alembic upgrade head` (or rely on
  `Base.metadata.create_all()` on first boot).
- Take a baseline backup before opening to users.

## 3. Required environment

Set with real values, not the dev defaults in `.env.example`:

```bash
APP_DEBUG=false
FORCE_HTTPS=true
DATABASE_URL=postgresql://user:pass@host:5432/db?sslmode=require
PAYROLL_ENCRYPTION_SECRET=<from step 1>
SESSION_SECRET_KEY=<from step 1>
CORS_ALLOW_ORIGINS=https://books.your-domain.com
```

Recommended:

```bash
SESSION_IDLE_TIMEOUT_SECONDS=14400      # 4-hour idle cap
HSTS_MAX_AGE=63072000                   # 2-year HSTS preload minimum
RATE_LIMIT_ENABLED=1                    # default; only off for load tests
EMPLOYER_EIN=12-3456789                 # required for tax forms
EMPLOYER_STATE=WA
SUTA_RATE=0.012                         # your state's experience rate
```

## 3a. Chart-of-accounts — payroll prerequisites

The setup wizard seeds a minimal CoA. If you process payroll, the
journal entry needs liability accounts for each withholding bucket.
Without them the JE comes out unbalanced (debits include employer
taxes but credits have nowhere to land) and `POST /api/payroll/{id}/process`
returns 500.

Create these before your first pay run:

| Number | Name                          | Type      |
|--------|-------------------------------|-----------|
| 2300   | Payroll Liabilities (umbrella)| liability |
| 2310   | Federal Income Tax Payable    | liability |
| 2320   | State Income Tax Payable      | liability |
| 2330   | Social Security Payable       | liability |
| 2340   | Medicare Payable              | liability |
| 2350   | FUTA Payable                  | liability |
| 2360   | SUTA Payable                  | liability |
| 6110   | Wages Expense                 | expense   |
| 6120   | Payroll Tax Expense           | expense   |

The numbered accounts are looked up by `account_number`; falling back
through `2300` means a company without per-tax accounts can still
post a balanced summary JE, but **2300 must exist** or processing
fails. The error message tells you which account is missing.

## 4. TLS termination

The app emits HSTS and uses `Secure` cookies whenever `FORCE_HTTPS=true`,
but it doesn't terminate TLS itself. Pick one of:

- **Caddy** — easiest, two-line Caddyfile, automatic Let's Encrypt
- **nginx + certbot** — most common, ops teams already know it
- **Traefik** — Docker-native, sits in the same compose file
- Cloud LB / ALB with an ACM cert (AWS / GCP / Azure)

Copy-paste configs for each in [tls-proxy-setup.md](tls-proxy-setup.md).

Verify:
- `https://your-domain/health` returns 200
- `http://your-domain/health` 308-redirects to https
- The cert chain is complete (e.g. `ssllabs.com/ssltest` rates it A+)

**Optional: submit to the HSTS preload list.** After your domain has
been serving HTTPS-only with a valid HSTS header for a week or so,
submit it at https://hstspreload.org/. Once accepted, every modern
browser will refuse plain HTTP to your domain even on first visit.
The HSTS header is already preload-compatible (`max-age=63072000;
includeSubDomains; preload`) — you just need to register.

## 5. Backups

`scripts/backup.sh` shells out to `pg_dump`. Schedule it:

```cron
0 2 * * *  /opt/slowbooks/scripts/backup.sh
```

Encrypt the dumps before they leave the host (`gpg --encrypt --recipient ...`)
and store them somewhere separate from the database server. Test restore
quarterly — a backup you've never restored from isn't a backup.

## 6. Monitoring + audit

Watch these tables (or wire them into your SIEM):

- `login_attempts` — failed logins, especially repeated from one IP.
  Rate limiting catches fast attackers; this catches slow ones.
- `audit_log` — every database write goes here via SQLAlchemy event hooks.
- `document_audits` — tax-form generation history with content hashes.
  Operator can verify any PDF against this table.

Cheap nightly audit query:

```sql
SELECT count(*) FROM login_attempts
WHERE success = false AND created_at > now() - interval '24 hours';
```

## 7. Updates

```bash
# Quarterly
pip-audit -r requirements.txt
# Bump anything flagged, run the test suite, redeploy
```

The branch has been kept CVE-clean as of the last release commit.

## 8. Tax-form caveats

Despite the audit-hash footer, the W-2 / W-3 / 940 / 941 PDFs are NOT
pixel-exact replicas of the IRS-published forms. Operators must verify
the numbers against the official IRS instructions before filing. The
"not an official IRS form" disclaimer is in every footer for this
reason.

For SUI filings the scaffolding exists (`app/services/tax_forms/state_sui.py`)
but per-state form rendering is not implemented. Don't rely on SlowBooks
for state unemployment filings without confirming the state accepts the
output format.

## 9. HIPAA / compliance context

SlowBooks is not a HIPAA-covered system by default. See
[hipaa-compliance.md](hipaa-compliance.md) for the Security Rule mapping,
the eight remaining gaps, and recommendations for compliance-conscious
deployments.

## 10. Pre-flight test

Once the env is set:

```bash
# Boot should print no warnings
docker compose -f docker-compose.prod.yml up

# Healthcheck
curl -fsSL https://your-domain/health

# Setup wizard (only callable until a password exists)
curl https://your-domain/api/auth/status

# Login + protected endpoint
curl -c /tmp/jar -X POST https://your-domain/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"password":"<your-operator-password>"}'
curl -b /tmp/jar https://your-domain/api/employees
```

If any of those returns 5xx or 401-when-expecting-200, do not open to
users until you've diagnosed.

## 11. After launch

- Watch `audit_log` and `login_attempts` for the first 48 hours.
- Confirm the daily backup ran and the file is readable + decryptable.
- Rotate `PAYROLL_ENCRYPTION_SECRET` annually (no downtime — see
  [security-hardening.md](security-hardening.md) for the procedure).
- Re-run `pip-audit` monthly.

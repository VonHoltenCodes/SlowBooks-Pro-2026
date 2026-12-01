# SlowBooks Pro 2026

**A personal bookkeeping application raised from the ashes of QuickBooks 2003 Pro.**

Free, source-available, and complete: double-entry accounting, unlimited
invoicing, US payroll with tamper-evident tax forms, perpetual inventory,
bank feeds, analytics — with every record in local files you control. No
cloud, no account, no telemetry, no caps, no paid tiers. **Multi-user
Server Edition is built into the same signed installer — no Docker
required** (Docker remains an optional path for Linux servers).

**Get started:**
[Windows installer](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/latest/download/SlowBooksPro-Setup-x64.exe) ·
[macOS DMG](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/latest/download/SlowBooksPro-macos-arm64.dmg) ·
[Docker / Linux](#quick-start) ·
[slowbookspro.com](https://www.slowbookspro.com) ·
[🐢 Support SlowBooks Pro](https://ko-fi.com/Y7G628VSJ3)

![SlowBooks Pro 2026 Edition and Server Edition](screenshots/hero-abouts.png)

*One free product, two shapes: your desktop — or the whole office from one PC.*

---

## The Story

I ran QuickBooks 2003 Pro for 14 years for side-business invoicing and
bookkeeping. Then the hard drive died. Intuit's activation servers have
been dead since ~2017, so the software can't be reinstalled. The license
I paid for is worthless.

So I built my own replacement, and transferred my data out of the old
.QBW file using IIF export/import. Early versions wore the grief openly —
the code was annotated with invented "decompilation" comments referencing
`QBW32.EXE` offsets and Btrieve table layouts as a tribute to software
that served me well until its maker decided it should stop working. The
codebase has since grown up; the last of those comments came out in
v2.14.0, and the fiction now lives only in this origin story. The
software never depended on it.

**This is an independent, from-scratch reimplementation.** No Intuit
source code or binaries were available, decompiled, or used.

---

## Accessibility

SlowBooks Pro strives to conform to WCAG 2.1 AA: every form field has a
name a screen reader can say, AA contrast in both themes on every page and
dialog, real dialogs, announced notifications, and every generated PDF
tagged (PDF/UA-1) so tax forms read to a screen reader.
Details, known gaps and how to report a barrier:
[docs/accessibility.md](docs/accessibility.md) and
[the accessibility page](https://www.slowbookspro.com/accessibility/).

## What's New

**v2.32 — Connect to AI assistant, the Fast Rack, Books Check, Activity on
every document, and tax-exempt jobs.** Settings → Connections → **Connect to
AI assistant** connects an AI assistant, Claude or Grok, to the books with
one button, nothing to install and no account (#1087), and one connection
reaches every company you add to it, each through a token of its own and in
its own audit log (#1208); Claude Desktop and Claude Code can use SlowBooks
Switchboard instead (#829). The top bar's buttons are each sign-in's own
Fast Rack, up to eight in the order you set, and the logo sits at the top of
the sidebar (#978); the desktop app finds the words on the screen with
Ctrl+F (#1092); Books Check ties every subledger to its control account and
names the documents behind a difference (#893); every document, job,
customer and vendor shows its Activity, what changed, who did it and when
(#894); and job cost and journal entries stay off A/P and A/R, with accrued
job costs that reverse themselves (#897). A job can be sales-tax exempt with
its certificate on file, a document carries its own exempt switch and says
so on the PDF, and the Sales Tax report lists exempt sales by reason (#864);
a sales document made through the API starts at the company's tax rate, as
the forms do (#1129); payment terms can fall due days after the end of the
month (#1091); Make Deposits takes lines for money never invoiced (#792) and
lists only customer money (#821), and a deposit prints onto the bank's
pre-printed slips (#798, #883); every new document takes attachments before
its first save (#796, #881); one inventory adjustment holds several items
(#801). A construction estimate can price each line as cost plus a markup
(#774), and its cost side is the contractor's own (#824); the Estimate
Closing Rate report shows bids won, lost and open (#795), and an estimate
made in error can be voided (#1128); the Reports page opens on the starred
reports (#794) and Budget vs Actual shows every month (#797). The bank
register sorts newest first and opens where you choose (#903), To review
keeps each line's class, job and name (#904), and SimpleFIN refreshes its
accounts, moves a mapping to a replacement card and takes a new token
without disconnecting (#905). To review lines take a memo (#1049), can be
ticked and added together (#1053), look further back for a match (#1050) and
receive a payment or pay bills straight from the line (#1056); the name
picked is the entry's payee (#1063), and a bank rule shows on its row
(#1064) and can name a customer and carry a memo (#1075). Income by Customer
and Sales by Item follow the cash basis (#1062) and count deposits from the
bank (#1065); an invoice line takes a cost code and type, so a job's revenue
reads by cost code (#1055), and the job's Cost Detail shows revenue on its
rows (#1066) and hides zero balances (#1052). Explanations sit behind a
small tortoise button beside the field or section, still read by a screen
reader and found by Find a setting (#977); an item can post to a liability
such as a security deposit (#1038); Quick Entry lines take a class (#1051);
a printed document's dates sit beside its title (#1041) and its last page
keeps a row with the totals (#1045, #1046, #1047); a long word or number on
a printed page no longer pushes the figures off the paper (#1209); and a
company whose file is gone can be removed from the list (#1054). Invoices
import from a CSV in SlowBooks' own template (#882), and an import cuts a
value too long for its column and says so (#902); an estimate's email reads
a saved template of its own (#957); every password field has a show-password
eye (#970); an invoice lists the purchase orders that fill it (#986); Save &
New on Receive Payments and card charges (#1006, #1011); Print all from the
Invoices list (#1007); a check's memo can be the bill's invoice number
(#800) and its amount can drop the dollar sign (#799); payroll figures each
run with its own year's tables (#818), a Washington or Oregon employer share
follows the agency's letter (#825), salaried L&I goes on 160 hours (#826)
and a California employer's 2026 Form 940 carries the credit reduction
(#809); online payments can clear through an account per provider with the
fee and the payout (#583, #584); a file from before 2.29.0 is sent to
2.31.14 first (#769), and the Server Edition runs with debug off (#812). The
desktop window's title names the open company and its text can be selected
and copied (#1145, #1146). A local templates folder holds your own layouts
for printed documents (#1235); Record Payment can apply a customer deposit
or retainer held in a liability account to the customer's invoices (#1237);
a check's amount can be filled with asterisks (#1239); and the company's own
logo can show in the app, in the top bar, on the sign-in screen and in the
company picker. Outgoing email now verifies the mail server's
security certificate before it sends the password or any mail: a mail server
with a self-signed or mismatched certificate will stop accepting mail from
SlowBooks Pro until its certificate is fixed (#1150).

Patch releases and everything before 2.32 are in [CHANGELOG.md](CHANGELOG.md).

## Wait — it does *that*?

**Cryptographically tamper-evident tax forms.** Every W-2, W-3, 940, and
941 PDF carries a SHA-256 content hash and audit ID printed in the
footer. An auditor can recompute the hash and confirm the form hasn't
been edited since generation, against the local `document_audits` chain.
Not a watermark — a verification trail.

**Bring-your-own-AI, including your own gateway.** AI Insights runs
against any of eight providers (Anthropic Claude and xAI Grok first, then
Groq, Cloudflare Workers AI, OpenAI, Google Gemini, a Cloudflare Worker you
host yourself, or any OpenAI-compatible endpoint you name) — keys encrypted at rest with versioned, rotatable ciphertext.
And the whole app is agent-operable: every install serves a
self-documenting local REST API (887 operations) — built for Claude
Code and Grok first, and any agentic CLI works; the
[AI setup guide](https://www.slowbookspro.com/ai/) has the paste-prompt.
Settings → Connections → **Connect to AI assistant** connects Claude or
Grok to the books through the free SlowBooks relay with one button: no
second program, no account, email or password, and a one-time sign-in code
so only someone at the books can approve it; one connection reaches every
company you add to it, and what the assistant reads passes through the
relay to the assistant's provider.
What stays on your machine is the company file and the API. A cloud-backed
CLI's model does not: what the agent reads from your books goes to its
provider under that provider's terms, and only a model you run locally, and
have checked makes no outbound calls, keeps all of it home. AI Insights has
the same shape — it sends the figures it is given to the provider you chose,
over public HTTPS only.

**One-click reseller-permit verification.** Per-state format validation
(WA/CA/TX), one click opens the state's official lookup, and the
who-and-when verification trail lands on the customer record.

**Boots refuse to lie to you.** Dev and debug containers run the
frontend↔backend wiring audit *before* uvicorn binds the port — drift
between the JS and the routes fails the boot instead of 404-ing
mid-feature. Release images gate on the same check in CI.

---

## What it does

Full catalog in **[docs/features.md](docs/features.md)**. Highlights:

- **Accounts receivable** — invoices, estimates, payments with
  multi-invoice allocation, credit memos, recurring schedules, batch
  payments, Quick Entry for paper backlogs
- **Accounts payable** — purchase orders, bills, bill payments, vendor
  credits, AP aging
- **Double-entry core** — auto + manual journals, closing-date
  enforcement, automatic audit log, 50-account contractor chart
- **Banking** — the register is the ledger (entries post, feeds are a review queue, reconciliation over ledger lines), transfers, deposits (onto the bank's pre-printed slips too), check printing,
  OFX/QFX/QBO + Bank of America/Chase/PayPal CSV import with dedup, SimpleFIN and Mercury bank feeds,
  shared auto-categorization rules
- **Reports & tax** — P&L (plain & by Class), Balance Sheet, Trial
  Balance, agings, GL, Cash Flow, Sales Tax with pay-to-government flow
  and exempt sales by reason (exemption certificates on the job),
  Schedule C, printable PDF pack
- **Payroll & HR** — full US module with W-2/W-3/940/941, deductions,
  garnishments, PTO, onboarding, and a token-accessed employee portal
  ([docs/payroll-hr-module.md](docs/payroll-hr-module.md))
- **Inventory** — perpetual ledger, weighted-average cost, automatic
  COGS, reorder points
- **Analytics + AI** — 8 live metrics, 90-day cash forecast, optional
  BYOK insights
- **Server Edition** — users, roles, attributed audit trail, serves the
  office from one PC, built into the same signed installer
  ([docs/server-edition.md](docs/server-edition.md))
- **Bank feeds** — [SimpleFIN](https://www.simplefin.org/): you hold the
  bank credential, no middleman server
  ([docs/setup-bank-feeds.md](docs/setup-bank-feeds.md));
  [Mercury](docs/setup-mercury.md) connects directly with a read-only API token,
  with optional signed webhooks for bank balance updates
- **Jobs & job costing** — Customer:Job on every form, cost codes and
  types with burden, time posted at loaded rates, budget vs actual
- **Receipt intake** — scan a photo or PDF into a Bill, Expense or Sales
  Receipt with the OCR built into macOS and Windows (Tesseract on Linux)
- **Online payments** — [Stripe](docs/setup-stripe.md),
  [PayPal](docs/setup-paypal.md), [Square](docs/setup-square.md) behind
  one abstraction, desktop-mode recording included
- **Interop & migration** — QuickBooks IIF round-trip incl. sales
  receipts, and QuickBooks Online from its own Export data zip with no
  Intuit developer app ([docs/migrate-from-quickbooks.md](docs/migrate-from-quickbooks.md)),
  Migrate Data for Xero / MYOB / Sage 50 / Wave / Zoho Books / GnuCash,
  invoices from a CSV in SlowBooks' own template, Opening Balances wizard
- **Fixed assets** — register, depreciation runs, disposal with
  gain/loss, reconciliation report
- **Nonprofit mode** — your own words on every screen and document; funds
  with restrictions, releases, functional expenses, donor acknowledgments,
  giving statements, pledges
  ([docs/nonprofit-module.md](docs/nonprofit-module.md))
- **Construction mode** — one switch adds the contractor accounts
  (retainage, deposits, use tax, work in progress), the standard division
  and section cost codes, a Sub vendor type with license and insurance, and the contractor
  reports ([docs/contractor-mode.md](docs/contractor-mode.md))
- **Accessibility** — AA contrast in both themes, tagged PDFs, working
  toward WCAG 2.1 AA ([docs/accessibility.md](docs/accessibility.md))
- **Duplicate detection** — fuzzy customer/vendor matching at create time

![Company Snapshot in light and dark themes](screenshots/hero-themes.png)

*Both themes ship in the box — toggle from the topbar or `Alt+D`; the choice persists.*

![Invoicing, analytics, inventory, and duplicate detection](screenshots/features-grid.png)

![Server Edition: LAN-served dashboard and user management](screenshots/server-edition-grid.png)

*Server Edition: an edition is a state, not a SKU — add a second user and you've promoted yourself, free either way.*

---

## Quick Start

### Windows — signed installer

Download **[SlowBooksPro-Setup-x64.exe](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/latest/download/SlowBooksPro-Setup-x64.exe)**
and double-click. Fully self-contained (64-bit Windows 10/11); a portable
.zip is on the [releases page](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/latest)
— it needs the Microsoft Edge WebView2 runtime, 101 or later, which Windows 11
has and the installer sets up or updates; without it, or with an older one,
the app says so and offers to open in your browser instead.
Unblock the .zip before extracting it (right-click → Properties → tick
**Unblock** → OK), and extract each version into its own folder.
Each company is one SQLite file under `%LOCALAPPDATA%\SlowBooksPro` —
upgrades and even uninstalls never touch your books.

**Serve the office (Server Edition):** on the host PC, run the bundled
`serveredition-install.ps1` from an elevated PowerShell — firewall,
startup task, and machine-wide data location handled. Details in
[docs/server-edition.md](docs/server-edition.md).

### macOS — signed Apple Silicon app

Download **[SlowBooksPro-macos-arm64.dmg](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/latest/download/SlowBooksPro-macos-arm64.dmg)**,
drag **SlowBooks Pro** to Applications, launch. Signed and notarized with
the project's Apple Developer ID on every release; macOS 15+, Apple
Silicon. Intel Macs: Docker.

### Docker (Linux servers, Intel Mac)

Docker is optional — multi-user LAN serving on Windows is **Server
Edition**, built into the signed installer above (no containers involved).
Docker remains the path for Linux servers and Intel Macs:

```bash
git clone https://github.com/VonHoltenCodes/SlowBooks-Pro-2026.git
cd SlowBooks-Pro-2026
docker compose up
```

Open **http://localhost:3001** — PostgreSQL, migrations, and seed data
are automatic. The image includes `tesseract-ocr` and `poppler-utils` so
receipt scanning works out of the box; native installs add them with
`sudo apt install tesseract-ocr poppler-utils` (optional — scanning
degrades gracefully when they're absent).

Native installs, demo data, troubleshooting: **[INSTALL.md](INSTALL.md)**.
Backups, restore, key rotation: **[docs/operations.md](docs/operations.md)**.
Production checklist: **[docs/release-checklist.md](docs/release-checklist.md)**.

---

## Documentation

| Doc | Covers |
|-----|--------|
| [INSTALL.md](INSTALL.md) | Install / first-run / upgrade (installer + DMG + Docker + native) |
| [docs/server-edition.md](docs/server-edition.md) | Serving the office: setup, users & roles, troubleshooting |
| [packaging/macos/README.md](packaging/macos/README.md) | macOS maintainer build, signing, notarization runbook |
| [docs/features.md](docs/features.md) | Full feature catalog + API endpoint reference |
| [docs/development.md](docs/development.md) | Tech stack, project structure, contributor flow |
| [docs/data-model.md](docs/data-model.md) | Database schema |
| [docs/operations.md](docs/operations.md) | Backups, restore, key rotation, monitoring |
| [docs/local-templates.md](docs/local-templates.md) | Your own invoice, statement and other printed layouts: the local templates folder and what each template receives |
| [docs/payroll-hr-module.md](docs/payroll-hr-module.md) | Payroll / HR module reference |
| [docs/release-checklist.md](docs/release-checklist.md) | Production deployment checklist |
| [docs/tls-proxy-setup.md](docs/tls-proxy-setup.md) | Real certs in front of SlowBooks (Caddy, nginx, Traefik) |
| [docs/cloud-hosting.md](docs/cloud-hosting.md) | Your own books on a cloud server: VPS, Docker, Caddy, backups off the box, what it does and does not give you |
| [docs/working-with-your-accountant.md](docs/working-with-your-accountant.md) | The Accountant role, adjusting entries, the package, the IIF round trip and the Accountant's Copy |
| [docs/security-hardening.md](docs/security-hardening.md) | Security pass — what changed, why, how it's tested |
| [docs/company-file-encryption.md](docs/company-file-encryption.md) | Encrypting the company file: the recovery key, who unlocks it, backups and restores |
| [docs/hipaa-compliance.md](docs/hipaa-compliance.md) | HIPAA mapping — honest gap list included |
| [docs/wiring-audit.md](docs/wiring-audit.md) | Frontend ↔ backend drift audit methodology |
| [docs/banking.md](docs/banking.md) | The register is the ledger: entries, feeds as a review queue, transfers, reconciliation |
| [docs/nonprofit-module.md](docs/nonprofit-module.md) | Nonprofit mode: funds, restrictions, functional expenses, donor documents |
| [docs/contractor-mode.md](docs/contractor-mode.md) | Construction mode: contractor accounts, cost codes, the Sub vendor type, the report set |
| [docs/accessibility.md](docs/accessibility.md) | WCAG 2.1 AA conformance, known gaps, how to report a barrier |
| [docs/migrate-from-quickbooks.md](docs/migrate-from-quickbooks.md) | QuickBooks Desktop (IIF) and QuickBooks Online (its Export data zip, no Intuit app) migration, sales receipts included |
| [docs/state-withholding.md](docs/state-withholding.md) | State income-tax withholding tables and their sources |
| [docs/setup-bank-feeds.md](docs/setup-bank-feeds.md) | SimpleFIN bank feeds |
| [docs/setup-mercury.md](docs/setup-mercury.md) | Mercury read-only bank feed and signed balance webhooks |
| [Stripe](docs/setup-stripe.md) · [PayPal](docs/setup-paypal.md) · [Square](docs/setup-square.md) | Payment integrations |
| [docs/migrate-from-myob.md](docs/migrate-from-myob.md) | MYOB migration walkthrough |
| [SECURITY.md](SECURITY.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md) | Policy, contributing, history |

---

## Tech Stack

Python + FastAPI on PostgreSQL (SQLite for tests and desktop companies,
one file each) with SQLAlchemy 2.0 and Alembic. Vanilla HTML/CSS/JS
single-page app — no framework, no build step. WeasyPrint + Jinja2 for
PDFs; self-hosted Chart.js (no CDN, LAN-deployable). Hosted-checkout
payments only — card data never touches the app. Port 3001.

The Windows and Apple Silicon desktop builds freeze the same codebase
with PyInstaller + pywebview. Both sign in CI on every release tag:
Windows via Azure Trusted Signing, macOS with the project's Apple
Developer ID — signed, notarized, and stapled on the runner (signing
credentials live only in repo secrets, never in the repo).

Full layout in [docs/development.md](docs/development.md).

---

## License

**Source-available. Free forever. Yours to self-host.** Use it for
yourself or your business, modify it, redistribute it, keep your clients'
books on it. Don't sell it, offer it as a paid service, or build it into
one, in whole or in part. Tools and connectors that talk to it are
welcome, commercial or not. Illinois law. The full terms, version 2.0,
are in [LICENSE](LICENSE); the app shows the short form once on first
launch and the Windows installer shows the whole thing. Contributions
come in under the Contributor Terms in [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Acknowledgments

- 14 years of QuickBooks 2003 Pro (1 license, $199.95, 2003 dollars)
- Every small business owner who lost software they paid for when
  activation servers died

---

## Contributors

- [VonHoltenCodes](https://github.com/VonHoltenCodes) — creator and maintainer
- [Keith (@ContractorKeith)](https://github.com/ContractorKeith) — macOS testing and review

Maintainers by platform are in [CONTRIBUTING.md](CONTRIBUTING.md). Everyone
who has contributed is credited in the [CHANGELOG](CHANGELOG.md) entry that
shipped their work and in the git history.

Building something? `main` is the stable 2.32 line and takes bug and
security fixes only; new work goes to the
[`release-candidate`](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/tree/release-candidate)
branch, where the next version, 2.33.0, is built.
[CONTRIBUTING.md](CONTRIBUTING.md#two-lines-stable-and-release-candidate)
says which branch a pull request belongs on.

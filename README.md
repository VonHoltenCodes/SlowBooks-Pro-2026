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

**v2.35.0 release candidate 1 — a firm profile for a bookkeeping firm's
staff, Serve this office from the app, automatic updates, and pay stubs by
email.** A pre-release for trying the next version, published from the
`release-candidate` branch as `v2.35.0-rc.1`; SlowBooks Pro's update check does
not offer it, so try it on a copy or on the sample company. It carries
everything in 2.34.5, and a company file it has opened does not open in 2.34.5
again. A bookkeeping firm's staff sign in once and open every client company
they are in, and a firm administrator has ten one-time recovery codes (#1961).
A new company can start from one of your companies, and many can be made from
one spreadsheet. On Windows, Settings sets the computer up to serve the office
with no PowerShell. Automatic updates are off unless an administrator turns
them on (#1991). A pay run emails each employee a pay stub locked with a
password (#1950), the 2026 W-2 prints box 12 code TT (#1924), and a Bookkeeper
can be given Can run payroll (#2010). Several receipts scan at once (#1952),
and Reports has a combined Profit & Loss and Balance Sheet across company
files (#1983). The LedgerSync bank feed brings in credit
cards (#1989), and its card in Settings adds a bank or starts a new sign-in
for one (#2030). A bank account has a next check number you set, which only
checks move (#1911), and an item can carry custom fields, such as a bin
location, that print on purchase orders and bills when you choose (#2015).
The notes are in
[docs/release-notes/2.35.0-rc.1.md](docs/release-notes/2.35.0-rc.1.md).

**v2.34.0 — one balance wherever you read it, draft
invoices, Stripe Invoicing with Stripe Tax, refunds and returned checks, a
Sales Tax page, Form 1099-MISC, employee timesheets, real estate, and a
LedgerSync bank feed with bank statements and check images.** It carries everything in
2.33.6, and a company file it has opened does not open in 2.33 again, so make
a backup before you update. What a customer owes, what you owe a
vendor, what is left of a credit, an account's balance and an item's quantity
on hand each have one definition inside the company file, which every screen
reads and the file itself keeps the stored figures to; the cash basis is
worked out from the same entries as the accrual basis, and a closed period
keeps the figures it was filed with (#1843). An invoice can be saved as a
draft that stays out of the books until it is posted, and sent through Stripe
Invoicing with Stripe Tax working out the sales tax (#1692). Costs passed on
to a customer print by category, each with its own markup (#1206). A
customer's credit can be refunded (#1840) and a returned check recorded (#1841). Sales tax has its own
page with a collection allowance (#1830). Form 1099-MISC and its 1096 are
generated with a box per vendor (#1833). Employees can keep weekly timesheets
in their portal (#1805). A Real Estate company type brings Brokerage (#1696)
and Property Management with leases and a rent roll (#1631). A form can be
moved and resized (#1835). A LedgerSync feed brings each bank statement and
each image of a check or deposit into the company file, on the line it belongs
to. API packs, tokens limited to a pack and a developer
sandbox are there for people who build on SlowBooks Pro (#1792), and the server
edition can sign in through OpenID Connect (#1627). The notes are in
[docs/release-notes/2.34.0.md](docs/release-notes/2.34.0.md).

**v2.33.0 — contacts on customers and vendors, billing schedules, bill job
costs, a fiscal calendar of periods, a Bank Accounts overview, and lists and
forms that work from the keyboard.** It carries everything in 2.32.1 through
2.32.4, and a company file it has opened does not open in 2.32 again, so make
a backup before you update. A customer or vendor holds any
number of contacts, and a customer's contacts are copied on the invoices,
statements or reminders they receive (#1231). A job's Billing schedule tab
invoices a customer's purchase order in milestones, one invoice a milestone,
with a Ready to Invoice dashboard card (#1090); on a nonprofit the tab holds
the grant agreement, with its award number, date and amount, and the
milestone's invoice prints the award number as Award #. Billable bill and
expense lines go on the customer's invoice in full or in part, with a
markup, and the Unbilled Job Costs report lists what is waiting (#1206).
Bank Accounts lists every account with its balance, last reconciliation and
lines to review, and bank feed setup is in Settings → Connections → Bank
Feeds (#1322), where **What syncs…** chooses which SimpleFIN accounts a
company brings in and the first day a sync imports. Bank rules can match on
an amount as well as a payee. The sidebar has six sections where it had
eight (#1319); a double-click or Enter opens a row, and a list's rows can be
selected from the keyboard (#1317); and every form's main button reads Save
and what it saves, with Save & New on the forms entered in runs, Ctrl+Enter
(⌘Return on a Mac) saving any form and plain Enter no longer saving a record
(#1316). Settings → Company → Features turns off the areas a company does not
use (#1320). The dashboard has a Weekly Revenue card, and SlowBooks Pro
reached in a browser over HTTPS installs as an app. A job's Budget tab
lists the cost codes the job uses, with Add a code (#1413). Federal
withholding for 2027 pay dates follows Publication 15-T (2027), in the
17 states that have their 2027 tables so far. A document line goes in above
or below any line, with Alt+Enter and Alt+Shift+Enter (#1411); Pay Bills
opens on a default pay-from account (#1423); an amount box shows SlowBooks
Pro's own sentence when a figure is refused (#1442); and renaming an account
the app posts to on its own no longer splits it in two (#1432). The
Financial Statements Pack takes an accountant's choices: the Statement of
Cash Flows, a cover page, a legend on each page and a preparation legend or
compilation report (#1446). A company can keep a fiscal calendar of periods,
13 four-week periods or 4-4-5, 4-5-4 and 5-4-4, with the Profit & Loss, report
dates, last year's comparison, the dashboard, Analytics and budgets by period
(#1504). A bank entry, a line in the bank feed's To review and a bank rule
carry a cost code and cost type for a job, and Job Cost Detail puts a cost on
a cost type's default account under that type (#1501). A bill's due date can
be set on the form, and stays when set by hand (#1496). Settings chooses the
installed app's icon and has an Install app button (#1495, #1498,
contributed by joshidell). Settings → Closing Date can warn instead
of refusing a change in a closed period, and only a signed-in person can
confirm it (#1277). A printed invoice shows its discount on a row of its own
(#1009). An invoice paid by check or some other way can be kept off online
payment with **No online payment (no pay link)** (#1295). Pre-printed
deposit slips can print an office copy, and the slip's layout saves to a
file and loads back (#1010). Profit & Loss has a column per week (#1341),
companies are listed by name (#1384), Connect to AI assistant works with
Muse, Meta's assistant, alongside Claude and Grok, and on the desktop Switch
company waits for an AI assistant's request in progress to finish (#1401).

Patch releases and everything before 2.33 are in [CHANGELOG.md](CHANGELOG.md).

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
self-documenting local REST API (1280 operations) — built for Claude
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
- **Attachment preview** — read a PDF or receipt image alongside its bill
- **Double-entry core** — auto + manual journals, closing-date
  enforcement, automatic audit log, 50-account contractor chart
- **Banking** — the register is the ledger (entries post, feeds are a review queue, reconciliation over ledger lines), transfers, deposits (onto the bank's pre-printed slips too), check printing,
  OFX/QFX/QBO + Bank of America/Chase/PayPal CSV import with dedup, LedgerSync, SimpleFIN and Mercury bank feeds,
  shared auto-categorization rules
- **Reports & tax** — P&L (plain & by Class), Balance Sheet, Trial
  Balance, agings, GL, Cash Flow, Sales Tax with pay-to-government flow
  and exempt sales by reason (exemption certificates on the job),
  Schedule C and the entity returns on tax lines you can edit, printable
  PDF pack
- **Payroll & HR** — full US module with W-2/W-3/940/941, deductions,
  garnishments, PTO, onboarding, and a token-accessed employee portal with [weekly timesheets](docs/weekly-timesheets.md)
  ([docs/payroll-hr-module.md](docs/payroll-hr-module.md))
- **Inventory** — perpetual ledger, weighted-average cost, automatic
  COGS, reorder points
- **Analytics + AI** — 8 live metrics, 90-day cash forecast, optional
  BYOK insights
- **Global search** — find screens, actions and records with Ctrl+K or ⌘K
- **Server Edition** — users, roles, attributed audit trail, serves the
  office from one PC, built into the same signed installer
  ([docs/server-edition.md](docs/server-edition.md))
- **Bank feeds** — [SimpleFIN](https://www.simplefin.org/): you hold the
  bank credential, no middleman server
  ([docs/setup-bank-feeds.md](docs/setup-bank-feeds.md));
  [LedgerSync](docs/setup-ledgersync.md) connects with a setup token you copy from its site;
  [Mercury](docs/setup-mercury.md) connects directly with a read-only API token,
  with optional signed webhooks for bank balance updates
- **Jobs & job costing** — Customer:Job on every form, cost codes and
  types with burden, time posted at loaded rates, budget vs actual
- **Receipt intake** — scan one or up to 50 photos or PDFs at a time into a
  Bill, Expense or Sales Receipt with the OCR built into macOS and Windows
  (Tesseract on Linux). Drop or choose receipts in **Receipts to Review** on
  the dashboard or from **Scan Receipts** on Expenses and Bills, and open
  ready scans from the list or the corner message.
  The upload waits in the company file for up to 72 hours. If reading fails,
  try again or enter it by hand. See [receipt scanning](docs/design/receipt-intake.md)
  to change how many receipts the server reads at once.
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
| [docs/remote-access-for-your-accountant.md](docs/remote-access-for-your-accountant.md) | Letting an accountant in from outside the office, step by step: Tailscale, or a Cloudflare Tunnel with Access |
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
| [docs/setup-ledgersync.md](docs/setup-ledgersync.md) | LedgerSync read-only bank feed |
| [docs/setup-mercury.md](docs/setup-mercury.md) | Mercury read-only bank feed and signed balance webhooks |
| [Stripe](docs/setup-stripe.md) · [Stripe Invoicing](docs/stripe-invoicing.md) · [PayPal](docs/setup-paypal.md) · [Square](docs/setup-square.md) | Payment integrations |
| [docs/migrate-from-myob.md](docs/migrate-from-myob.md) | MYOB migration walkthrough |
| [docs/community-tools.md](docs/community-tools.md) | Tools written and published by people who use SlowBooks Pro: the list, and how to get one listed |
| [docs/api-packs.md](docs/api-packs.md) | API packs: the operations a tax preparer's, a payroll service's, a receipt-capture, a job cost reporting, a certified payroll filing, an estimating, a progress billing, a field time, a subcontractor compliance or a route sales program needs, in the order the job uses them, and the token each one takes |
| [docs/sandbox.md](docs/sandbox.md) | Developer sandbox: a made-up company to build a program against, with the figures it should arrive at |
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
credentials live only in the `release` environment's secrets, never in
the repo).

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

Building something? `main` is the stable 2.33 line and takes bug and
security fixes only; new work goes to the
[`release-candidate`](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/tree/release-candidate)
branch, where the next version is built.
[CONTRIBUTING.md](CONTRIBUTING.md#two-lines-stable-and-release-candidate)
says which branch a pull request belongs on.

# Installation Guide

Ways to run SlowBooks Pro 2026.

---

## Option 0: Windows installer

**Recommended for Windows users.** No Docker, no WSL2, no command line —
SlowBooks Pro runs as a normal desktop app in its own window (no browser
tab). The installer is digitally signed, so Windows shows a verified
publisher instead of a SmartScreen warning.

### Steps

1. Download **`SlowBooksPro-Setup-x64.exe`** from the
   [latest release](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/latest)
   (or from [slowbookspro.com](https://www.slowbookspro.com)).
2. Double-click it and follow the wizard. The first page asks who it is
   for: **Install for me only** (no administrator needed) or **Install for
   all users** (asks for an administrator's password, installs into
   `Program Files`). A Start Menu entry (and optional Desktop shortcut) is
   created either way.
3. Launch **SlowBooks Pro 2026** — you'll be asked to create your first
   company, and the app opens in its own window.

The app is fully self-contained — **no Docker, no WSL2, no database server,
no Python install**. Your books are stored in ordinary files on your own
machine, under `%LOCALAPPDATA%\SlowBooksPro`, which upgrades and even
uninstalls leave untouched.

When a new version is released, the top of the sidebar shows an
**Update available** notice — download the new installer and run it over
the old install; your companies and settings are kept.

### Installing without administrator rights

On a work or managed PC where you are a standard user, run the installer as
yourself and choose **Install for me only** (the choice already picked). SlowBooks installs into
`%LOCALAPPDATA%\Programs\SlowBooks Pro 2026`, with its Start Menu entry and
its uninstaller (Settings → Apps) in your own account; no administrator
password is asked for. You do not need to run it "as administrator" or from
another account, and the installer can stay in your Downloads folder.

- **The first page always offers "Install for me only" first**, also when
  the installer was started with *Run as administrator*. An administrator
  who wants the Program Files install chooses **Install for all users** on
  that page (or runs the installer with `/ALLUSERS`).
- **Answering No at the administrator prompt closes the installer** without
  installing anything and without a message: that is Windows declining the
  elevation, not an error. Run the installer again and choose **Install for
  me only**, which needs no administrator.
- **Your books are in the same place either way**:
  `%LOCALAPPDATA%\SlowBooksPro`. Switching between a per-user and an
  all-users install keeps them.
- **Updates** install the way the copy already there was installed: run the
  new installer over a per-user copy and it updates it without asking which
  kind; over an all-users copy it asks for an administrator's password. If
  SlowBooks is already installed for all users and nobody can give that
  password, the installer says so and stops without changing anything: ask
  an administrator to run it, or to uninstall the all-users copy so you can
  install your own.
- **From a command line**, `SlowBooksPro-Setup-x64.exe /CURRENTUSER` installs
  for you only and `/ALLUSERS` for everyone, without the question (add
  `/SILENT` or `/VERYSILENT` for an unattended install).
- **The WebView2 runtime** (below): when it is missing, a per-user install
  sets it up for your account. When this computer has one installed for
  everyone that is too old, only an administrator can update it; the
  installer says so when it finishes, and SlowBooks offers your web browser
  until it is updated.
- **Server Edition** (a host other computers connect to) needs the
  all-users install: its startup task is an administrator's.

### Working with multiple companies

This install manages companies the way QuickBooks Desktop does: each company
is its own file, stored under `%LOCALAPPDATA%\SlowBooksPro\data\companies\`.
Every time you open SlowBooks Pro you're asked which company to open (or to
create a new one). To switch companies while it is open, use **Companies →
Switch company…**.

### Stopping the app

Just close the window — the server shuts down with it. If something ever gets
stuck, end the **SlowBooksPro** process from Task Manager.

### Troubleshooting

The app runs with no console window — quietly in the background like any
other desktop app. If something goes wrong before the app window can open, a
small popup explains it, and full details are written to
`%LOCALAPPDATA%\SlowBooksPro\data\launcher.log`.

### The portable .zip

The release also has a portable `SlowBooksPro-windows-x64.zip`. Before you
extract it, right-click the downloaded .zip, choose **Properties**, tick
**Unblock** at the bottom and press **OK**; then extract each version into
its own folder (for example `SlowBooks Pro 2.32.0`). If it was extracted
without that, SlowBooks Pro removes the download mark from its own .NET
DLLs when it starts, and says so in `launcher.log`. It keeps its books in
the same `%LOCALAPPDATA%\SlowBooksPro` as the installed app.

### Microsoft Edge WebView2 (the app window)

The app's window is drawn by Microsoft's Edge WebView2 runtime, which
Windows 11 has and most Windows 10 machines do too. SlowBooks needs
**version 101.0.1210.39 or later**: an older runtime cannot draw the window
at all. The installer installs the runtime when it is missing and updates it
when it is older than that (it downloads it from Microsoft, so it needs the
internet for that step).

When you open SlowBooks on a computer whose runtime is missing or older (the
portable .zip never sets it up, and an offline computer, or one whose updates
are held back, can stay on an old one), the app does not open a blank
window. It says the runtime is missing, or which version it found and which
it needs; gives Microsoft's download page,
<https://developer.microsoft.com/microsoft-edge/webview2/>; and offers to
open SlowBooks in your web browser meanwhile. Install or update the runtime
from that page (the Evergreen Bootstrapper), or run the SlowBooks installer,
which does it for you, then open SlowBooks. `launcher.log` records the
version found at every start. And if the window does open but the app
cannot start in it, the page says so in place of a white screen, with the
error to send to support.

### Where a saved PDF goes

**Save PDF** writes to `Documents\SlowBooks Pro\Documents` (an invoice, an
estimate, a statement) or `Documents\SlowBooks Pro\Reports` (a report), and the
notice afterwards gives the full place with a **Show in folder** button. If your
Documents folder is a OneDrive folder, the files there are copied to your
OneDrive like anything else in it, and the notice says so.

### Windows Defender "Controlled folder access"

Off by default on Windows 11, but some people (and most managed PCs) turn it
on. When it is on, Defender blocks any app it does not know from writing
into Documents, Downloads and the other protected folders — including a
OneDrive-redirected Documents — and a code signature earns no exception.
SlowBooks writes there in two places: **Save PDF / Save CSV** on reports go
to `Documents\SlowBooks Pro\Reports`, and **Save backup** copies the backup
to `Downloads`. If the write is refused, the app does not fail silently: the
PDF or CSV lands in `%LOCALAPPDATA%\SlowBooksPro\data\Reports` instead and
the notice says so (with a *Show in folder* button), and the backup notice
tells you it is still in the app's own `backups` folder. Defender's own toast
may or may not appear.

To let SlowBooks use your Documents and Downloads folders directly:
**Windows Security → Virus & threat protection → Ransomware protection →
Manage Controlled folder access → Allow an app through Controlled folder
access → Add an allowed app → Recently blocked apps**, and pick
`SlowBooksPro.exe` (or browse to `C:\Program Files\SlowBooks Pro 2026\`, or to
`%LOCALAPPDATA%\Programs\SlowBooks Pro 2026\` for an install for you only).

### Backups

Backups created from the Settings UI are simply snapshots of the open
company's `.db` file (stored in the app's `backups` folder). You can also copy
the company files in `%LOCALAPPDATA%\SlowBooksPro\data\companies\` anywhere
you like while the app is closed — each file is a complete company. Keep
`%LOCALAPPDATA%\SlowBooksPro\.env` with your copies: it holds the keys that
encrypt payroll bank numbers and saved credentials, which a restored company
needs. An encrypted company also has a `.db.keyring` beside it and a recovery
key you were shown once; keep that too.

#### Moving your books to another computer

1. On the old computer, **Settings → Backups → Backup / Restore → Create
   Backup**, then **Download** (it lands in `Downloads`). Copy that file to
   the new computer, with the old computer's `.env` if the company keeps
   payroll bank numbers or saved connections.
2. On the new computer, install SlowBooks Pro and, on the first screen,
   choose **Open a backup…** and pick the file (the dialog starts in
   Downloads until this computer has backups of its own, and with those after
   that). The company is added to the
   list under the name stored in the backup (with "(2)" after it if a
   company there already has that name) and opens at its sign-in screen;
   sign in with the same usernames and passwords as before. An encrypted
   backup asks for its recovery key and stays encrypted under it. An
   encrypted file cannot be told from a file that is not a backup until
   its recovery key opens it, so a key that does not open the file says the
   file may not be a backup at all.
3. If the old computer's `.env` came along and the new computer has no
   other company yet, close SlowBooks Pro and copy `PAYROLL_ENCRYPTION_SECRET`
   and `SETTINGS_ENCRYPTION_KEY` from the old `.env` into the new one:
   `%LOCALAPPDATA%\SlowBooksPro\.env` on Windows,
   `~/Library/Application Support/SlowBooksPro/.env` on a Mac. Payroll bank
   numbers and saved connections read with those keys.

To replace the books of a company that is already on the new computer
instead, open it and use **Settings → Backups → Backup / Restore → Restore
from a file…**: the file joins that company's list of backups and restores
like any other, with a safety copy taken first. A backup encrypted under
another key is checked when the restore asks for its recovery key, not
when it joins the list.

### Tradeoffs versus Option 1 (Docker + PostgreSQL)

Out of the box this path is single-user on one machine, with nothing to
administer — no `pg_dump`, no containers, no background services. The same
install also serves an office over the LAN as **Server Edition**
([docs/server-edition.md](docs/server-edition.md)): browser sign-ins with
roles, an audit trail that names who changed what, and a startup task that
serves the books before anyone logs in. Docker and PostgreSQL are for Linux
servers, Intel Macs and a cloud host.

---

## Option 0A: macOS desktop app

**Recommended for Apple Silicon Macs running macOS 15 or newer.** No Docker,
Python, or database server is required.

1. Download `SlowBooksPro-<version>-macos-arm64.dmg` from the
   [latest release](https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/latest).
2. Open the disk image and drag **SlowBooks Pro** to Applications.
3. Eject the image, then launch **SlowBooks Pro** from Applications.

The app is signed with an Apple Developer ID and notarized by Apple. Each
company is an ordinary SQLite file under
`~/Library/Application Support/SlowBooksPro/data/companies/`. Settings,
backups, uploads, and `launcher.log` live under the same `data` directory and
remain outside the app bundle during upgrades.

To bring your books over from another computer, Windows or Mac, see
[Moving your books to another computer](#moving-your-books-to-another-computer):
the steps are the same here.

This path has the same single-user tradeoffs as the Windows desktop app. The
app is built for Apple Silicon only; Intel Macs use Docker or the
developer-oriented native install below.

---

## Option 1: Docker (Windows, macOS, Linux)

> Putting it on a cloud server for your own company? [docs/cloud-hosting.md](docs/cloud-hosting.md)
> is the whole recipe: one VPS, Docker, a proxy with a real certificate, backups off the box.

**Recommended for Linux servers and Intel Macs.** One command, no
dependency headaches. Note: multi-user over the LAN does **not** require
Docker — Server Edition runs from the signed Windows installer (see
[docs/server-edition.md](docs/server-edition.md)).

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows/macOS) or Docker Engine + Docker Compose (Linux)

### Steps

```bash
git clone https://github.com/VonHoltenCodes/SlowBooks-Pro-2026.git
cd SlowBooks-Pro-2026
cp .env.example .env

# Set a strong encryption secret for employee bank PII. The app refuses to
# start against Postgres with the shipped dev default, an empty value or
# one shorter than 16 characters, so this is required:
#   Linux/macOS:  openssl rand -base64 32
#   any OS:       python -c "import secrets; print(secrets.token_urlsafe(32))"
# Put the result on the PAYROLL_ENCRYPTION_SECRET= line in .env.

docker compose up
```

Open **http://localhost:3001** in your browser.

> The compose stack is a **single-host** install: Postgres lives on the
> compose-internal network and the app serves plain HTTP on localhost.
> `docker-compose.yml` sets `SLOWBOOKS_PRIVATE_NETWORK=1`, which skips the
> two production startup checks for a TLS database connection and an HTTPS
> redirect, and `FORCE_HTTPS=false`, so http://localhost:3001 answers
> instead of redirecting. Leave `FORCE_HTTPS` unset in `.env` (a `true`
> there wins over the compose default and sends the browser to an https://
> address nothing answers). To serve beyond this host, use
> `docker-compose.prod.yml` behind a TLS proxy: [docs/cloud-hosting.md](docs/cloud-hosting.md)
> is the whole recipe, and [docs/tls-proxy-setup.md](docs/tls-proxy-setup.md)
> covers the proxy, `FORWARDED_ALLOW_IPS` and `RATE_LIMIT_STORAGE_URI`.

> The **About** box of a Docker build shows the version alone, such as
> `2.32.0`. To show the commit after it (`2.32.0+<commit>`), so two builds of
> one version can be told apart, build with
> `SLOWBOOKS_COMMIT=$(git rev-parse HEAD) docker compose up --build` (Linux
> and macOS shells; in PowerShell run `$env:SLOWBOOKS_COMMIT = git rev-parse HEAD`
> first, then `docker compose up --build`). It is optional.

> On Windows, **Option 0** avoids all of this (no Docker at all, secret
> generated for you, opens a desktop window, and serves the office as Server
> Edition from the same install).

### What happens on first run

1. PostgreSQL 17 starts and creates the `bookkeeper` database
2. Alembic runs all migrations (the complete schema — no table depends on app startup)
3. Chart of Accounts is seeded (57 accounts, including the payroll-liability accounts and 6810 Depreciation Expense; a corporation's or partnership's chart adds its equity accounts) and a default Equipment asset type
4. Uvicorn starts serving the app on port 3001
5. On first visit, a setup form asks for your name and email, the company name, the company email (optional), the legal entity, whether to use account numbers, and a password (at least 8 characters, typed twice)

### Loading demo data

To populate the IRS Publication 583 mock data (Henry Brown's Auto Body Shop):

```bash
docker compose exec slowbooks python scripts/seed_irs_mock_data.py
```

### Stopping and restarting

```bash
docker compose down          # stop (data persists in volumes)
docker compose up            # restart
docker compose down -v       # stop AND delete all data
```

### Changing the port

Edit `.env`:
```
APP_PORT=8080
```
Then `docker compose up` — the app will be at http://localhost:8080.

### Network exposure (defaults are loopback-only)

By default `docker compose up` binds both published ports to `127.0.0.1`, so
the app (`3001`) and Postgres (`5433`) answer on **this host only**. That keeps
the dev database — which ships with the default `bookkeeper` password — off the
LAN. To reach either from another machine, set the matching bind variable in
`.env` to `0.0.0.0`:

```
APP_BIND=0.0.0.0        # expose the app (put a TLS proxy in front first)
POSTGRES_BIND=0.0.0.0   # expose Postgres (set a real POSTGRES_PASSWORD first)
```

A port Docker publishes is opened by Docker itself, around a host firewall
such as `ufw`; the bind address is what keeps it off the network.

For production, use `docker-compose.prod.yml`, which publishes neither service
and expects your own TLS-terminating reverse proxy in front.

Wherever it is reachable, SlowBooks Pro tells search engines not to list it:
every response carries `X-Robots-Tag: noindex, nofollow, noarchive`, and
`/robots.txt` lets them fetch pages so they see it. That is no substitute for
the sign-in, a strong password and exposing the server no more than you need.
An address a search engine already lists drops out as it is crawled again; to
have it removed sooner, use that search engine's own removal request for a
site you control.

### Allowing a different browser origin

CORS defaults to `http://localhost:APP_PORT` and `http://127.0.0.1:APP_PORT`.
If the UI is served from a different host (reverse proxy, LAN IP, etc.), set
`CORS_ALLOW_ORIGINS` in `.env` to a comma-separated allowlist:

```
CORS_ALLOW_ORIGINS=https://books.example.com,https://admin.example.com
```

### Backups

Backups created from the Settings UI are stored in a Docker volume. To copy them out:

```bash
docker compose cp slowbooks:/app/backups ./my-backups
```

---

## Option 2: Native Install (Linux)

**Best for Linux development.** Direct install, no containers.

### Prerequisites

- Python 3.13 (CI gates against 3.13; 3.12 is verified working)
- PostgreSQL 17 (Docker image ships 17-alpine; older 16 still works for native installs)
- System libraries for WeasyPrint (see below)

### PDFs need WeasyPrint

Every Save PDF (invoices, statements, reports, checks, tax forms) is drawn
by WeasyPrint, which loads the Pango and Cairo libraries. The Windows
installer, the macOS app and the Docker image carry all of it. A source
install needs the `weasyprint` package (it is in `requirements.txt`) and
Pango on the system: the `apt install` line below on Linux,
`brew install pango` on macOS, and on a Windows server run from source the
Pango libraries that WeasyPrint's own installation guide names for Windows.
Without them the app still runs, Print still works (it is the browser's
own print of the same page), and each PDF route answers 503 with one
sentence pointing here instead of failing.

### Steps

```bash
# Install system dependencies (Ubuntu/Debian/Pop!_OS)
sudo apt install -y postgresql python3-venv libcairo2-dev libpango-1.0-0 \
    libpangocairo-1.0-0 libgdk-pixbuf-2.0-0 libffi-dev

# Optional — receipt scanning (Tier 2 OCR). The feature degrades
# gracefully without these; the Scan Receipt button just stays disabled.
# poppler-utils turns PDF receipts into images on Linux only: the Windows
# and macOS apps render PDFs with the OS and need nothing extra.
sudo apt install -y tesseract-ocr poppler-utils
# Only if you want the desktop window (python3 desktop_launcher.py) rather
# than a browser: pywebview renders through WebKitGTK and needs the
# GObject-introspection typelib, which is a separate package from the
# library itself.
sudo apt install -y gir1.2-webkit2-4.1

# Create database
sudo -u postgres createuser bookkeeper -P --createdb    # password: bookkeeper; --createdb lets Companies → New Company work
sudo -u postgres createdb bookkeeper -O bookkeeper

# Clone
git clone https://github.com/VonHoltenCodes/SlowBooks-Pro-2026.git
cd SlowBooks-Pro-2026

# Create a virtual environment and install into it.
# This is REQUIRED, not optional: Ubuntu 23.04+, Debian 12+, Pop!_OS 24.04
# and Fedora 38+ implement PEP 668, so a bare `pip install` into the system
# interpreter fails with "error: externally-managed-environment".
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Set up environment
cp .env.example .env
chmod 600 .env    # it holds the database password and the encryption secret
# Edit .env if your database credentials differ, and set these three:
#     APP_DEBUG=true                # a development install; see below
#     APP_HOST=127.0.0.1            # the example ships 0.0.0.0, the whole LAN
#     PAYROLL_ENCRYPTION_SECRET=    # paste the output of: openssl rand -base64 32
# The app refuses to start against PostgreSQL with that secret empty or
# shorter than 16 characters. Leave FORCE_HTTPS unset: with APP_DEBUG=true
# it defaults to false, and a true there 307-redirects http://localhost:3001
# to https://localhost:3001, where a native install serves no TLS.
# Production deployments keep APP_DEBUG=false (FORCE_HTTPS then defaults to
# true) and terminate TLS at a reverse proxy: docs/tls-proxy-setup.md.

# Run migrations and seed
alembic upgrade head
python scripts/seed_database.py

# Start the server
python run.py
```

Open **http://localhost:3001**.

> Every command above assumes the virtualenv is active (`source .venv/bin/activate`).
> Without activating it, use the explicit paths instead: `.venv/bin/alembic`,
> `.venv/bin/python`.

### Optional: Load demo data

In the app, **Try a sample company** on the Companies page builds Henry Brown's Auto Body Shop (the IRS Publication 583 example) as its own company file. From a checkout, the same data can be seeded into the current database:

```bash
python scripts/seed_irs_mock_data.py
```

---

## Option 3: Native Install (macOS)

Same as Linux but using Homebrew for system dependencies.

### Steps

```bash
# Install dependencies
brew install postgresql@17 python@3.13 cairo pango gdk-pixbuf libffi

# Start PostgreSQL. postgresql@17 is keg-only, so its commands are not on
# PATH until linked (or call them as $(brew --prefix postgresql@17)/bin/...).
brew services start postgresql@17
brew link --force postgresql@17

# Create database
createuser bookkeeper -P --createdb    # password: bookkeeper; --createdb lets Companies → New Company work
createdb bookkeeper -O bookkeeper

# Clone and install into a virtual environment (Homebrew's Python refuses a
# bare pip install, PEP 668)
git clone https://github.com/VonHoltenCodes/SlowBooks-Pro-2026.git
cd SlowBooks-Pro-2026
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# WeasyPrint (PDFs) finds Homebrew's pango and cairo through this; put it in
# your shell profile too
export DYLD_FALLBACK_LIBRARY_PATH="$(brew --prefix)/lib"

# Set up and run: the same .env edits as the Linux install above
# (APP_DEBUG=true, APP_HOST=127.0.0.1, a real PAYROLL_ENCRYPTION_SECRET)
cp .env.example .env
chmod 600 .env
alembic upgrade head
python scripts/seed_database.py
python run.py
```

---

## Updating SlowBooks Pro

The app tells you when a new version is out, in a notice at the top of the
menu. How you install it depends on how SlowBooks Pro was installed:

- **Windows and macOS desktop app.** Download the new installer or disk
  image from the notice's link and run it over the copy you have; your
  books stay where they are. An administrator can turn on **Install updates
  from inside the app** (the notice then offers **Update now**), or
  **Install updates automatically**, both under Settings → Users and
  security → Updates and both off unless turned on.
- **Install updates automatically** takes stable releases only and waits 3
  days after a version first appears. On Windows, a copy installed for you
  only is updated with no windows when you close SlowBooks Pro (or the next
  time you open it, if that was missed); a copy installed for everyone asks
  first, because Windows needs an administrator's permission. On a Mac it
  downloads and checks the disk image, and when you close SlowBooks Pro it
  opens the image and asks you to drag SlowBooks Pro to Applications. A copy
  of every company file is made first, in the backups folder, with
  `before-update` in its name.
- **Server Edition on Windows.** Run the new installer on the host, or turn
  on **Update this server overnight**: see
  [Server Edition](docs/server-edition.md#updating-stopping-and-starting).
- **Linux, from the source.** Pull the new source and start it again; it
  does not update itself.
- **Docker.** Pull the new image and start the container again; it does not
  update itself.

## Upgrading a company file from before 2.29.0

SlowBooks Pro upgrades a company file the first time a new version opens
it. From 2.32.0 on, that upgrade starts at 2.29.0 (October 2026): a company
file, or a backup, that has not been opened since a release before 2.29.0
is left exactly as it is, and the app says so in one sentence:

> This company file is from before SlowBooks Pro 2.29.0. Open it once with
> 2.31.14, then upgrade: https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/tag/v2.31.14

The company picker shows the same sentence under that file, and every other
company opens as before. To bring the file forward:

1. Install **2.31.14** from its release page,
   <https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/tag/v2.31.14>
   (the Windows and macOS installers stay downloadable there), over the
   current install. Your companies and settings are kept.
2. Open the company file once, and sign in: 2.31.14 upgrades it from any
   earlier release.
3. Install the current release again. It opens the file as usual.

The same applies to a backup from before 2.29.0: restore it with 2.31.14,
then upgrade. A restore on the current release refuses it before anything
is written, and the books you have are left as they are.

Docker and native installs: `alembic upgrade head` refuses a database from
before 2.29.0 with the same sentence and changes nothing. Run the 2.31.14
image (`git checkout v2.31.14` for a native install) against it once with
`alembic upgrade head`, then come back to the current release. A new,
empty database is not affected: it is built through every migration as
before.

---

## Troubleshooting

### WeasyPrint fails with "cannot load library" (macOS/Linux native)

WeasyPrint needs Cairo and Pango. Install them:

```bash
# Ubuntu/Debian
sudo apt install libcairo2-dev libpango-1.0-0 libpangocairo-1.0-0 libgdk-pixbuf-2.0-0

# macOS
brew install cairo pango gdk-pixbuf
```

If using Docker, this is handled automatically.

### Port 3001 already in use

Change the port in `.env`:
```
APP_PORT=3002
```

### Database connection refused

- **Docker:** Make sure `docker compose up` is running and postgres is healthy: `docker compose ps`
- **Native:** Make sure PostgreSQL is running: `sudo systemctl status postgresql`

### "pg_dump not found" when creating backups

- **Docker:** This is included in the container automatically.
- **Native Linux:** `sudo apt install postgresql-client`
- **Native macOS:** `brew install postgresql@17`

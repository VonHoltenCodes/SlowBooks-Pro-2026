# Backups

Every company's backups are made, listed and restored under **Settings →
Backups → Backup / Restore**. They go to one fixed folder: the `backups`
folder in the data folder on the desktop app and on a Server Edition host,
`/app/backups` (the `slowbooks_backups` volume) under Docker. There is no
setting for another folder. Each backup is named for its company
(`harbor-light-bakery_20261217_093000.db`), and the page lists only the open
company's.

- **Create Backup** makes one now. A company kept in a company file is copied
  with SQLite's own backup method, which takes a consistent copy while the app
  is running; a company on PostgreSQL is dumped with `pg_dump`.
- **Restore…** beside a backup in the list replaces the company with it, after
  a safety backup of the books as they are. The backups made here never need
  to be downloaded first. **Restore from a file…** is for a backup from
  somewhere else: made on another computer, or downloaded earlier.
- **Open a backup…** on the desktop app's first screen starts in this
  computer's backups folder once it holds a backup, and in Downloads until
  then. The backup opened is added to the list as a company of its own.
- An encrypted company file's backups are encrypted under the same key
  ([company-file-encryption.md](company-file-encryption.md)).
- A backup is the whole company, so it carries the keys and passwords saved
  in Settings, encrypted as they are in the company itself. The install that
  made the backup can open them; keep a backup where you would keep the
  company file.
- On an install with a firm profile
  ([server-edition.md](server-edition.md), "A firm profile"), a company
  backup does not hold the firm's passwords. A dated copy of the firm profile
  (`firm-directory-<date>.json`) is put in the same folder whenever a backup
  is made and the profile has changed; the newest ten are kept. Keep them
  together.
- `scripts/backup.sh` backs up a PostgreSQL database from the command line and
  can run from cron ([operations.md](operations.md)).

## A backup when the company closes

Under the list's buttons, **Automatic backup when the company closes** has a
box, **Make a backup each time this company closes**, and **Automatic backups
to keep**. A new company starts with it on (since 2.33.3), however it is made:
in the desktop app, under Companies, or by a server's first start. In a
company made with an earlier version it stays as it was: off, unless an
administrator has turned it on. An administrator turns it on or off and
presses **Save automatic backups**; no other role, and no API token (the AI
assistant's included), can change it. Each company has its own setting, kept
in its books.

When it is on, SlowBooks Pro makes one backup each time the company closes:

| Where | What closes the company |
|---|---|
| Desktop app (Windows, macOS, Linux) | Quitting the app (closing its window, or Command-Q on a Mac); Sign out, Switch company and Choose a different company, which go back to the company list; and ending a run without a window (Ctrl+C, or OK in the box a browser run shows). If the app is ended without a chance to ask (End task, a crash), the company's server makes it before it exits. |
| Server Edition started by the launcher (`--serve-lan`) | The server stopping (Ctrl+C, or the launcher ended). Every company the server opened since it started gets its own backup. |
| Docker or a server started with `uvicorn` | The server stopping (`docker compose stop`, `down`, a restart). |

The backup is made the same way as **Create Backup**, in the same folder, and
its name ends in `-at-close`
(`harbor-light-bakery_20261217_093000-at-close.db`). The list marks it "made
automatically when the company closed". There is no schedule and nothing runs
in the background: one backup per close.

**How many are kept.** The newest 5, unless the administrator chose another
number from 1 to 30. After each new automatic backup is made, the older
automatic ones beyond that number are deleted, files and records. Lowering the
number takes effect at the next close.

**Backups made by hand are never removed.** A backup counts as automatic only
when its record in the company's books says it was made at close. A backup
made with Create Backup, the safety backup a restore takes, a file brought in
with Restore from a file, and a file copied into the folder by hand are never
deleted by it, whatever their names. Another company's backups are never
touched either.

**When it cannot be made.** A backup at close never holds up closing and never
touches your books. If it cannot be made (the disk is full, the backups folder
cannot be written to, the app was stopped before the copy finished), it is
written to the log, nothing older is removed, and the next time the company
opens an administrator sees a notice at the top of the window saying the
automatic backup was not made, when, and why. It stays until they press
**Dismiss**, or until a later close makes its backup: the notice only ever
describes the most recent close. A copy cut off part-way is written under a hidden name
(`.…-at-close.db.partial`) and never appears as a backup; the next close
deletes it.

**Encrypted company files.** The automatic backup of an encrypted company is
encrypted under the same key, exactly like one made by hand, with no
passphrase to type: the key is already open while the company is. If the key
is not at hand, no copy is made at all (never an unencrypted one), and the
notice says so.

**PostgreSQL.** A company on PostgreSQL gets it wherever Create Backup works
there: the server must have `pg_dump` (the Docker image does). Without it the
box cannot be turned on and says why, and a new company starts with it off;
keep using `scripts/backup.sh`. Docker's
own default gives a stopping container 10 seconds; the compose files in this
repository give SlowBooks Pro 2 minutes (`stop_grace_period`) so a large dump
at close is not cut off. If you run the image another way, give it the same.

**How long it takes.** The copy is a straight read and write of the company
file. Measured on a desktop with an NVMe drive: a 1 GB company file took about
3 seconds, and about 12 seconds when encrypted; most company files are far
smaller and take well under a second. The desktop app waits for it before it
stops the company's server, up to 2 minutes; past that the company is closed
anyway and the next open shows the notice.

**Two closes at once.** Each close claims the company first, with a hidden
file in the backups folder (`.at-close-<company>.claim`). On a server run with
several worker processes (Docker's default of 2), every worker stops at the
same moment: the first to claim the company makes the backup and the others
make none.

### For administrators of a server

- The API: `GET /api/backups/at-close` (the setting, whether it can be turned
  on here, and for an administrator the notice), `PUT /api/backups/at-close`
  with `{"enabled": true, "keep": 5}` (an administrator signed in; 422 for a
  number outside 1 to 30, 409 where it cannot work), and
  `POST /api/backups/at-close/dismiss`.
- Automatic backups are rows in the `backups` table with `backup_type`
  `at-close`. No migration was needed.

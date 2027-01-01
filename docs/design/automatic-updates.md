# Automatic updates (#1991)

**Status: BUILT on the release-candidate line, and NOT YET RUN on a real
Windows or Mac.** The rules, the kept state, the setting, the night's
sequence and the report after a restart are covered by unit tests with a
clock and stand-ins. Everything that touches Windows or macOS (the apply
script, the scheduled task, the folder permissions, the silent installer
run, the held file, the disk image) has only been read, never executed.
"What has never run" below lists it, and "Drills" is what to do on real
machines before this ships.

An administrator can turn on **Install updates automatically** under
Settings → Users and security → Updates. It is off unless turned on. The
check for a new version, and its notice, are not part of this and cannot be
turned off.

## What it does, by install

| Install | What happens with the choice on |
|---|---|
| Server Edition on Windows (all-users install, started by the `SlowBooksProServer` task as SYSTEM) | The server updates itself overnight. |
| Windows desktop app, installed for one person | Installs with no windows when the app is closed, or at the next start if that was missed. |
| Windows desktop app, installed for everyone | Downloads and checks in the background; at close (or the next start) it asks, then Windows shows its permission prompt. |
| macOS app | Downloads and checks in the background; at close it opens the disk image and asks the person to drag the app to Applications. Nothing is replaced for them. |
| Linux, Docker, a copy run from the source, a portable copy, a Server Edition host that is not the all-users install run by its task | Not offered. Settings shows one sentence saying how that install is updated. |

Rules that hold everywhere:

- **Stable releases and their patches only.** A version with anything after
  `x.y.z` (a release candidate, a beta) is never taken. A copy that is
  itself a release candidate takes the stable release it is a candidate for.
- **The installer comes from the published version's own release, and is
  that version.** An automatic update downloads only from
  `github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/download/v<version>/`
  (the folder is the published version's, exactly), follows a redirect only
  to GitHub's storage for this repository's release files, and accepts the
  installer only when its own version is the published one: not older and
  not newer. `dl.slowbookspro.com`, where the release list itself is
  published, is not a source for an automatic update. (**Update now**, which
  a person starts and clicks through, still accepts
  `dl.slowbookspro.com/releases/v<version>/` and an installer whose own
  version is newer than the published number; it too is never redirected to
  another release's file.)
- **Three days.** Nothing is downloaded until three days after *this
  install* first saw the version. If the clock is set back so that the
  first sighting is in the future, the three days start again from now.
  A limit, left as it is: the three days are read from the computer's
  clock, so a clock set forward three days (by a person, or by a wrong
  time source) ends the wait at once. Nothing else is skipped by it: the
  installer's source, signature, checksum and version are checked all the
  same, and the release list must still name the version.
- **A version whose install failed is never tried again by itself.** The
  next version is taken as usual. "Failed" means the install was started
  and the version it started from is still the one running (or an older
  one). If a newer version is running instead, someone installed it by
  hand meanwhile: the install under way is closed as overtaken (Audit Log:
  `overtaken`), nothing is marked failed and nobody is told.
- **A download (or any step before the install) that fails is tried on
  three nights (days, on a desktop), then an administrator is told** and it
  stops for that version. Turning the choice off and on again is "try once
  more". Every way a step can go wrong counts, planned for or not: a check
  that refuses the file, a file another program has open, a system tool
  that never answers, backups that cannot be made, a task that will not
  start. The one exception is a staged installer that is simply gone on a
  desktop: its record is dropped and it is downloaded again, with nothing
  counted.
- **Only an administrator signed in** changes the choice. An API token and
  an AI assistant cannot change it, and no API operation starts an
  install: the paths under `/api/system/auto-update` are refused to every
  token and are in no API pack.
- **Every attempt and result is in the Audit Log** (table `app_updates`;
  action `SETTING` for a change of the choice, `AUTO` for what the update
  did, user "automatic update"). On a server with several companies the
  line is written to each one.

## Where things are kept

One folder per install, not moved by `--data-dir`:

| Install | Folder |
|---|---|
| Windows server | `C:\ProgramData\SlowBooksPro` (ProgramData as Windows reports it, not from the environment) |
| Windows desktop | `%LOCALAPPDATA%\SlowBooksPro` |
| macOS | `~/Library/Application Support/SlowBooksPro` |

In it: `auto-update.json` (the choice and the hour), `update-state.json`
(first sightings, failures, what is staged, the install under way, the last
result, the notice, the last attempts) and `updates\` (the staged installer
under its fixed name, and on a server `plan.json`, `apply.ps1`, `task.xml`,
`apply-progress.json`, `apply-done.json`, `migrated.log`, `apply.log`,
`install.log`, `app-backup\`). For the desktop app also
`update-running.lock` and `update-work.lock`, two empty files that are
only ever locked (below, "More than one copy").

`update-state.json` is written whole to a file beside it and moved into
place (the move is tried again for half a second when Windows refuses it
because something has the file open). Reading it:

- **A file that cannot be opened just now** (another program has it open)
  is "not now", after a few tries: the night's tick or the desktop step is
  skipped, the Settings page is answered without a status line or notice,
  and turning the choice on is refused with "try again in a moment".
  Nothing is renamed or replaced.
- **A file whose text is not the record** (not JSON, or not an object) is
  moved aside as `update-state.json.unreadable-<UTC time>` (the ten newest
  are kept) and a new record is started, carrying a notice for the next
  administrator that says so. What the old record held (the versions that
  failed, the first sightings, the nights counted) is not carried over: a
  version that failed before may be tried once more.
- **A page load never renames anything.** Only the update's own thread and
  the launcher's step set a file aside.

Inside one server process the record has a lock, so that the night (or
the desktop app's download) and the Settings page do not write over each
other. The lock is held only to read the record and to write it, never
across the download, the signature checks, the backups or a question to
the release list, which can take minutes: the work is done on a copy, and
what it changed is then put onto the record as it is on disk by then. So
a notice dismissed during a download stays dismissed, and the Settings
page never waits for a download. If someone else changed the same part of
the record meanwhile, the work is given up and nothing is written (the
next tick starts from the record as it is); a server hands nothing over
when the choice was turned off during the backups, or when the record of
the staged installer is no longer the one it just checked. The server
writes the staged download to the record before it goes on to the
backups.

Permissions:

- **Windows server:** the folder and `updates\` are created with, and on
  every use checked to have, exactly `O:SYG:SYD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)`
  or the same with the Administrators group as owner: owned by SYSTEM or
  Administrators, inheritance from above cut, full control for SYSTEM and
  Administrators and no entry for anyone else. If the folder exists and
  anyone else owns it or has any entry on it, automatic updates are shown
  as not available and nothing is staged. `serveredition-install.ps1` now
  sets the owner to Administrators (it already set the two entries).
- **Windows desktop:** the person's own profile folder; no permissions are
  set. Other ordinary users of the computer cannot write there. The person,
  and anything running as them, can. A staging folder that is a link or a
  junction (any reparse point) is refused, as one that is a symbolic link
  is on every system.
- **macOS:** `updates/` is mode 0700 and the staged disk image 0600.

## Server Edition: the night

The setting is one for the machine. An administrator of any company the
server serves may set it, and the change is written to every company's
Audit Log.

A thread in the server wakes once a minute. Inside the window (the four
hours after the chosen hour, 2 AM by the server's clock unless changed):

1. Reads the release list (once a night; again after 30 minutes if it
   could not be read).
2. Applies the rules above. If the version must wait, or failed before,
   that is the night's answer.
3. Downloads the installer and runs every check **Update now** runs
   (SHA-256 against the published one; a valid Authenticode signature that
   chains to a trusted root and is the publisher's) and, in place of Update
   now's "not older", requires the installer's own version to be the
   published one, then moves it into `updates\` under its fixed name.
4. Waits until the server is **quiet**: nothing in flight, and no activity
   for 15 minutes. A server that just started counts from its start.
   - *In flight:* every request being answered, and the server's own
     background work while it runs (entering the day's memorized
     transactions, the hourly check of Stripe invoices, the weekly refresh
     of the email sign-in).
   - *Activity:* a signed-in person's request; an API token's write (its
     reads are a program polling, not someone working); a request to the
     employee portal, the customer pay page or a print sheet, which carry
     no sign-in; and a person typing or clicking in the app, which the
     page reports with one small read (`GET /api/system/activity`) at most
     every five minutes while the tab is showing and someone is signed in.
     So a long form being filled in counts, though it sends nothing else;
     the server can be up to five minutes short of the full 15 after the
     last keystroke.
   - *Neither:* health checks, the update notice's own polling, the
     sign-in screen, the app's own files, and payment providers' webhooks.
5. Checks the staged file again, every check, and refuses it if it is a
   link, has another size, or is not newer than the running version.
6. Makes a backup of every company the way the backup at close does
   (SQLite's online backup, under the file's key when it is encrypted),
   recorded in that company's books as `before-update`. These are never
   pruned. A company the server lists but does not open has its file
   copied as it lies. If any company cannot be backed up, nothing is
   installed that night. That includes the list itself: a company list
   (`companies.json`) that is there and cannot be read, or an entry in it
   whose file name is not one, is a failed backup, never a shorter list.
   A listed company whose file is no longer in the company folder has
   nothing to copy and does not stop the install.
7. Checks once more that the server is still quiet.
8. Records that an install is under way, writes `plan.json` and a fresh
   copy of the build's own `apply.ps1`, registers the one-shot task
   `SlowBooksProUpdate` and starts it.

If the server is never quiet inside the window, it tries the next night.
After seven such nights in a row an administrator is told. A night is
written to `update-state.json` as busy the first time the server is found
busy in it, and counted when its window is over, whether the server was
running then or was restarted (or down) in between.

"Not tonight" is kept in the server's memory as well as in
`update-state.json`. If the record cannot be written (a full disk, a file
something else holds), what the tick did is not on disk, so the night is
over for this server all the same: nothing is downloaded a second time
that night, the Audit Log gets one line (`record`, `failed`), and the next
night starts fresh. Nothing is ever handed to the task unless the record
that an install is under way was written first.

### The task and the script

The task runs as SYSTEM. Its whole command line is

```
C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "C:\ProgramData\SlowBooksPro\updates\apply.ps1"
```

with both paths as Windows itself reports them. Nothing from the network
and nothing from a company file is in it. The task has a start-up trigger
as well, so an update cut off by a power failure is picked up.

`apply.ps1` (source: `scripts/windows/auto-update-apply.ps1`) takes no
arguments. It reads `plan.json` from its own folder and checks each of its
five values against a strict pattern before using it (a 64-character hex
SHA-256, two version numbers, an IPv4 address, a port). None of them is
ever placed in a command line. It reads the program folder from the
all-users uninstall key in the registry. Then:

1. Opens the installer for reading with sharing that lets others only
   read, and keeps it open until the installer has exited. With the file
   held: the SHA-256, `Get-AuthenticodeSignature` is `Valid`, the signer's
   subject is the publisher's, the product version is the plan's. Any failure: nothing is touched, the server keeps running.
2. Ends the `SlowBooksProServer` task, waits for the program to stop
   (stopping what is left after two minutes), clears `migrated.log`, and
   copies the program folder to `updates\app-backup` with `robocopy /MIR`.
3. Runs the installer with exactly
   `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ALLUSERS /LOG="<updates>\install.log"`
   and waits up to 30 minutes.
4. Starts the server's task and waits up to 10 minutes for
   `http://127.0.0.1:<port>/health` to report the new version.
5. If it does not:
   - the installer exited with an error and the old server answers: said
     so, nothing more is done;
   - `migrated.log` is not empty: **the new version is left in place** and
     the report says so. The new launcher writes a line to that file
     before it brings a company file up to its version (only while the
     script's progress file is there), so a file that may have been
     migrated is never handed back to a program that cannot open it;
   - otherwise the program folder is copied back from `app-backup`, the
     task is started, and the old version is waited for.
6. Writes `apply_result` into `update-state.json`, then
   `apply-done.json`, deletes the installer and the plan, and deletes its
   own task.

A second run (the start-up trigger after a power cut) reads
`apply-progress.json` and carries on from the step it was in. There is no
third run: it starts the server and reports.

### After the restart

The server (whichever version is now running) reads the report once
`apply-done.json` is there, or six hours after the hand-over if it never
appears. The six hours are counted from the hand-over itself (not from
before the download and the backups). If the clock is set back while the
script works, so that the hand-over lies in the future, the six hours
start again from the clock as it now is: the install is neither called
lost at once nor waited on for ever. If the running version is the new one
the update is recorded as installed; if it is a newer one still, as
overtaken (above); otherwise the version is marked failed. For installed
and failed there is one Audit Log line in each company and a notice that
every administrator sees at sign-in until one of them dismisses it. There
is one notice at a time: while a notice that an install failed has not
been dismissed, a later "the server has not been quiet" or "the download
was given up on" notice does not take its place (news of a later install,
good or bad, does).
Settings shows how the last automatic install ended.

### The WebView2 step

The installer runs Microsoft's WebView2 bootstrapper when the registry
shows no runtime, or one older than the app's window needs. On a server
with no runtime that step would have run under SYSTEM with nobody at the
screen, downloading from Microsoft, and a failure shows a message box
(suppressed in a silent run). A server host opens no window, so the step
is now skipped when the install is for all users and the
`SlowBooksProServer` task exists (`IsServerHost` in the installer script).
This also applies when an administrator runs the installer by hand on a
server host.

## The desktop app on Windows

While the app is open, its server checks two minutes after it starts and
every four hours, and stages the installer once the version's three days
have passed. Each check that finds the staged version still named by the
release list records when; a check that finds the list naming another
version, another file for it, or nothing newer than the running copy
removes the staged installer (Audit Log: `withdrawn`).

The launcher installs, with no server running: after the window has closed
(the company's server has stopped and its backup at close has run), or,
if that was missed, before the window opens at the next start. "No server
running" is checked, not assumed (below, "More than one copy"): a copy
that is not the only one running installs nothing. It:

1. makes sure the release list still names the staged version: the app's
   own check said so within the last 24 hours, or the launcher asks the
   list itself (waiting at most 5 seconds to connect and 10 for the
   answer). A list that names something else removes the staged installer
   and installs nothing. A list that cannot be reached leaves the update
   for another close: nothing is counted as failed and nobody is told;
2. opens the staged file so that others can only read it, and keeps it
   open until the installer has finished or has ended the launcher;
3. checks it again, every check;
4. for an all-users install, asks (once a day if the answer is no);
5. copies every company file in the list into the backups folder as
   `<company>_<date>_<time>-before-update.db` (a file closed cleanly is
   copied as it lies; one with changes still in its journal goes through
   SQLite). A list that cannot be read, a list that is missing while
   there are company files, an entry whose file name is not one, or a
   file that cannot be copied, stops the install and counts as a failed
   try. No list and no company file is "no companies yet" and stops
   nothing. The record keeps which company files were copied for this
   version and on which day: a second close the same day, after one that
   stopped on a company that could not be copied, copies only the ones
   still missing. On a later day every file is copied again, since the
   install follows at once and the books have changed;
6. records the install as under way and runs the installer with
   `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`, `/CURRENTUSER` or
   `/ALLUSERS`, `/LOG=<updates>\install.log`, and at a start `/RELAUNCH`,
   which makes the installer open the app again as the person.

When the app next starts, its server compares the running version with the
one that was being installed: installed, overtaken by a newer version
installed by hand, or failed (never tried again by itself). An install
started under five minutes ago that has not reported is left alone; the
five minutes are counted from when the installer was started (after the
question and the copies), and start again if the clock was set back
since.

### More than one copy

The app's own lock is one per data folder, so a second window opened on
another data folder (`--data-dir`) runs beside the first, with its own
server. The update's record and the staged installer are one per person.
Two lock files beside the record keep the copies out of each other's way.
They are the system's own locks on an open file (`flock`; `LockFileEx` on
Windows), gone when the process ends however it ends.

- **`update-running.lock`:** every copy holds a share of it from before
  its window opens until its process ends, whether or not automatic
  updates are on (a copy started before they were turned on must be known
  to the others). The install step, at a close or at a start, gives up
  its share and asks for the whole file; while any other copy holds a
  share it is refused, takes its share again, and does nothing at all
  (the record is not even read): the last copy to close installs. A copy
  started while another is at its install step gets no share; it opens as
  usual and installs nothing itself.
- **`update-work.lock`:** held whole, for as long as the work takes, by the
  one copy whose server is looking at the list and downloading, and by a
  copy at its install step. A server that finds it taken skips that look
  (four hours later it looks again). It is a second file because the
  download is the work of the app's server, a process of its own, which
  could never have the first file whole: its own window holds a share.

A lock that cannot be made or taken, or a question that fails, is read as
"not this time". Limits: the locks are per person, like the record, so on
an all-users install two people signed in to the same computer at once do
not see each other's copies; and a copy run with `--serve-lan` from the
same program folder holds no share.

## macOS

The disk image is staged the same way, and the same two lock files
apply. At close the launcher makes sure the release list still names it
(as on Windows), checks it again, copies every company file, opens the
image with `/usr/bin/open` and shows a message asking the person to drag
SlowBooks Pro to Applications. It does this once a day until the new
version is the one running. Not dragging it over is not a failure.

The company files are copied once for each offered version, not at every
one of those closes: after one whole run, the later days check the image,
open it and show the message only. So the copy can be some days older
than the day the person drags the app over; the app's own backup at close
is separate and goes on as it is set. A run in which a company could not
be copied is not that one run: the copies are made again the next day.

## Threat model, in plain words

**The release list's host is taken over.** The attacker can publish any
version number, address and SHA-256. They cannot make this install run
their file: whatever the SHA-256 says, the file must carry a valid
signature by the SlowBooks Pro publisher (Windows) or pass Gatekeeper as
notarized with the publisher's Team ID (macOS). They cannot make it run a
*different, genuinely signed* installer either (an old one, a release
candidate, a later version not yet released as stable): the address must
be the published version's own GitHub release, the download is redirected
only to GitHub's storage for this repository's release files, and the
installer's own version must be the published one, which must be newer
than the running one. The release list's host is not itself a source, so
controlling it gives no place to put a file. They can withhold updates;
the notice of a new version comes from the same list, so that is not new.
The three-day wait gives time to pull a bad release before any install
takes it.

What the version number cannot do: a release candidate is stamped with the
number of the release it is a candidate for (`2.35.0-rc.1` and `2.35.0`
both read `2.35.0`), so the number alone does not tell them apart. The
address does: a release candidate's files are in a folder named for the
candidate (`v2.35.0-rc.1`), which is never the published version's folder.

**The signing identity itself is stolen.** Out of scope: a file signed by
the publisher is trusted, here as in **Update now** and as by Windows.

**The staged file is swapped after it was checked.** On a server only
SYSTEM and Administrators can write to the folder, and that is checked
each time. The file is checked again by the server before the backups, and
a last time by the script immediately before it runs, with the file held
open so nothing can replace it between the check and the run. The script,
the plan and the task definition are in the same folder, and the script is
written afresh from the program folder at each hand-over. On a desktop the
folder is the person's own; the launcher holds the file from before the
check until the installer is running.

**A hostile ordinary user of the computer.** They cannot write to the
server's folder or the program folder, cannot register or change the task,
and cannot change the choice (an administrator of a company, signed in).
They can keep the server busy so that it is never quiet, and so can
anyone who can reach the customer pay page or the employee portal, which
count as activity and need no sign-in; after seven nights an administrator
is told. On a desktop installed for everyone, the
update still needs an administrator's approval at Windows' prompt.

**A hostile administrator of one served company.** They can turn the
choice on or off for the machine; that is the decided design, and the
change is in every company's Audit Log. They cannot choose what is
installed or from where.

**Something running as the person on a desktop.** It can already do
whatever that person can, including replacing a per-user install. For an
all-users install it could try to swap the staged file to get its own
program approved at the permission prompt; the held handle and the check
immediately before the run are there for that, and the prompt shows the
publisher of what is asking.

**Values from the network or a company file in a command line.** There are
none. The task's command line is constant. The installer's switches are
fixed text plus a log path under the update folder. `plan.json` is data,
pattern-checked, and used only for comparison and for the health address.

## What has never run

- `scripts/windows/auto-update-apply.ps1`, at all. There is no PowerShell
  on the build machine; the tests read it as text.
- Every function in `app/services/auto_update_windows.py` that calls
  Windows: reading and setting the folder's security descriptor, the
  known-folder lookup, whether the process is SYSTEM, the registry read of
  how the copy was installed, `schtasks` (query, create from XML, run,
  delete), and holding the staged file open.
- The scheduled task's XML as Windows reads it.
- The installer changes (`IsServerHost`, `WantsRelaunch`, the second
  launch entry). The installer is compiled only in CI on Windows.
- The silent installer run from the desktop launcher, for one person and
  for everyone, including whether the installer's own "stop every
  SlowBooksPro.exe" step leaves the installer it was started from alone
  (Update now starts the installer the same way).
- The `icacls /setowner` line in `serveredition-install.ps1`.
- Anything on macOS: opening the staged image, the message, the checks on
  a real disk image.
- The two lock files on Windows (`LockFileEx` through `ctypes`, in
  `app/services/auto_update_lock.py`) and on macOS (`flock`). The tests
  run the same code on Linux and, in CI, on Windows and macOS with two
  opens in one process; two real copies of the app were never run.
- The exact-version check against a real signed installer and a real disk
  image, and GitHub's real redirect from the release address straight to
  its storage hosts (an automatic download is allowed no other hop).
- The moves into place of `update-state.json` and `companies.json` while
  another program has them open (the retry, and for the company list the
  fall back to writing in place), and the apply script writing the record
  while the server reads it.
- The page's "someone is at the screen" read in the desktop app's own
  window (WebView2, WKWebView): that `keydown` and `pointerdown` reach the
  document there as in a browser.
- The browser tests for the Settings screen
  (`tests/test_browser_auto_update_1991.py`) were written and not run.

Specific doubts to settle on a real machine:

1. The signer's subject. The script compares
   `SignerCertificate.Subject` with the same text the app compares with
   (`CN=trenton von holten, O=trenton von holten, L=Shorewood, S=il, C=US`).
   If .NET formats the subject differently from the app's own reading, the
   script refuses every installer. It fails safe, but the drill must show
   a real update passing.
2. Whether an execution policy set by Group Policy overrides
   `-ExecutionPolicy Bypass` for the task (it does when the policy is set
   by GPO; the script would not run, and the server reports the update as
   never having reported back after six hours).
3. Whether `/ALLUSERS` from a non-elevated launcher raises Windows' prompt
   by itself in a `/VERYSILENT` run, as Inno Setup documents.
4. Whether ending the server's task stops the server's child process in
   time, and whether the installer's start of the task and the script's
   own start of it get in each other's way.
5. What owner a folder created by `serveredition-install.ps1` before this
   change has. If it is the administrator's own account, automatic updates
   show as not available until the install script is run again.

## Drills

Do these on real machines, with a test release list. Each names what to
look for.

### Windows server

1. **A plain update.** Choice on, version past its three days, nobody
   signed in. Expect: installer staged, a `before-update` backup for each
   company, the server away a few minutes, back on the new version, a
   notice at the next administrator sign-in, one `AUTO` line per step in
   each company's Audit Log, `SlowBooksProUpdate` gone from Task Scheduler.
2. **Someone signed in.** Keep a session working through the window.
   Expect: nothing installed, tried the next night. Then stop working for
   16 minutes inside the window: it installs.
3. **Someone signs in during the backups.** Expect: no hand-over; later
   the same night, when quiet, it installs without making the backups twice.
4. **Power loss mid-install.** Cut power while the installer runs.
   Expect: at start-up the task runs again, carries on, and ends with the
   server up and a report. Cut it twice: the server is started as it is
   and the report says it was interrupted twice.
5. **The installer fails.** Use an installer that exits with an error
   (for example, a full disk). Expect: the old server answers again, the
   version is marked failed, a notice says so.
6. **The new version does not start, no file migrated.** Break the new
   version's start before it reaches any company. Expect: the program
   folder put back, the old version serving, the notice says so.
7. **The new version does not start, a file migrated.** Let it migrate
   one company and then fail. Expect: `migrated.log` has a line, the new
   version is left in place, the result says so and that the server needs
   attention. The server is not silently down: `update-state.json` holds
   the result.
8. **The night after a failure.** Expect: that version is not tried again;
   a later version is taken after its own three days.
9. **No all-users install.** A per-user install, a portable copy, or the
   server started by hand. Expect: Settings shows "Not available here" and
   why; nothing is staged.
10. **The clock.** Set it forward three days: the wait for a version
    first seen today is over at once (a known limit), and every other
    check is still made. Set it back: the wait starts again. Set it back
    during an install: the six hours start again, the install is not
    called lost. Change the time zone across the window.
11. **A swapped file.** As an administrator, replace the staged installer
    after staging. Expect: refused, deleted, downloaded again another
    night. As an ordinary user: cannot write to the folder at all.
12. **A folder open to others.** Grant Users write on
    `C:\ProgramData\SlowBooksPro`. Expect: not available, with the sentence.
13. **Group Policy execution policy** set to AllSigned. Expect the failure
    described above, and decide whether the script needs signing.
14. **A server with no WebView2 runtime.** Expect: the silent install
    finishes without waiting on Microsoft's bootstrapper.
15. **A port other than 3001, and a server bound to one address.**
16. **What counts as someone working.** Inside the window, with a version
    staged: (a) sign in, open a new invoice and type in it now and then
    for an hour without saving; (b) leave an employee signed in to the
    portal, clicking now and then; (c) open a customer pay page and reload
    it now and then. Expect in each case: nothing installed while it goes
    on, and an install 15 to 20 minutes after it stops. Then leave a
    signed-in page open and untouched: it installs.
17. **A busy night and a restart.** Keep the server busy through the
    window, restart it before the window ends. Expect `busy_night` in
    `update-state.json` before the restart and `busy_nights` one higher
    the next morning.
18. **The Settings page during the download.** On a slow line, open
    Settings as an administrator while the installer downloads and while
    the backups run. Expect the page at once, each time.
19. **A release candidate's installer.** Publish a test list whose stable
    entry points at a file in another release's folder (an `-rc` one).
    Expect: refused before anything is downloaded, a failed night, the
    sentence in the Audit Log.
20. **The record in use.** Hold `update-state.json` open in another
    program (no sharing) across a tick. Expect: that tick skipped, the
    file untouched, nothing set aside, and the next tick as usual.

### Windows desktop

21. **Installed for one person, at close.** Expect: no window, the app
    gone, the new version at the next open with its notice, a
    `-before-update` copy of every company file in the backups folder.
22. **At the next start.** Stage, then end the app from Task Manager so
    the close is missed. Expect: at the next open it installs and the app
    opens by itself on the new version, not elevated.
23. **Installed for everyone.** Expect the question, then Windows' prompt.
    Answer No to the question: asked again the next day, not at every
    close. Cancel Windows' prompt: the version is marked failed and a
    notice says so (decide whether that is the wanted outcome).
24. **Open the app again while the installer runs.**
25. **Two windows.** Open the app, then a second copy with `--data-dir`
    on another folder, with a version staged. Close one: expect nothing
    installed and `automatic update at close: another-copy` in that
    copy's `launcher.log`. Close the other: it installs. Then the same
    with the first copy ended from Task Manager (its lock must be gone
    with it). On the Mac too.
26. **An encrypted company file**, and one with the app ended mid-write.
27. **The installer's taskkill step** against the launcher that started it.
28. **A release taken back.** Stage a version, then publish a list that
    names the running version (or a later one). Expect: with the app open
    at its next four-hourly check the staged installer is removed; with
    the app closed for more than a day, the next start asks the list and
    removes it without installing. Then the same with the network
    unplugged: nothing is installed, the window opens after a wait of a
    few seconds at most, nothing is marked failed.

### Mac

29. **At close.** Expect the disk image open in the Finder and the
    message. Drag it over; at the next open the staged image is gone and
    the Audit Log has the line.
30. **Not dragging it over.** Expect it offered once a day, no failure,
    and one `-before-update` copy of each company file from the first
    day only.
31. **A swapped image** in `~/Library/Application Support/SlowBooksPro/updates`.
32. **Quit with Cmd-Q and from the Dock**, to see that the launcher's
    close step runs for each way of quitting.

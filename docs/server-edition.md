# SlowBooks Pro Server Edition — setup guide

One download, two products: the same signed Windows build that runs as a
single-user desktop app can serve your whole office. Run it as a server and
the deployment *is* Server Edition — no separate license, no separate
download, free either way.

## What you get

- One Windows PC hosts the books; everyone else uses a **browser** —
  nothing to install on the other computers.
- **Users and roles**: administrator (everything), bookkeeper (daily books,
  no administrator functions), accountant (reads everything but payroll, HR
  and the employee records, posts journal entries, voids its own, attaches
  support to them and uses Reclassify Transactions — an outside accountant's
  sign-in, see [working-with-your-accountant.md](working-with-your-accountant.md)),
  read-only (reports and lookups). **HR and payroll are administrator
  functions** — pay runs, pay stubs, W-2/941 forms, direct-deposit accounts,
  portal links, benefits, garnishments, onboarding paperwork and employee
  records are refused to the other three roles, reads included. The
  employee list stays visible to bookkeeper and read-only sign-ins as a
  directory (names, activity, work state) with pay, tax elections and
  addresses blanked; an accountant's sign-in sees no employee records at
  all. Time entries and time off remain daily books. Job labor follows the
  same rule: time posts to a job at the employee's rate, so the other three
  roles read a job cost line that names an employee with its hours and
  amount but without the rate and without who it is, read the same line in
  a job's transactions, the cost detail, the journal, search and the audit
  log as "Labor: 8.00 cost hrs", and read a field ticket's labor at its bill
  rate, without the cost rate. On the Time Off page they read a bank's hours
  and not its dollar value, and Revalue is an administrator's. A paycheck
  brought in by the QuickBooks Desktop ledger import follows the same rule
  (#1934): the other three roles read the entry and its amounts with
  "Paycheck" where the employee's name and the memos are, in the journal
  entries exported as an IIF file too, and Find does not list it for a
  search by the name. A change
  order made from a field ticket prices labor at its cost: its unit cost
  is the employee's cost rate for every role that opens it. **An
  estimate's cost
  side is the contractor's own** (#824): a read-only or accountant sign-in
  reads estimates without each line's unit cost and markup, the packages'
  cost, the cost of work, the budget cost and the estimate's cost, profit
  and margin; a bookkeeper reads them.
- **A bookkeeper who runs payroll** (#2010): an administrator can tick
  **Can run payroll** on a Bookkeeper's sign-in, so running payroll no longer
  means being made an administrator. See
  [Can run payroll on a Bookkeeper's sign-in](#can-run-payroll-on-a-bookkeepers-sign-in).
- Every change in the audit log says **who** made it.
- The company stays **one file** — backup is copy, undo is restore.

## Quick trial (no install)

On the machine that will host, close the SlowBooks Pro window first (the
window and the server cannot share port 3001), then from a PowerShell in
the folder the installer put the app in:

```powershell
cd "C:\Program Files\SlowBooks Pro 2026"
.\SlowBooksPro.exe --serve-lan
```

A popup shows the connect URLs (also written to `connect-urls.txt` in the
data folder, `%LOCALAPPDATA%\SlowBooksPro\data`). Allow the Windows Firewall
prompt. From any other computer on the network, browse to
`http://<host-name>:3001`. It serves your own desktop books, as the signed-in
Windows user, and keeps serving after the popup and the PowerShell window are
closed: to stop it, end **SlowBooksPro.exe** in Task Manager, or sign out of
Windows. (Opening the SlowBooks Pro window while it serves is refused with
"already running".)

## Permanent install (starts with Windows, no login needed)

This needs SlowBooks installed **for all users** (the installer's first
page, **Install for all users**, or `/ALLUSERS`), in Program Files: the
startup task runs as SYSTEM and is an administrator's. A copy installed for
one user sits in that user's own folder, which that user can write to, and
a program there must never be run as SYSTEM. There are two ways to do it,
and they do the same thing.

### From the app: Serve this office from this computer

Open the company in the desktop app on the PC that will host, signed in as
an administrator, and go to **Settings → Users and security → Serve the
office → Serve this office from this computer**. The dialog says what will
happen; press **Serve this office**, and say yes when Windows asks for
permission. Nobody opens PowerShell.

SlowBooks Pro runs the install script below itself, with no window, and
waits for it. When it is done the dialog shows **the address to give the
office** (this PC's name and its network address, on port 3001) and one
button, **Open SlowBooks Pro in my browser**: the desktop window closes and
this PC uses the served copy at `http://localhost:3001` from then on, with
the same usernames and passwords. Your own copies of the books stay where
they were, in `%LOCALAPPDATA%\SlowBooksPro`, and are no longer the ones in
use.

What it checks before Windows is asked for anything, and says in a sentence
when it stops:

- SlowBooks Pro is the installed copy, **for all users**, under Program
  Files. A copy installed for you only is told how to change that:
  uninstall it in Windows' Settings (the books stay where they are), then
  run the installer and choose **Install for all users**. The installer
  keeps an existing copy the way it was installed, so running it over a
  copy installed for one user does not change it. A portable copy is
  refused.
- The person asking is an **administrator signed in to SlowBooks Pro**, at
  the desktop app's own window. No API token can ask, so no AI assistant
  can, and neither can a browser, a Docker install or a PC that already
  serves.
- Your **Windows account is an administrator** of this PC when there are
  books to bring along. (With a standard account Windows would ask for
  another account's password, and the script would look for the books in
  that account's folder and find none.) With **no books here**, a standard
  account may ask: Windows wants an administrator's name and password, and
  the served copy starts with no company, whatever books that
  administrator keeps in their own Windows account.
- No company here is encrypted under a **recovery key**: a server cannot
  open such a file. Turn encryption off first, serve, and turn it on again
  on the server ([company-file-encryption.md](company-file-encryption.md)).

What Windows is asked to run is fixed: Windows PowerShell from the system
folder, the script from this install's own folder, and switches of the
app's own (`-FromApp`; `-KeepProcessId` with the window's process
number, so the window stays open to say how it ended; and
`-NoDesktopBooks` when the window that asks has no company, so that none
is brought along). Nothing typed, stored or sent to the app is part of
it; the port is 3001.

If Windows is not given permission, nothing is changed and the company is
still open. If the script stops at a step, the dialog says which, the
company that was open has been closed (open it again from the company
list), and what the script wrote is in
`C:\ProgramData\SlowBooksPro\serveredition-install.log`, which an
administrator can read. If the set-up could not start at all, the dialog
says so and names no log, because there is none: a policy on the computer
(a Group Policy that stops PowerShell scripts, for example) may be the
reason, and whoever looks after the computer can say.

**A computer whose policy is AllSigned.** The scripts are signed, but
under that policy Windows PowerShell runs a signed script only when its
publisher is among the computer's Trusted Publishers, and otherwise asks
the person at the keyboard. SlowBooks Pro does not put its publisher
there, and the set-up runs with nobody to ask, so on such a computer it
says it could not start and changes nothing. Whoever looks after the
computer either adds the publisher's certificate to Trusted Publishers,
or runs the script by hand from an elevated PowerShell (below), where
Windows asks once. The trust is for the certificate a version was signed
with, so Windows may ask again after an update.

**If the server does not answer within a minute** of being set up (another
program holds port 3001, say), the set-up takes its startup task and its
firewall rule away again before it says so: nothing is left that would
start serving later. What it copied to `C:\ProgramData\SlowBooksPro` stays
there, and `data\launcher.log` in it has the reason. A startup task that
was on the computer before the set-up ran is left as it was, and the
dialog says that instead.

The audit log has a line for the request
(`office_serving`, SERVE), written before the books are copied, so the
served copy carries it.

**When this PC had served before** and `C:\ProgramData\SlowBooksPro\data`
still holds books, those are the books served again, as the script has
always done, and the dialog says so: the companies open on the desktop were
not copied over them.

**Once a PC serves**, the desktop shortcut opens a page that says so, with
the address, **Open SlowBooks Pro in my browser** and **Stop serving the
office**, in place of the company list (whose copies are no longer the ones
in use).

**When the served books do not answer**, for example in the first minute
after the PC restarts, the desktop shortcut opens a page that says this
computer serves the office's books and they are not answering yet, with
**Try again**. It never opens your own copies by itself. The same page has
**Open the copies on this computer as they were on** the day serving
started, for when you mean to: those are not the office's books, and
nothing entered in them reaches the office. If serving was stopped by hand
with the uninstall script, and not with **Stop serving the office** in the
app, this page keeps showing; that button is the way to the company list.

**Stop serving the office** is the undo: on the PC that serves, open
SlowBooks Pro from the Start menu and choose it. Windows asks for
permission once and the uninstall script below runs. Other computers can no
longer connect and nothing starts with Windows; the books stay in
`C:\ProgramData\SlowBooksPro\data`, and nothing is deleted. The desktop
app then opens your own copies again, which are as they were on the day
serving started: to carry on at this PC alone with the office's books, make
a backup of each company in the served copy first (Settings → Backups) and
open it from the desktop app's first screen (**Open a backup…**). In the
served copy, Settings → Users and security → Serve the office has **Stop
serving the office…** too: it writes the audit line (`office_serving`,
STOP) and lists these steps, because stopping is finished where Windows can
ask an administrator.

### By hand: the script

From an **elevated** PowerShell (right-click → Run as Administrator):

```powershell
cd "C:\Program Files\SlowBooks Pro 2026"
powershell -ExecutionPolicy Bypass -File _internal\scripts\windows\serveredition-install.ps1
```

The script:

- stops any server that is running;
- sets the data home to `C:\ProgramData\SlowBooksPro` (machine-wide, not one
  user's profile): the books go in `C:\ProgramData\SlowBooksPro\data`
  (`companies\`, `companies.json`, `backups\`, `launcher.log`) and the file
  with the encryption and session keys is `C:\ProgramData\SlowBooksPro\.env`.
  **Keep that `.env` with your backups**: without it a restored company
  cannot decrypt its payroll bank numbers or stored credentials;
- copies your desktop books the first time, if the server has none yet:
  the company files, manifest, backups, `.env` and, when there is one, the
  firm profile (`firm.json` and the firm's log) from
  `%LOCALAPPDATA%\SlowBooksPro`, so the firm's people sign in to the served
  copy with the usernames and passwords they have. Your desktop copies are
  left untouched.
  (An install made with a version before 2.31.3 kept the books one folder
  up and the keys at `C:\ProgramData\.env`; the script moves them into
  place once, and says so);
- restricts the data home to SYSTEM and Administrators. Windows lets every
  local account read what is created under `C:\ProgramData` by default,
  which here would be every company file and the keys (the grant goes on
  the folder and the files under it are reset to inherit it, so books that
  were already there stay readable to the server);
- opens TCP 3001 in Windows Firewall on **private and domain** networks
  only, so a laptop host on a network Windows calls Public does not serve the
  sign-in screen to it. When the host's own network is marked Public, the
  script says so at the end and prints the `Set-NetConnectionProfile` line
  that marks it Private;
- registers the startup task **SlowBooksProServer**, which runs the server
  as SYSTEM before anyone logs in, with no time limit, on battery as well as
  mains, and restarted if it dies;
- starts the server and prints your team's connect URLs.

A wrong location stops with a "SlowBooksPro.exe not found" message before
anything is changed. Options: `-Port 3010` serves another port, `-DataDir`
puts the data home elsewhere, `-ExePath` names the exe when the script is not
run from the install folder.

**If this is a new company, set the administrator password at once**: open
`http://localhost:3001` on the host as soon as the script finishes. Until it
is set, the first browser to reach the server could set it.

**Using the host itself:** open `http://localhost:3001` in a browser. The
desktop shortcut refuses while the server runs ("already running"), which is
right: the server has the books.

Undo it any time:

```powershell
powershell -ExecutionPolicy Bypass -File _internal\scripts\windows\serveredition-uninstall.ps1
```

Your books and keys survive uninstall — the script never deletes data.

### macOS and Linux

There is no script to run and nothing to serve from the Mac or Linux
desktop app, which is for one person at one computer. An office on those
systems is served by the Docker install
([INSTALL.md](../INSTALL.md), Option 1; a cloud host:
[cloud-hosting.md](cloud-hosting.md)): one computer runs it and everyone,
that computer included, opens SlowBooks Pro in a browser. Users, roles and
the rest of this guide apply as written. Settings → Users and security →
Serve the office says the same there.

## Updating, stopping and starting

**Updating.** Run the new installer on the host. It stops the server to
replace the program files and, when it finds the SlowBooksProServer task,
starts it again at the end instead of offering to open the desktop window
(2.31.3; an older installer left the server stopped until the next reboot,
and the window it opened then held port 3001). Running the install script
again does the same and re-registers the task against the installed exe.

**Updating by itself, overnight.** An administrator of any company the
server serves can turn on **Update this server overnight** under Settings →
Users and security → Updates. It is off unless turned on, and it is one
setting for the whole server; the change is written to every company's
Audit Log. With it on:

- The server takes stable releases and their patches only, never a release
  candidate, and waits 3 days from when it first saw a version.
- In the 4 hours after the hour you choose (2 AM by the server's clock
  unless you change it), it downloads the installer and checks it the way
  **Update now** does, then waits until no request is in flight and nobody
  signed in has done anything for 15 minutes. Typing in a form counts, and
  so does someone in the employee portal or on a customer pay page; the
  server's own background work (the day's memorized transactions, say) is
  waited for too. If the server is never quiet in those hours, it tries
  the next night.
- It makes a backup of every company (kept, marked `before-update`), copies
  the program folder, and hands over to a one-time Windows task that checks
  the installer once more, installs it, and waits for the server to answer
  on the new version. The server is away for a few minutes.
- If the new version does not start and no company file was brought up to
  it, the old program folder is put back and the server runs the old
  version. If a company file was already brought up to the new version, the
  new version is left in place, because the old one could not open that
  file; the result says so and the server needs attention at the computer.
- The result is written to `C:\ProgramData\SlowBooksPro\update-state.json`
  and to each company's Audit Log, and the next administrator to sign in
  sees it. A version whose install failed is not tried again by itself. A
  download that fails is tried on 3 nights, then an administrator is told.

It is offered only when SlowBooks Pro is installed for all users, the
server was started by its `SlowBooksProServer` task, and
`C:\ProgramData\SlowBooksPro` can be written to by SYSTEM and Administrators
only; otherwise Settings says "Not available here" and why. Run
`serveredition-install.ps1` again after updating to this version if it says
the folder is open to others: the script now makes Administrators the
folder's owner. Its working files are in
`C:\ProgramData\SlowBooksPro\updates` (`apply.log` and `install.log` say what
the last update did). How it works, and what it defends against:
[design/automatic-updates.md](design/automatic-updates.md).

**A company file from before 2.29.0.** From 2.32.0 on, the server
upgrades a company file only from 2.29.0 or later. A file nobody has opened
since an earlier release is not served, and is left as it is; the console
and the company picker say: "This company file is from before SlowBooks Pro
2.29.0. Open it once with 2.31.14, then upgrade:
https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/tag/v2.31.14".
Run the 2.31.14 installer, open the file once, then run the current
installer again. The install guide has the steps:
[Upgrading a company file from before 2.29.0](../INSTALL.md#upgrading-a-company-file-from-before-2290).

**Stopping and starting**, from an elevated prompt:

```powershell
schtasks /End /TN SlowBooksProServer
schtasks /Run /TN SlowBooksProServer
```

A setting for the server (`COMPANY_FILE_ENCRYPTION_SECRET`,
`SLOWBOOKS_DB_POOL_SIZE`) goes in `C:\ProgramData\SlowBooksPro\.env`,
then stop and start the task; a per-user environment variable never reaches
the SYSTEM task.

**The server switch.** The server's `.env` carries
`SLOWBOOKS_SERVER_EDITION=1` and `APP_DEBUG=false`, written by the server
each time it starts (2.32.0). The switch lets the server start on plain
HTTP, which the office network needs, and nothing else: debug stays off,
and the checks on the encryption keys still run. Leave both lines as they
are.

**Upgrading a server set up before 2.32.0.** Its `.env` has `APP_DEBUG=true`
instead, which was how the server got past the HTTPS check: it also turned
off every other start-up check. Nothing needs doing: the first start after
the update rewrites the line to `APP_DEBUG=false` and adds
`SLOWBOOKS_SERVER_EDITION=1`. A server run some other way (from source, or
with its own `.env`) that still has `APP_DEBUG=true` keeps starting, but use
`SLOWBOOKS_SERVER_EDITION=1` instead and take `APP_DEBUG=true` out.

## Adding your team

On a multi-user install the sign-in screen lists the usernames, so a person
picks their name and types only their own password — the way desktop
bookkeeping software has always worked. Names only, never roles, and only
before sign-in. Anyone who can reach the port can read that list, which is
one more reason Server Edition is for trusted networks.

1. Sign in as the administrator → **Settings → Users and security → Users**.
2. Add each person with a username, password, and role. The sidebar reads
   **Server Edition** whenever the host serves the network (`--serve-lan`);
   the moment a second user exists, the sign-in screen also lists the
   usernames.
3. Roles are enforced server-side: a read-only user physically cannot
   post an entry; an accountant posts journal entries, voids their own,
   attaches support to them and reclassifies, and nothing else; a
   bookkeeper cannot touch Settings, Users, backups, or migrations, and
   cannot connect, remap or disconnect a bank feed (those store a
   credential and wire the books, so they are the administrator's) — but a
   bookkeeper does run the day-to-day syncs on a feed the administrator has
   connected. The last active administrator can never be locked out — the
   app refuses to demote or deactivate them.
4. **Invite your accountant** (Settings → Users and security → Users) makes a sign-in with a
   one-time password and shows what to send, once: the address, the username
   and the password, each with a Copy button of its own. They choose their own
   password at the first sign-in and nothing else opens until they do. Give
   the sign-in an end date if the engagement has one: past that day the
   sign-in is refused with the date, and you can extend it from the Users
   list, which also shows each person's last sign-in. An administrator's
   password reset works the same way: the new password is for one use.

### Roles at a glance

| | Administrator | Bookkeeper | Bookkeeper with **Can run payroll** | Accountant | Read-only |
|---|---|---|---|---|---|
| Daily books (invoices, bills, payments, banking, jobs) | reads and writes | reads and writes | reads and writes | reads | reads |
| Journal entries, Reclassify Transactions | yes | yes | yes | posts, voids its own | no |
| Pay runs, pay stubs, payroll tax forms, benefits, garnishments, union payroll | yes | no | yes | no | no |
| Employee records | everything | a directory, pay blanked | the record and its pay; adds and edits | none | a directory, pay blanked |
| The direct deposit file for a pay run; weekly timesheet review and the hours report | yes | no | yes | no | no |
| An employee's bank accounts, documents, E-Verify, portal sign-in, full Social Security number; onboarding | yes | no | no | no | no |
| Pay in job costing, field tickets, time off and the ledger's labor lines | shown | hidden | shown | hidden | hidden |
| Audit log | all of it | without the payroll and HR tables | without the payroll and HR tables | without the payroll and HR tables | no |
| Users, API tokens, settings, backups, companies, bank connections, Migrate Data | yes | no | no | no | no |

The full list, operation by operation, is kept in the source as
`tests/role_route_matrix.txt` and checked against the running rules by the
test suite.

### Can run payroll on a Bookkeeper's sign-in

Payroll and HR are an administrator's. A bookkeeper who runs payroll used to
need the Administrator role, which also hands over users, settings and
backups. Since #2010 an administrator can tick **Can run payroll** beside a
Bookkeeper under **Settings → Users and security → Users** instead. It is the
same permission an API token has had since #755. It reaches the same things,
and two more that a person running payroll does at the screen:

- Payroll & HR opens: pay runs, pay stubs, the payroll tax forms and their
  history, benefits, deductions and garnishments, earnings types, local tax
  and union payroll; employees listed and read with their pay, added and
  edited, and their year-to-date pay and opening balance.
- Pay is shown wherever the books show it: the rate and the name on job
  labor, a field ticket's cost side, a time-off bank's dollars, the ledger's
  labor lines, and those lines in the audit log.
- For the person, not for a token: the **Direct deposit file** button on a
  processed pay run, which makes the file for the bank from the originating
  account saved in Settings (each download is in the audit log), and the
  employees' weekly timesheets on Time Entries, with their review and the
  hours report.
- It does **not** open what stays with an administrator: an employee's bank
  accounts, documents, E-Verify and portal sign-in, entering, clearing,
  showing or printing a full Social Security number, a direct deposit file
  made for an originating account other than the saved one, onboarding,
  deleting an employee's opening balance, and the payroll and HR tables' own
  rows in the audit log. Nor anything else that is an
  administrator's: users, tokens, settings, backups, companies, Migrate Data.
  A Bookkeeper who runs payroll enters a new hire's last four digits; an
  administrator adds the full number and the bank account.

The box is off for every sign-in that exists when you update. It is offered
for the Bookkeeper role only: an Administrator already runs payroll, and an
Accountant's or a Read-only sign-in cannot be given it. Changing the person's
role clears it, and it does not come back if the role is changed back.
Ticking or clearing it takes effect on the person's next request, with no one
signing in again; their menu shows or drops the pages the next time the app is
opened or reloaded. Only an administrator sets it, never on their own sign-in,
and never an API token or the AI assistant. Each change is in the audit log
(table `users`, field `allow_payroll`) with who made it.

### A role this version does not know

Roles are checked when a user or an API token is saved, so a sign-in can only
carry some other role if the company file was edited by hand, or was last
used by a newer version that has a role this one has not heard of. Such a
sign-in is not treated as any role (#1935). The person can sign in, and sees
one sentence, that the sign-in has a role this version of SlowBooks Pro does
not know, that nothing opens for it and that an administrator can set its
role, with **Sign out**. Every other request is refused with the same
sentence. An API token with such a role is refused the same way,
whatever permissions it carries; revoke it and make a new one. To fix a
sign-in, an administrator picks one of the four roles for it under Settings →
Users and security → Users, or the newer version is installed.

## API tokens (programs, not people)

A program (an AI agent, the receipt service, an import tool, a script) signs
in with an API token instead of a password. An administrator makes one under
**Settings → Users and security → API Tokens**: a label, a role and, if the program needs it,
**Can make backups**, **Can read tax forms**, **Can run payroll** or **Can import**.
**Hide donor identity** takes away instead of adding (its own section is below).
**Limit to** holds the token to one API pack instead (below). The secret (`sbp_…`) is shown once and kept only as a
SHA-256 hash, with its first ten characters as a hint in the list. The
program sends it on every request as `Authorization: Bearer sbp_…`; no
session cookie and no CSRF token are involved. Every change it makes is in
the audit log as `token:<label>`.

Every JSON answer is UTF-8 and says so (`Content-Type: application/json;
charset=utf-8`), so a client that would otherwise guess the encoding, such
as Windows PowerShell 5.1's `Invoke-RestMethod`, reads a dash or an accented
name as stored. CSV downloads are UTF-8 with a byte-order mark.

**An AI agent** (Claude Desktop, Claude Code or any other program that speaks
the Model Context Protocol) works the books through **SlowBooks Switchboard**,
a separate, free program, `sbplive`, run on the agent's computer
([download](https://github.com/VonHoltenCodes/SlowBooks-Switchboard/releases), [the guide](https://github.com/VonHoltenCodes/SlowBooks-Switchboard/blob/main/docs/GUIDE.md)). A **bookkeeper token** is what
`sbplive setup` asks for (read-only for an agent that only reports); give
setup this server's address, `https://` from the internet, or a plain
`http://` address on the office network only. Switchboard does only what the
token's role allows and sends nothing anywhere but this server; for Claude on
the web, `sbplive serve-http` is a self-hosted door behind your own
Cloudflare Tunnel ([the self-hosted door](https://github.com/VonHoltenCodes/SlowBooks-Switchboard/blob/main/docs/REMOTE.md)), and nothing is reachable
from outside unless you set it up. Settings → Connections → AI assistants
has the same links.

**Connect to AI assistant** (v2.32.0, #1087) does it with no second program:
an administrator presses **Connect to AI assistant** under Settings →
Connections → AI assistants, and this server links itself to the SlowBooks relay at
`https://relay.sbplive.com`, makes a bookkeeper API token labelled
`AI assistant (relay)` and holds the connection open itself. It dials out; no
port is opened, and there is no account, email or password: linking keeps a
random credential, with the token, in one file in the data folder readable
by the server's user only. The panel shows the address to add as a
connector in Claude, Grok or Muse, `https://relay.sbplive.com/mcp`, and a
one-time sign-in code (ten minutes, once) to type on the relay's sign-in
page. Disconnect closes the connection, unlinks and revokes every company's token. A
non-administrator sees the state and nothing to press; no API token can
reach it. It is made in one company; an administrator of each other
company adds it there, with the **Add** button in that company's panel
("Add Smith Plumbing to the AI connection"), and the assistant names which company's books it works in on
every call. Showing a sign-in code, adding a company and Disconnect belong
only to someone who is an administrator of every company on the connection:
on a server that means signing in with the same username and password as an
administrator of each of them (the company switch's own check; a sign-in
code is offered only while every one of them can answer now; Disconnect
skips a company that cannot be opened now only for the person who added it;
for a connection made in beta.1, the person who made its token). A
connection reaches up to 200 companies.
A client
company's administrator who is not one sees only that company, can take it
off the connection, and never learns the other companies' names or how many
there are. A company's access ends at once when the administrator who added
it is deactivated or demoted there, or that person's sign-in reaches its end
date; it is added again with **Add** in its own
panel, by someone who is an administrator of it and of every other company on
the connection. A token you make whose name starts with "AI assistant"
(SlowBooks Switchboard's, for example) is held to the same rule. The
connection's own tokens work only for the connection itself, inside
SlowBooks Pro on this server: any other program that sends one is refused,
from another computer or from this one, so a copy of the connection file is
no use, and neither is a tunnel or a port forward into this server (one that
reaches the app as `localhost`). When a company turns its token away, the server
deletes that token's secret from the connection file at once (a moment later
when another change to the connection is under way). A token reads
only its own company from the company list and from the sign-in status. The
sign-in screen itself (no token) still lists every company the server serves
and their usernames, for the people choosing one: that is why the server
belongs on a trusted network. The connection stays up while any
company on it is served; a company that is not served now is said so on the
panel, and the assistant is told so without anything being sent. On
PostgreSQL the server serves one company, so the connection reaches only
that one.
The relay is free and comes with no guarantee: it may be slow, change, or
stop, and it may not stay free without donations. A relay that cannot be
reached never holds the server's start or a request to the books; the
panel says so and the server keeps trying.

What a token can do:

- Whatever its role allows: **bookkeeper** (daily books), **accountant**
  (reads everything but payroll, HR and employee records; posts journal
  entries) or **read-only** (reports and lookups), exactly as for a person
  with that role. HR and payroll stay closed to all three unless the token
  is let read the tax forms or run payroll (below). An accountant or read-only token reads an
  estimate (`GET /api/estimates`, `GET /api/estimates/<id>`) without its cost
  side: the fields `unit_cost`, `markup_pct`, `cost` (under
  `totals.by_package`), `markup_base`, `budget_cost`, `cost_total`, `profit`
  and `margin_pct` are left out of the answer; every other field is there.
  A bookkeeper token gets them (#824).
- With **Can make backups** ticked: make a backup (`POST /api/backups`), list
  this company's backups (`GET /api/backups`) and download one
  (`GET /api/backups/download/<file>`), on top of its role. A backup is the
  whole company (every record, the sign-ins' password hashes, payroll and HR),
  so tick it only for a program you would hand the company file to. Only an
  administrator can tick or clear it, and the token list shows which tokens
  have it.
- With **Can read tax forms** ticked, on a token of any role (#1755): read
  `/api/tax-forms` (the 941, 940, W-2 and W-3, state unemployment, tax liability,
  1099-NEC and 1096 figures, their PDFs, and the W-2 box 12 amounts entered
  by hand, #1924) and the local tax report with its
  CSV (`GET /api/payroll/local-tax/report`, `/report/csv`), and nothing else:
  not pay runs, pay stubs, employee records, Form history or the rest of local
  tax, and never a write. It is for a program that fills in tax forms. A W-2
  shows an employee's name, address, pay for the year and the last four of the
  Social Security number, and a 1099 shows a vendor's address and tax ID, so
  tick it only for a program you would hand those to. A full Social Security
  number is refused to every token.
- With **Can run payroll** ticked, on a bookkeeper token only (#755): every
  method on pay runs, tax forms and their audit history, benefits and
  deductions; employees listed and read with their pay fields, added and
  edited, and their year-to-date pay and opening balance. Never a `DELETE`
  under `/api/employees`, and never the self-service portal login or access,
  direct-deposit bank accounts, the NACHA direct-deposit file (it carries
  every employee's full routing and account number), I-9 and other documents,
  E-Verify or onboarding (a new hire's onboarding checklist is still created,
  as for any new employee, but the token can't read it): those are credentials
  and identity papers, and stay with a signed-in administrator. An employee's
  opening year-to-date figures can be set and replaced (they are what the
  first pay run counts from), just not deleted. Tax forms include the vendor
  1099s and the 1096. Running payroll includes its own deletes: a draft pay
  run discarded, a benefit enrollment or a garnishment removed. Pay stubs and
  W-2s carry pay and the last four of each Social Security number, so tick it
  only for a program you would hand payroll to.
- With **Can import** ticked, on a bookkeeper token only (#755): the migration
  imports (`/api/migration`: sources, dry run, import). A QuickBooks Online
  export's Employee Contact List comes in only when the token may also run
  payroll; otherwise the dry run and the import both leave it out and say so,
  and `include_employees: true` is refused (403). The same goes for the people
  a QuickBooks Desktop time report would add to the Employees list
  (`/api/csv/import/qb-report`, `add_employees`): without the payroll
  permission their entries are left out and named.
- With a pack chosen in **Limit to** (#1792): the operations of that API pack
  and nothing else, even where the role would allow more. The packs are **Tax
  preparation**, **Read-only tax preparation** (the same reads, and nothing
  posted), **Payroll servicer**, **Receipt capture**, **Job cost reporting**,
  **Certified payroll filing**, **Estimating hand-off**, **Progress billing
  and change orders**, **Field time**, **Subcontractor compliance** and **Route sales** ([API packs](api-packs.md) lists each one's operations). The token's role and permissions are the pack's
  own, and the pack can't be changed after the token is made. A call outside
  the pack is answered 403 with the pack's name.

What a token cannot do, whatever its role or permission:

- Be an administrator. A new token is bookkeeper, accountant or read-only;
  settings, users, tokens and companies stay with a signed-in administrator,
  and payroll, HR and the migration imports do too unless a bookkeeper token
  is let run them.
- Restore a backup. Restoring replaces the whole company, so it is done by an
  administrator signed in to SlowBooks Pro (Settings → Backups → Backup / Restore, or
  `POST /api/backups/restore` from that session). A tool that resets the books
  between runs takes its backups with a token and leaves the restore to a
  person.
- Manage users or tokens, its own included.
- Come back after it is revoked. **Revoke** is final: the token answers
  `401` with "The API token "<label>" was revoked. Ask an administrator for a
  new one under Settings, API Tokens.", and it cannot be switched back on.
  Make a new token for a program that still needs one. A secret that matches
  no token is answered "Not authenticated", with nothing more.

An administrator token made before 2.29.0 is refused on every request with a
sentence that says to revoke it and make a bookkeeper, accountant or
read-only token for the program; Settings, API Tokens flags it in the list
until it is revoked. No new administrator token can be made.

### Hide donor identity

A church or charity may want a program, or a trustee or auditor, to work the
books without learning who gave (#1969). Tick **Hide donor identity** on an
API token of any role, or on a user whose role is **Read-only** (Settings →
Users and security). It is off unless an administrator ticks it, and it
covers every customer in the file, whatever the company type calls them.

With it ticked, amounts, funds, accounts, dates and document numbers stay as
they are, so posting, reconciling and reporting work as before, and:

- **Refused** (`403`, one sentence): donor and customer records and their
  contacts (`/api/customers`, every method); past donors and mailing labels;
  giving statements and acknowledgment letters (`/api/donors`); contributions
  by donor (`/api/reports/income-by-customer`), a customer's statement and the
  pledges report; statement and reminder lists, the email log and resale
  permits; attachments and scanned receipts (a file's name and contents can
  be anything); the audit log and a record's Activity (they hold the before
  and after values of donor records); bank rules; the customer list exports
  (`/api/csv/export/customers`, `/api/iif/export/customers`, `/api/iif/export/all`),
  imports, backups, the accountant's copy and package; an invoice's payment
  link and Stripe invoice; sending an invoice, an estimate, a purchase order
  or the statement batch by email (the document that would go out is the
  numbered one); the built-in AI questions.
- **Numbered**: everywhere else a donor would be named, the answer says
  `Donor` and the donor's number, as in `Donor 1042`. The number is the
  customer's id: it never changes, and it is the `customer_id` a program
  sends to record a gift. This holds in the general ledger, the journal,
  registers, deposits, invoices, sales receipts and payments, report
  drill-downs, fund transactions, reconciliation and Find, in JSON, CSV,
  print pages and PDFs. It covers the text the ledger saved when an entry was
  made ("Payment from ..."), including a name the donor had before a rename.
  A donor's email, phone and street address are numbered the same way, and
  the address fields on an invoice are blank. A fund's **Donor / grantor**
  box reads `Donor (name hidden)`.
- **Searches**: a search whose text could match a donor's name, or part of
  one, finds nothing. A search by a document number, an amount or a memo word
  works as before. A list cannot be put in order by name.
- **Files**: a file that is not text, a print page or a PDF made by SlowBooks
  Pro is refused, because it cannot be read for names.
- **Backups**: a token cannot have both **Hide donor identity** and **Can
  make backups**; saving one with both is refused. A backup is the whole
  company file.

The limits, plainly:

- A name someone typed into a memo, a description or a job's name is hidden
  only where it is written as the donor's record has it (or had it). A
  nickname, a misspelling or "the Smith family" cannot be recognized.
- A line imported from the bank says what the bank wrote. It is numbered
  where it holds the donor's name as the books have it, and not otherwise.
- Because searches that touch a name find nothing, a short word that happens
  to be inside some donor's name ("art" in "Martin") finds nothing either.
- A word in the books that is also a donor's whole name is numbered wherever
  it stands.
- A list the app keeps in name order stays in that order.
- A one-letter name is numbered in its own fields, not inside other text.

The AI assistant connection uses API tokens, so the box on its token (in the
token list) applies to it like any other.

## Email through Google or Microsoft

Email sign-in with Google or Microsoft works the same on Server Edition as on
the desktop: the wizard runs in any browser that reaches the server, because
nothing has to listen on the server — Google's sign-in has you copy the
address of a page that cannot be reached and paste it, and Microsoft's shows a
code to enter at microsoft.com/devicelogin. Each company on the server has its
own sign-in. The weekly refresh only touches companies already open; it never
opens or unlocks a company file, and SLOWBOOKS_EMAIL_KEEPALIVE=0 turns it off.
See [Sign in with Google](setup-email-google.md) and
[Sign in with Microsoft](setup-email-microsoft.md).

## Backups

**Settings → Backups → Backup / Restore → Create Backup** writes the open company's
file to `C:\ProgramData\SlowBooksPro\data\backups` (or `%LOCALAPPDATA%\SlowBooksPro\data\backups`
for the quick trial); Download saves a copy where you choose. A program with
a **Can make backups** token takes them over the API. Backups are made on
demand, and, when an administrator turns it on, once each time the server
stops, for every company it opened: **Automatic backup when the company
closes**, which keeps the last 5 (or 1 to 30) and never removes one made by
hand ([backups.md](backups.md)). Copy them off the machine together with
`C:\ProgramData\SlowBooksPro\.env`, which holds the keys the restored company
needs, and with the recovery key of any encrypted company.

On an install with a firm profile, a dated copy of it
(`firm-directory-<date>.json`) is put in the same folder whenever a company
backup is made and the profile has changed; see "A firm profile" below.

Put a company back with **Settings → Backups → Backup / Restore → Restore**
rather than by copying a file over it: a restore there signs everyone out of
that company, so people sign in again against the users the backup holds. A
file copied back by hand keeps the sign-ins made before. A backup from
somewhere else (another computer, a download) goes in with **Restore from a
file…** in the same place: an administrator's browser sends the file, up to
1 GB, it is checked and added to the company's list of backups, and the
restore then runs as for any listed backup. Behind a reverse proxy, the
proxy's upload limit has to allow the file too (`client_max_body_size` in
[tls-proxy-setup.md](tls-proxy-setup.md) is 50M). A backup encrypted under
another key is checked when the restore asks for its recovery key.

## Several companies on one server

One host serves every company in its list. A bookkeeper who keeps a small
business's books and a nonprofit's signs in to either from the same address,
and two people can work in two companies at the same time.

- **The sign-in screen asks which company.** It lists the companies by name
  (names only, like the usernames, and only on a Server Edition host), then the
  people in the chosen company.
- **Each company keeps its own people and roles.** A user lives in the company
  file, the way they always have. To give the bookkeeper both companies, add
  them under Settings → Users and security → Users in each one, with whatever role each company
  gives them: administrator in one and bookkeeper in the other is fine.
- **One sign-in, one click to switch.** Signing in also checks the same
  username and password against the other companies. The topbar then offers a
  company switch: each company that sign-in opens is one click away, with that
  company's role. A company where the person has another password, or no
  sign-in at all, is marked "(sign in)" and asks for its own password, with
  the username already chosen. A switch is recorded as a sign-in in that
  company's own log.
- **Everything else stays per company:** the audit log, backups (named for the
  company, and listed only in it), bank feeds, settings and the closing date.
  The company is still one file: backup is copy, undo is restore.
- **A new company** made under Companies → + New Company joins the list at
  once. The administrator who made it opens it (Companies → Open) and sets it
  up. Nobody else on the network can set up a company nobody has set up yet.
- **Start from a template** (#1961). A firm that sets up every client the same
  way keeps one company as its standard and chooses it under **Start from** in
  the + New Company dialog. The new company gets that company's chart of
  accounts (every balance zero), items, classes, payment terms, sales tax
  setup, document choices and templates, and feature switches. **Its
  document wording comes too**: invoice notes and footers, statement and
  giving-statement wording, and email templates. Check that wording for the
  new company, since it was written for another. It gets
  nothing that was entered there, no user, and no password, key or connection
  of any kind; its name is the one you type. **Start from** lists the company
  you are in and every other company where your sign-in (the same username
  and password) is an administrator. A company where you have another
  password, or are not an administrator, is not listed: open it and make the
  new company from there. The new company's audit log says it was started
  from another company and what was copied, without naming that company;
  on an install with a firm profile, the firm's log names both.
  With a company chosen, two check boxes appear, both off until you tick
  them:
  - **Bring its bank rules.** Each rule comes with its patterns, amounts,
    direction, account, class, memo, priority and whether it is active.
    Vendors, customers and jobs are never copied into a new company, so a
    rule comes without them, and without the cost code and cost type that
    go with a job. A rule that would then do nothing (it sets no account,
    no class and no memo) is left out.
  - **Bring its memorized journal entries.** Each arrives paused and set to
    remind, with nothing entered and no job, and its next date moved
    forward so it is not in the past. Nothing is entered until you open
    Memorized transactions in the new company and resume one. Memorized
    bills name a vendor and are left out, and so is a journal entry with a
    line on Accounts Receivable or Accounts Payable. Recurring invoices are
    not copied.

  The message after the company is made says what came and what was left
  out, and the new company's audit log keeps the counts.
- **Many companies from a spreadsheet** (#1961). Companies → **New companies
  from a spreadsheet…** makes a company for each row of a sheet: Company
  Name, Legal Entity, Company Type, First Month of Fiscal Year and Start From
  (the template, or blank for the type's standard starter). Download the
  blank sheet from the page and keep its headings. The page shows every row
  as it understood it, and every problem, before anything is made; after you
  confirm it makes the companies one at a time and ends with a report you can
  save. The same two check boxes as + New Company (bank rules, memorized
  journal entries) are on the page, asked once for the whole run: they apply
  to every row that starts from a company, and each such row's result says
  what came with it. A row that is refused does not stop the others. One
  sheet makes at most 500 companies. The first company of a run can take as
  long as + New Company always has, some seconds to a minute on a modest
  host; the rest are quick. Keep the page open until the report appears. Each new company is then opened and set up by an administrator, as
  any new company is.
- **API tokens** belong to the company they were made in. A token's request
  names that company with an `X-SlowBooks-Company: <file>.db` header; without
  it, the request goes to the company the server was started for. Settings,
  API Tokens says a token works in that company only and, while the server
  lists more than one company, shows the exact header to send for the
  company in use (the desktop app and a one-company server show the
  sentence alone, since they do not honor the header). A token is looked up only in the
  company its request is answered from, so a token sent without the header,
  or with another company's file, is refused with a 401: "Not authenticated.
  An API token works only in the company it was made in, and this server
  keeps more than one company: name the company with the
  X-SlowBooks-Company header, set to its company file as Settings, API
  Tokens shows it. Nothing was done." A mistyped token gets the same answer,
  word for word, so the answer never says whether a token belongs to some
  other company, or which companies there are. A server with one company
  still answers "Not authenticated". A header
  the server cannot honor (given twice, blank, not a company file's name, or
  a company it does not serve now) is refused with "This server does not
  serve that company for this request. Nothing was done.", never answered
  from another company. Every answer to a token names the company it came
  from in an `X-SlowBooks-Company-Served` header, and `GET /api/whoami` says
  which company, role and label a token works under. A token is its own
  principal, not its maker's session: by design it outlives the deactivation
  of the user who made it, until it is revoked itself. The exception is a
  token whose name starts with "AI assistant" (the AI assistant connection's
  own, or one made for SlowBooks Switchboard): it stops working when the
  administrator who made it is no longer an administrator of that company.
- **Combined reports.** Reports → Combined Profit & Loss and Combined Balance
  Sheet put the companies side by side, a column for each and a Total column,
  for the same dates and basis. A person sees only the companies their sign-in
  opens (the ones the company switch opens with a click), each with the role
  that company gives them. With a firm profile (below), a person signed in
  with the firm's sign-in sees the firm's companies they are in. The other
  company files are only read. Amounts between the companies are not
  eliminated, and the report says so. An API token or an AI assistant cannot
  run them.
- **Starting the server** brings every company in the list up to this version
  before it serves any of them. A company that cannot be brought up (a failed
  migration, or a file encrypted under its own recovery key, which only opens
  at the SlowBooks Pro window) is named in `launcher.log` and is not served. To
  serve encrypted company files, set `COMPANY_FILE_ENCRYPTION_SECRET` in the
  server's `.env` **before** turning encryption on; every company is opened
  with it. (Turned on without it, the company gets a recovery key instead,
  and the next server start refuses the file.)

Customer pay links, the employee portal and payment-provider webhooks still
reach only the company the server was started for (the last one opened on the
host).

## A firm profile: one sign-in for a firm's staff

A bookkeeping or accounting firm keeps many clients' books on one install.
With a **firm profile**, each person in the firm has one username and one
password for all of them, kept in one place, and the sign-in screen asks who
you are before it says anything about the companies.

**Setting it up.** A firm profile is made on a new install, before any
company is set up. The first screen asks two questions: *One business, or
many clients?* and *Just me on this computer, or several people?* Choose
**Many clients**, name the firm, and make the first person: the firm
administrator. (In the desktop app, *One business, or many clients?* is on
the app's first screen, before any company is named.) The firm comes first
and needs no company of its own:

- The administrator is shown their recovery codes once, and then lands,
  signed in, in the **sample company** (named "Sample: …" wherever companies
  are listed), which is there to try things on. Its Home page says where to
  go next, with one button: **Settings → Firm**. Anyone else of the firm who
  signs in before the firm has a company of its own is told to come back
  when the administrator has finished. There is no button that removes the
  sample company; it stays on the list, and only the firm's people can open
  it.
- Tick **Keep our firm's own books here** on the firm's set-up screen and a
  company named after the firm is made as well, and opened. It starts
  unticked: a firm that keeps its own books somewhere else adds nothing, and
  can add them later like any company.
- Staff are added under Settings → Firm → Firm Staff, and clients' companies
  under Companies → + New Company (one at a time, or many from a
  spreadsheet). On a server whose first company file was never set up,
  **Add a company…** under Settings → Firm sets that file up first.

(One business and just me is the setup
SlowBooks Pro has always had. "Several people" turns nothing on by itself:
when setup is done, SlowBooks Pro shows **Serve this office from this
computer**, which says what will happen and asks first; where this computer
cannot do that, it says why and points to this guide. With no company yet,
the company list on the computer offers the same.) An install that already
has companies gets a firm profile from Settings: see **An install that
already has companies**, below.

**Signing in.** The sign-in screen asks for a username and a password and
nothing else. Before that, the server names no company, no username, no logo
and no count of either. After it, the person sees only the companies they
have a sign-in in, picks one, and switches between them from the topbar with
no second password. A company they are not in is answered exactly like one
that does not exist.

- **Ten wrong passwords in a row from one computer lock that username at
  that computer for 15 minutes**, on top of the limit on attempts from one
  address. The person can still sign in at another computer, so nobody can
  keep someone out by typing wrong passwords for them. (Computers that reach
  the server through one shared address, such as a reverse proxy that does
  not pass the caller's address on, count as one.) A locked username, an
  unknown one and a wrong password all get the same answer: "Incorrect
  username or password". Firm Staff shows a person whose sign-in is locked
  at some computer, and until when.
- A sign-in that sits at the company list ends after the same idle time as
  any other sign-in.
- **Forgot your password?** A firm administrator resets it (below). A firm
  administrator who has forgotten their own has two ways back:
  - **Use a recovery code**, anywhere the sign-in page opens: in a browser
    on the network, and on a computer that serves the office. **Forgot your
    password?**, then **Use a recovery code**: the username, one of their
    ten recovery codes, and a new password twice. The code is used up, their
    other sign-ins end, and the firm's log records it. See "Recovery codes"
    below.
  - In the SlowBooks Pro window on the computer that holds the books:
    **Forgot your password?**, then **Set a new firm administrator
    password**. It is offered in that window only, never in a browser or on
    a server that serves the office. Their other sign-ins end, and the
    firm's log records it.
- A firm administrator reaches **Firm Staff** and the firm's companies from
  the list of companies too, with no company open: **Firm staff and
  companies**. It is the same page Settings → Firm opens. With no company to
  open, the list offers a firm administrator **Add a company**.

**Recovery codes.** Every firm administrator has ten recovery codes, so one
who forgets their password is not locked out of a server nobody sits at.

- The codes are **shown once**, to the administrator themselves, right
  after they have chosen their own password: when the firm profile is made
  at first-run setup, when it is set up on an install that already has
  companies, when a new firm administrator replaces their one-time password,
  and at the next sign-in of a person whose role was changed to
  administrator. The page has **Copy** and **Print**. Nothing opens until
  the person ticks **I have saved these codes**. A page closed before the
  tick shows a new set the next time, and the set not saved stops working.
- **Each code works one time.** It sets a new password under **Forgot your
  password?** → **Use a recovery code**. It can be typed with or without the
  hyphens, in capitals or not. The letters O, I and L and the digits 0 and 1
  are never in a code.
- They are never shown again and never sent anywhere. The firm profile keeps
  a scrambled form of each that a code cannot be read back from, so nobody,
  the firm's other administrators and SlowBooks Pro support included, can
  look them up. **Without the codes and without another firm administrator
  there is no way back in** on a server; on a desktop install the reset in
  the SlowBooks Pro window (above) still works.
- A wrong code gets one answer, "That username and recovery code did not
  work", whatever was wrong: the code, the username, a person who is not a
  firm administrator, a sign-in that is off or one that is locked. Wrong
  codes count with wrong passwords toward the same lock: ten in a row from
  one computer lock that username at that computer for 15 minutes.
- Firm Staff shows a firm administrator how many of their own codes are
  left, and says so at the top, and on the list of companies, when **three
  or fewer** are left.
- **New recovery codes…** in Firm Staff makes a new set for the person
  signed in, after their current password: the old codes stop working and
  the new ten are shown once. Use it when the sheet is lost or most codes
  are used. It is not a way back for someone who cannot sign in.
- When another firm administrator **resets** a person's password, turns
  their sign-in **off**, or changes their **role**, that person's codes stop
  working. If they are a firm administrator afterwards, they are shown a new
  set when they next choose their own password or sign in.
- A recovery code sets the firm password and nothing else. It is not a
  company's **recovery key** and opens no encrypted company file: a company
  file encrypted under its own recovery key still asks for that key, as
  before. A firm person's password never opened such a file.
- An API token cannot use a code, make a set, or read a count.

**Settings → Firm.** The firm's things have a group of their own in
Settings, shown to firm administrators only: **Firm profile** (the firm's
name), **Firm Staff** (its people, their recovery codes and **Firm
activity…**) and **The firm's companies** (where each company stands, each
one's own sign-in address, bringing a company in, adding one, removing the
firm profile). A company's own things stay where they were: its **Users**
and its own sign-in address are under Users and security. On an install of
several companies with no firm profile, an administrator sees the Firm group
with only the offer to set one up, and a one-time card on the Home page says
so ("New: a firm profile"); nothing changes until they do. An install of one
company keeps that offer under Users and security.

**Firm Staff** (Settings → Firm → Firm Staff, for a firm
administrator) lists the firm's people, adds one, changes a role, turns a
sign-in off or on, and resets a password.

- A new person gets a **one-time password**, shown once. They choose their
  own at the first sign-in and nothing opens until they do. A reset works the
  same way, and ends that person's open sign-ins.
- **Turning a sign-in off ends that person's access to every company at
  once**, open sign-ins included: their next request is refused.
- The role in Firm Staff is the role a person **starts with in each new
  company**. Each company keeps its own row for the person, so a company's
  administrator can change the role there, or deactivate the person in that
  company alone, under Settings → Users and security → Users. Rows that come
  from the firm read "firm sign-in"; their password is not set there.
- **A new person is added to every company the firm has**, with the role
  chosen for them, unless **Add to every existing company** is cleared. They
  are in every company made after that either way.
- Beside a firm administrator who has used one of their recovery codes,
  Firm Staff reads "recovered with a recovery code on" the date, and how
  many they have left. Every firm administrator sees that line.
- **Companies…** beside a person lists every company with their role in it,
  changes one, and has **Add to Every Company** (with one role for all, or
  the role they have in the firm) and **Take Out of Every Company**. Each
  company answers for itself: done, already so, or skipped with the reason
  (the company file is missing, it is encrypted and locked, it has not been
  opened in this version yet, one of its own users has that username, or it
  would be left with no active administrator). Nothing is skipped silently,
  and running it again is safe: a company already as asked says so. A
  person already in a company keeps the role that company gave them.
  Removing turns the person's row off in each company and never deletes it:
  the audit trail names it. Each company's audit log gets its line, and the
  firm's log one line for the run with the counts.
- **Combined Profit & Loss and Combined Balance Sheet** offer a firm person
  the companies of the firm they are in, and no other: each company is asked
  for that person's own row when the report is opened and again when it is
  run. The role is the one that company gives them, and Hide donor identity
  on their Read-only row in a company numbers the donors in that company's
  column. Taken out of a company, or past an end date there, they stop being
  offered it at the next request. It is the same in the desktop app, which
  reads the other companies' files without opening them. A company file that
  cannot be read now (missing, locked, or not yet opened in this version) is
  not offered to a firm person. The firm profile gives a company's own user
  no other company.
- With a few hundred companies this takes a while (about four seconds for
  100 on an ordinary PC). It runs on its own and the page shows how far it
  is; one such run at a time.
- To put one person in one company from inside it, open it and choose them
  under Users, **Firm staff not in this company**, then **Add to This
  Company**.
- The firm always keeps at least one active firm administrator, and a
  company always keeps at least one active administrator.
- Each change is a line in the firm's own log (**Firm activity…** on the same
  page; the file is `firm-audit.log` in the data folder): who did it, when,
  and what changed, never a password. A role change made inside a company is
  in that company's audit log, as always.
- Only firm administrators add a company on a firm's install: sign in, and
  choose **Companies**, then **+ New Company**.

**A company's own users.** A company can still have users of its own, with
their own passwords: a client who reads their books, say. Since the firm's
sign-in screen lists no companies, they sign in at **the company's own
sign-in address**. A firm administrator makes it under Users (**Make the
Address**); it looks like `http://<server>:3001/?company=<code>`. Send it to
the client with their username. **Make a New Address** replaces it, and the
old one stops working. A company's own user reaches that company only.

**An install that already has companies.** An administrator signed in to a
company, with that company's own username and password, opens Settings →
Firm → **Firm profile** → **Set up a firm profile…** (on an install of one
company it is under Users and security). The
screen says what changes before it asks, and it is worth reading twice:

- **On a server that serves several companies, it takes an administrator's
  sign-in for every one of them.** A firm profile changes the sign-in page
  of each company, so one company's administrator cannot set it up over the
  others. Your own sign-in covers the companies you administer with the
  password you type; for any other company, **Add another administrator's
  sign-in** takes that company's administrator's username and password (up
  to ten). If a company is left unproved, the screen names it and nothing
  is changed. A company nobody has set up yet needs no sign-in. When a
  sign-in added there is not an administrator's in any company, the Audit
  Log of the company you are signed in to gets a line (`firm_profile`,
  CHECK) with how many were given and how many opened nothing, never what
  was typed.

- **The sign-in page changes for everyone at once.** It asks for a firm
  username and password and names no company. The next time anyone else
  opens SlowBooks Pro they see that page, and their own username and
  password do not open it.
- You become the firm's first administrator, with a firm username and
  password you choose. Your sign-in in each company stays as it is; it is
  not turned into the firm's.
- **No company is changed.** Every company gets a sign-in address of its own
  (`http://<server>:3001/?company=<code>`), and until a company is brought
  into the firm that address is how its people sign in, with the usernames
  and passwords they have. The firm's page lists every address, with **Copy**
  and **Copy every address**: hand them out before you tell people about
  the change. In the SlowBooks Pro window on the computer itself, which has
  no address bar, the firm's sign-in has **Not one of the firm's staff?** →
  **sign in to your company**, which asks for the code at the end of that
  address (or the whole address) with the username and password.

**Bringing a company in** is done on the firm's page (**Firm staff and
companies** on the list of companies, or Settings → Firm → The firm's
companies → **Companies and the firm…**), and only on the word of one of that company's
own administrators: type that company's administrator username and password
and choose **Check**. It is checked against each company that is not in the
firm, so one sign-in used in several companies proves them all; a company it
does not open is left exactly as it is. Nobody gains a company they could not
already open. A check that any company refuses counts as a failed one, and
ten failed checks in a row lock checking for 15 minutes; a company nobody has
set up needs no check and does not count either way. Then, for each company
proved:

- a backup of the company is made first (it is among the company's backups,
  named `…-before-firm.db`), and a copy of the firm profile is put beside
  the backups;
- the firm's staff get rows in it with their firm roles;
- **each of its own users stays one of the company's own**, with the
  password they have, unless you say that user is one of the firm's people.
  A user matched that way signs in with the firm's username and password
  from then on and keeps the role they had in the company;
- the company keeps at least one active administrator throughout, or it is
  left as it is.

A company nobody has set up yet needs no proof and starts with the firm's
staff. A company left out keeps working as it always did, at its own
address, for as long as you like.

**Remove the firm profile** (on the firm's page, for a firm administrator,
with their password) is the way back. The screen says exactly what it does
and looks at every company first:

- it is allowed only when every company of the firm has an active
  administrator of its own, with a password of its own. A company that has
  none is named, and can be given one in the same step (one username and
  password, used for each such company). If any company still stops it,
  **nothing is changed anywhere**;
- a backup of each company is made first;
- in each company the firm's people are turned off, not deleted, and the
  company goes back to its own sign-in page;
- the firm profile file is moved aside in the data folder as
  `firm-removed-<date>.json`, not deleted, and you are signed out.

**When a client's books leave the firm.** Before the company file goes to
the client or to another bookkeeper, add a user in it with the Admin role
and a password of its own (Users → + Add User). Firm sign-ins work only
beside the firm profile they came from: on any other install those rows
cannot sign in, by a password or any other way, and the file still opens
with its own administrator. A company file from a firm that has no
administrator of its own cannot be set up again from the sign-in screen by
whoever holds it; restore a backup on the firm's install and add one.

**Programs and the AI assistant.** An API token still belongs to one
company. No token, and no AI assistant connection, can read or change the
firm profile or Firm Staff. On a firm's install a token's request has to name
its company (`X-SlowBooks-Company`), as on any server with several companies.

**Where it is kept.** The firm profile is one file, `firm.json`, in the data
folder (`C:\ProgramData\SlowBooksPro\data` on a Server Edition install,
`%LOCALAPPDATA%\SlowBooksPro\data` on the Windows desktop app,
`~/Library/Application Support/SlowBooksPro/data` on a Mac,
`~/.slowbookspro/data` on Linux). It holds the firm's name, each person's
username, name, role and whether they are active, and their password as an
Argon2id hash; never a password itself. On macOS and Linux only the account
that runs SlowBooks Pro can read it (mode 600); on Windows it has the data
folder's own permissions, which the Server Edition installer limits to
SYSTEM and Administrators. Every change is written whole, so a crash leaves
the old file or the new one. The one before the last change is kept beside
it as `firm.json.bak`.

**Backing it up.** Each time a company backup is made, a dated copy of the
firm profile (`firm-directory-<date>.json`) is put in the same `backups`
folder when it has changed; the newest ten are kept. Copy the backups folder
off the machine as before and the firm profile goes with it. To put one
back, stop SlowBooks Pro, copy it over `firm.json` in the data folder, and
start it again. **A company backup does not hold the firm's passwords**, and
a restored company's firm sign-ins work only beside the firm profile they
came from, so keep the two together.

**Not yet.** A firm profile needs the desktop app or Windows Server Edition
for now: a Docker or PostgreSQL server shows the usual first-run setup and
has none, and an install with single sign-on set up is not offered one. Signing in with an identity provider (OIDC) is not part of the
firm sign-in. 

**The desktop app on a firm's install.** The app's own window works the way
a served install does. It opens on the firm's sign-in page, not on a list of
company files, and says nothing of any company before someone signs in.
**Every start of the app asks for the sign-in**, whether or not the last
person signed out: the window is on the computer that holds every client's
books. (The company setting "Ask for the password each time SlowBooks Pro
starts" is not shown there, since the answer is always yes.) One
sign-in shows the companies that person is in; they open one with no second
password and change company from the switcher in the top bar. **Start
from** offers every company they administer, and combined reports offer what
they offer on a server. It serves this computer only: nothing is opened to
the network (that is still **Serve this office from this computer**).

What the list of company files used to do is done after signing in:

- **Open a backup as a company**, a company whose **file is missing**, and a
  company **encrypted under a key of its own** are on the firm's page
  (Settings → Firm → The firm's companies → **Companies and the firm…**),
  under **On this computer**, for a firm administrator. A backup is added as
  a company of its own. A backup of a company that was in this firm comes
  back in the firm, with the people who were in it when the backup was made,
  so look at who is in it; any other backup is outside the firm until it is
  brought in. An
  encrypted company is unlocked there with one of its own administrators'
  sign-ins or its recovery key each time SlowBooks Pro is started; until
  then nobody can open it, and the key is forgotten when the app closes.
- **A company's own user** has no address bar to paste the company's sign-in
  address into: the firm's sign-in has **Not one of the firm's staff?** →
  **sign in to your company**, which asks for the company's sign-in code (the
  part of its address after `company=`, or the whole address) with the
  username and password.
- **A firm administrator's forgotten password** is still set from the
  sign-in page in that window. A company administrator's own forgotten
  password is reset by another administrator, as on a server.
- Setting a firm profile up, or removing it, while the app is open starts
  the window again the right way: on the firm's sign-in, or back on the list
  of company files.

## Reaching it from outside the office

Server Edition is **plain HTTP** on a trusted network. Do not port-forward
it to the internet: the sign-in page lists companies and usernames to
whoever reaches it, and the session cookie travels unencrypted.

- **A VPN** is the simple answer for an accountant or a person working from
  home: Tailscale, WireGuard or the office router's own VPN puts their
  computer on the office network, and nothing is exposed. This is the setup
  to recommend.
- **A tunnel with a sign-in in front** (a Cloudflare Tunnel with Cloudflare
  Access, or the like) also works: the tunnel's agent runs on the host and
  forwards to `http://localhost:3001`, and the access policy decides who gets
  through, by email. Two things to know: customer pay links, the employee
  portal and payment webhooks need a bypass in that policy or customers,
  employees and the payment provider are blocked; and the server still has
  no HTTPS of its own, so the cookie has no Secure flag and there is no HSTS.
  Follow the tunnel provider's own documentation for the steps.
- **A cloud server** running the Docker image behind a real certificate is
  the right answer when the books should live off-site: [cloud-hosting.md](cloud-hosting.md).

The first two are set up step by step, for one accountant, in
[remote-access-for-your-accountant.md](remote-access-for-your-accountant.md).

**Installing it as an app on a phone.** A phone or a computer can install
SlowBooks Pro as an app (its own window and the turtle for an icon: Chrome and
Edge offer Install app, Safari offers Share → Add to Home Screen; Settings →
Preferences → Install app has the button or the steps), but only
for an address that starts with `https://` or is `localhost`. Plain
`http://` at the server's name on the office network is not offered it, and
works as before. For a phone, give the server an HTTPS address first (a TLS
proxy, [tls-proxy-setup.md](tls-proxy-setup.md), or a VPN's own HTTPS name
for the host). The installed app does not keep a copy of the books to work
offline: its service worker stores only the "can't be reached" page and its
icon, and shows that page when the server is off or the phone is offline.
The browser's own cache works as it does for any website, so what it has
fetched can stay in it as it would in a browser tab; treat a shared phone or
computer the same way.

With **Settings → Company → App icon** (an administrator's) the installed app's
icon can be the turtle (the default), a dark turtle, a turtle silhouette, the
turtle in a Santa hat, the company logo or one of up to 10 images uploaded there, drawn on a white, black
or dark square. On a server with several companies the icon follows the company
the page is signed in to. A phone or a computer keeps one installed app per
server address, so it shows one icon for that address, and an app installed
before the change may need removing and installing again to show the new one.
Installing as an app needs https:// (or the computer's own address).
The icons are fetched by the browser, often without the sign-in cookie. With
one company that is enough. With several, the page asks for the manifest with
the cookie, so it names the company signed in to; an icon fetched without it
is the started company's, or the turtle, never another company's picture.

## Honest limits (current release)

- **Plain HTTP** — run this on a network you trust (an office LAN behind
  your router). TLS support is planned; until then see the section above.
  `launcher.log` says so at every start ("SLOWBOOKS_SERVER_EDITION=1:
  serving plain HTTP to the local network").
- Comfortable for small teams (2–10 people). The database serializes
  writes; hundreds of concurrent users is not the design target. The server
  keeps a pool of 40 database connections for each company it serves, one
  for each request it can work on at once; a bigger team that sees requests
  queue can raise it with `SLOWBOOKS_DB_POOL_SIZE=80` in the `.env` beside
  the other settings, then stop and start the task. It never goes below 40.
- The update badge appears in-app as usual: opening the app asks
  dl.slowbookspro.com for the latest version, which tells that host the
  install's IP address and version. The check is always on; no setting
  turns it off.
- `--bind <IP>` serves one interface only; `--bind 127.0.0.1` serves the host
  alone and turns Server Edition mode off (the sidebar no longer says so and
  the sign-in screen lists no companies). Keep the LAN bind and let the
  firewall rule decide who reaches it.
- A firm profile (one sign-in for a firm's staff) is made on a new install
  only, and not on a Docker or PostgreSQL server; see "A firm profile" above.

## Troubleshooting

- **"Nothing happened" when running the exe** — the packaged exe has no
  console; output goes to `launcher.log` in the data folder
  (`C:\ProgramData\SlowBooksPro\data` for the permanent install,
  `%LOCALAPPDATA%\SlowBooksPro\data` otherwise), and `--serve-lan` shows its
  URLs in a popup + `connect-urls.txt`.
- **The quick trial does nothing** — the SlowBooks Pro window is open and
  holds the port; `launcher.log` says "already running". Close the window
  and run it again.
- **Double-clicking the exe shows a WebView2 error** — that's the
  *desktop window* needing the WebView2 runtime, version 101.0.1210.39 or
  later (the installer sets it up or updates it; the portable zip doesn't).
  `--serve-lan` doesn't need WebView2 at all — browsers on client machines
  are all it takes.
- **Other computers can't connect** — the firewall rule covers private and
  domain networks; if Windows calls the office network Public, change the
  network's profile to Private (Settings → Network & internet → the network
  → Network profile type, or the `Set-NetConnectionProfile` line the install
  script printed). Confirm host and clients are on the same network.
  The quick-trial path relies on you clicking Allow at the firewall prompt.
- **The server stops after the host sleeps or goes on battery** — an install
  made before 2.31.3 used Task Scheduler's defaults, which stop a task on
  battery; run the install script again to re-register the task with the
  current settings.

# Changelog

Notable changes between releases. Format roughly follows
[Keep a Changelog](https://keepachangelog.com/). The internal build order
used during development is captured here so the README can stay focused
on what the software does, not on what sprint shipped what.

### Unreleased

- **Install updates automatically (#1991).** A new choice under Settings → Users and security → Updates, off unless an administrator turns it on. It takes stable releases only, waits 3 days after a version first appears, and checks the download the way Update now does, and again just before installing; the installer must come from that version's own release on GitHub and be exactly that version. A Windows Server Edition host updates itself overnight when nobody is working (someone typing in a form, in the employee portal or on a pay page counts as working), after a backup of every company, and tells the next administrator who signs in how it went. The Windows desktop app installs when you close it (a copy installed for everyone asks first; with more than one window open, the last one closed installs). The macOS app opens the checked disk image when you close it and asks you to drag it over. Linux and Docker are not offered it. The server guide's [Updating, stopping and starting](docs/server-edition.md#updating-stopping-and-starting) has the details.
- **A Bookkeeper's sign-in can be given Can run payroll (#2010).** A bookkeeper who runs payroll had to be made an administrator, which also handed over users, settings and backups. An administrator can now tick **Can run payroll** beside a Bookkeeper under Settings → Users and security → Users, the permission an API token has had since 2.31.12. That person opens Payroll & HR (pay runs, tax forms, benefits, garnishments, union payroll, employees and their pay) and is shown pay wherever the books show it, job costing and field tickets included. An employee's bank accounts, documents, E-Verify and portal sign-in, the full Social Security number, the direct deposit file, onboarding and weekly timesheet review stay an administrator's, as do users and settings. The box is off for every existing sign-in, is offered for the Bookkeeper role only, takes effect and is withdrawn without anyone signing in again, is cleared when the person's role changes, and each change is in the audit log. [Server Edition](docs/server-edition.md#can-run-payroll-on-a-bookkeepers-sign-in) lists what it reaches.
- **A sign-in whose role this version does not know is refused (#1935).** Roles are checked when a user or an API token is saved, so this only comes from a company file edited by hand, or one a newer version gave a role this one has not heard of. Such a sign-in used to be treated as a Bookkeeper. It now opens nothing: the page says "This sign-in has a role this version of SlowBooks Pro does not know, so nothing opens for it. An administrator can set its role under Settings → Users." and offers **Sign out**. An API token with such a role is refused the same way, with its permissions.
- **A Route sales API pack (#1984).** An app a route-sales driver carries had to be given a Bookkeeper token, which can change all the daily books. **Route sales** looks up customers and items, writes invoices and credit memos, applies a credit, records payments, and corrects the stock after a count; it deletes nothing. A token limited to it is refused everything else. [API packs](docs/api-packs.md) lists its operations. The pack does not hold the company's whole settings, which carry its tax ID and bank and mail details: a new read, `GET /api/settings/sales-defaults`, gives such an app the part it needs (the company's name and address, terms, tax rate, invoice prefix and the like), and is in the pack.
- **New invoices, credit memos and credit applications honor an `Idempotency-Key`, as payments do (#1985).** A program that works offline and sends what it queued again after a dropped connection makes each one once: the same key with the same request answers with the first record, and the same key with a different request is refused.
- **Scan several receipts at once (#1952).** Drop or choose up to 50 receipts at a time from **Receipts to Review** on the dashboard or **Scan Receipts** on Expenses and Bills. Each receipt shows its own line (`Uploading`, `Waiting`, `Scanning`, `Ready`, or `Could not be read`), uploads pace themselves under the server limit, and ready receipts can be opened one at a time as an expense or bill or discarded.

- **A scanned receipt waits 72 hours, not 24 (#1952).** A receipt scanned on a Friday evening was gone before Monday morning. A scan that has not been turned into an expense or a bill now stays in Receipts to Review for three days.

- **Your receipt is ready (#1952).** Close the form while a receipt is being read and a message in the corner lets you open it when it is ready. Receipts to Review on the dashboard shows the state of each scan and lets you start an expense or bill. Only the person who uploaded a new receipt sees it.

- **A receipt is kept while it waits to be read (#1952).** The form shows Waiting and Scanning. If the reader times out or the server stops during a scan, choose Try again or Enter it by hand without uploading the receipt again.
- **Contact names can go in your own email templates and documents (#1959).** `{{ contact_name }}` is the person the document is addressed to: the Attn contact on it, or the first contact who receives that kind of document, or the customer's first contact. With no contacts it reads the customer's name. `{{ contact1_name }}`, `{{ contact2_name }}` and `{{ contact3_name }}` are the customer's contacts in the order the customer's page lists them. Use them in Settings → Email Templates, in the reminder rules, and in local templates for invoices, estimates, credit memos, statements and letters. The emails and documents SlowBooks Pro comes with do not change.

- **Contact support: Reveal log file is offered only to an administrator (#1942).** In the installed app, the button and the request behind it now follow the same rule as the log lines in a support request: an administrator who is signed in. The other roles keep the note that an administrator can send the log. A company with no sign-in set up works as before.
- **SimpleFIN: a bridge that answers "not ready yet" is asked again (#1975).** SimpleFIN's bridge can answer a sync with a redirect that means "ask again", and a sync then stopped with "bridge is unavailable". SlowBooks Pro now follows up to three redirects, waiting a little between tries, and only to the address the connection already uses, over https; your SimpleFIN credentials are never sent anywhere else. If SimpleFIN is still not ready, the message says so. When SimpleFIN answers "payment required" (HTTP 402), the message says that, and to check your SimpleFIN account or ask SimpleFIN, since it does not always mean money is owed. An unexpected answer names its HTTP number, and a timeout, a name that cannot be looked up and a certificate that cannot be verified each have their own sentence.
- **The email preview is drawn in a sans-serif face (#1943).** An email that names no typeface of its own came out in the browser's serif face in the Email dialog's preview and in the template preview in Settings. Both now start from Arial, as most mail programs do; a typeface the email names is used as before. The email that is sent does not change.
- **A paycheck imported from QuickBooks Desktop is an administrator's to read, like pay recorded here (#1934).** The ledger import (Transaction Detail by Account) brings each paycheck in as a journal entry named for the employee. A Bookkeeper, Accountant or Read-only sign-in now reads that entry and its amounts with "Paycheck" in place of the employee's name and the line memos: on the journal, the General Ledger, the registers, an account's transactions, Profit & Loss Detail, Find, the CSV files saved from them and the audit log. Find no longer lists a paycheck for a search by the employee's name; its number or amount still finds it. The AI assistant is given these entries the same way. An administrator reads them as imported. Nothing in the company file changes, so paychecks imported before this update are covered. A liability check and every other imported entry read as before.
- **Cost types: a curly quote is refused in a new code (#1944).** The Mac window turned a typed quote into a curly one, and a code took it. A curly, low or angle quote is now refused with the same sentence as a straight one, and the Code box no longer lets the system correct what is typed. A company file that already holds such a code opens and works as before.
- **A save against a record someone else changed is refused (#1949).** When two people have the same invoice, estimate, bill, customer, vendor or item open and both save, the second save used to replace the first without a word. The second person is now told, for example "This invoice was changed by Dana Reyes on 2026-12-31 at 14:05 after you opened it. Reload it and make your change again." The form stays open with what was typed. A payment received on an invoice does not count as a change to it. Through the API, each of these records answers a `version`; send it back in `If-Match` on the edit and a stale one is refused with 409 `record_changed`. An edit that sends no `If-Match` is saved as before.
- **Receipt scans: several at once no longer hold each other up past the time limit (#1952).** On an install that reads receipts with Tesseract (Linux and Docker), each scan started a thread for every processor core, so scans at the same moment slowed each other down and could end in "Tesseract timed out after 20s". Each scan now uses one thread. What is read from a receipt does not change. The Mac and Windows apps use the system's own reader unless Tesseract is chosen in Settings, so most see no difference.
- **Combined Profit & Loss and Combined Balance Sheet across company files (#1983).** Reports has two new statements for a person who keeps several companies in one install: a column for each company and a Total column, for the same dates and the same basis. Each column is that company's own statement. Accounts line up by number and name, and an account only some companies have is a row of its own. Amounts between the companies are not eliminated, and the report says so on the screen, the PDF and the CSV. Only the companies you can open with the sign-in you used are offered. The other company files are only read, never changed. In the desktop apps and Server Edition; a Docker or PostgreSQL server serves one company and does not offer them.
- **Past customers (a nonprofit's Past donors) sorts by its column headings (#1958).** Press a heading to sort by it, and again to reverse it: two presses on Lifetime sales put the largest first, and two on Last job (Last grant) the longest since. A customer with nothing in that column comes last either way. Save CSV and Labels PDF come in the order on the screen, still without the customers marked do not contact unless they are included. The order is in the report's address, so a bookmark opens in it. In the dark theme, a heading that sorts stays readable under the pointer on every list.
- **Hide donor identity: a token or a Read-only user can work the books without seeing who gave (#1969).** An administrator ticks **Hide donor identity** on an API token (Settings, API Tokens) or on a Read-only user. Donor and customer records, giving statements, acknowledgment letters, contributions by donor, customer statements, attachments, the audit log, bank rules and whole-file exports are then refused in one sentence. Everywhere else a donor would be named, the answer says "Donor" and the donor's number ("Donor 1042"): in the ledger, registers, deposits, invoices, payments, reports, reconciliation and Find, in CSV, print pages and PDFs, and in the text the ledger saved ("Payment from ..."), a name from before a rename included. A search that could match a donor's name finds nothing; a search by a document number, an amount or a memo word works as before. Amounts, funds, accounts and dates do not change. A token cannot have this and **Can make backups** together. A name typed into a memo in other words than the donor's record has cannot be recognized; `docs/server-edition.md` lists this and the other limits. The setting is off unless ticked, and nothing changes for anyone without it. Migration `f1969d0e7a3b` adds `hide_donor_identity` to `api_tokens` and `users`.
- **Update now takes an installer only from the published version's own release.** The download's address has to sit in the release it names, as every published one does. The signature, the publisher and the version were already checked and still are.

### v2.34.5 — A gift that was charged back comes off the giving statement

**Nothing in the company file changes.** 2.34.5 and 2.34.4 open the same files.

- **Nonprofits: the Year-End Giving Statement counts money that went back to a donor** (#1979). A gift entered on the bank register (or on a Make Deposits line) and later charged back, entered as a line below zero on the income account naming the donor, stayed on the donor's giving statement in full, while Contributions by Donor took it off. The statement now lists that line below zero, and its total and deductible amount are what the organization kept. A negative line on a processor's net payout counts the same way. The statement and Contributions by Donor agree for the donor.
- **A donor whose gifts for the year all went back is left out of the all-donors batch** of statements and emails. That donor's own statement still prints what the books hold.
- An acknowledgment letter is still never written for a line below zero.
- **If you already sent 2026 statements:** a statement for a donor with a chargeback entered this way overstated the gift by the amount charged back. Print that donor's statement again after updating.

### v2.34.4 — Pennsylvania unemployment wages count Section 125 deductions, and New Mexico's 2027 wage base

**Nothing in the company file changes.** 2.34.4 and 2.34.3 open the same files.

- **Payroll, Pennsylvania: employer unemployment tax is figured on wages before Section 125 deductions** (#1963). SlowBooks Pro took an employee's Section 125 deductions (health, dental and vision premiums, an HSA through the plan) off the wages for every state's unemployment tax, as federal unemployment tax does. Pennsylvania's Unemployment Compensation Law counts them: section 4(x) defines wages as all remuneration and leaves out only what an employer pays under a plan. From pay dated in 2027, a Pennsylvania paycheck's employer unemployment tax, the year's wage base and the state unemployment report are figured with those amounts left in. Social Security, Medicare and federal unemployment tax are as before, and so is every other state.
- **Pay dated in 2026 is left as it was figured**, so each paycheck, the year's wage base and the fourth-quarter report still agree with each other. If Pennsylvania employees had Section 125 deductions in 2026, the unemployment wages SlowBooks Pro reported for them were low by those deductions.
- A Pennsylvania paycheck dated in 2027 and processed before this update keeps the tax it was figured with; the wage base and the report count its full wages.
- **Payroll, New Mexico: the 2027 unemployment wage base is $36,000** (it was $34,800 for 2026), as the Department of Workforce Solutions has published it. New Mexico's 2027 withholding tables are not out, so a 2027 pay date there is still figured with the 2026 tables when you choose to go on, now with this wage base.

### v2.34.3 — A void or a pay run sent twice at once is done once, and three smaller fixes

**Nothing in the company file changes.** 2.34.3 and 2.34.2 open the same files.

- **An action sent twice at the same moment is done once.** A void, a pay run's Process, an approval, a post and the like are each refused a second time by a check: "already voided", "already processed". Two requests at the same moment, such as a double click or two people on one record, could both pass that check before either had saved, and both went on: a journal entry reversed twice (#1956), a draft pay run posted twice (GHSA-85g5-2q86-whw7, reported privately). The second request now waits for the first to finish and is then told it was already done. This holds on a desktop company file and on a PostgreSQL server alike.
- **If your books already hold an entry that was voided twice**, nothing is changed for you. Books Check now names such an entry on an inventory account, with the amount the second reversal took out, and a journal entry for that amount puts it right.
- **Books Check: a voided journal entry is no longer listed under Inventory** (#1957). The list of postings on an inventory account that moved no item left out the reversing entry but kept the entry it reversed. The two cancel, so neither is listed.
- **Payroll: the Hours box on a pay run takes hundredths of an hour** (#1960). It took whole and half hours only, so hours from a time clock such as 86.75 were refused by the browser. The pay was always figured from whatever hours it was given.

### v2.34.2 — Security fixes for installs several people use, and for online payments

**Nothing in the company file changes.** 2.34.2 and 2.34.1 open the same files. Most of what follows matters on an install that several people sign in to, or that runs on a server; on a desktop one person uses, the online payment fixes are the ones that apply.

- **Security: online payments are matched to their checkout.** A payment notice from Stripe, PayPal or Square is recorded only on the invoice whose checkout this company file opened, only once the provider says it is paid, and only in US dollars. Before, a notice was applied to the invoice number it named. A notice from the same provider account that belongs to another company file, a copy of this one or another tool is now ignored, and it no longer answers with an error the provider keeps sending again. A customer who pressed Pay twice and paid in the earlier tab is still recorded.
- **Security: Stripe on a server with several company files.** Each request to Stripe carries its own company's key. Before, the key was set once for the whole server, so two requests at the same moment could run under one company's key.
- **Security: cost type codes on the job pages.** A cost type's code is text someone typed, and the job pages wrote it into the page as it was. It is now written as plain text everywhere, and a new code cannot hold a quote, an angle bracket or a backslash. Codes such as `permits_&_fees` work as before.
- **Security: limits on what an upload expands to.** A workbook, a zip of export files or a receipt image is held to limits on what it becomes when opened: 250 MB unzipped, 25,000,000 cells, 100 megapixels. Workbooks are read in the background, two at a time. Before, a small file made for the purpose could hold up the server for everyone or use up its memory. A file over a limit is refused with a sentence that says what was too large; real exports, bank files and phone photos are far under them. An attachment, a logo and a payment notice are no longer read whole before their size is checked.
- **A spreadsheet that states the wrong size for itself imports every row and column it holds.** Before, rows and columns past the stated size were left out without a word.
- **Security: the log in a support request.** The last lines of the server's log go into a support request only when an administrator, signed in, sends it. On an install with several users that log holds other people's activity. The other roles send the rest of the request, with a note that an administrator can send the log.
- **Security: the invoice email preview.** The preview is drawn in a sandboxed frame, as the template preview in Settings is, so nothing in a saved template runs in the app.
- **Security: the AI question tool.** A labor or time-off journal entry is given to the AI provider without the employee's name, and is not found by the name.

### v2.34.1 — Item counts put back after the update to 2.34.0, two security fixes, and six construction API packs

**Make a backup before you update.** A company file 2.34.1 has opened does not open in 2.34.0 again.

**Item counts the update to 2.34.0 lowered are put back.** An item made with a starting quantity before 2.27.0 had its quantity on hand lowered by that quantity when 2.34.0 first opened the books. 2.34.1 puts those counts back the first time it opens them, with nothing to enter, and no longer lowers one on a new update. Average costs and the ledger are not changed. An item adjusted by hand since is left as it is, and Books Check says how many were put back and how many were left.

**Security: email templates.** A template is now filled in from a copy of a document's fields, and only an administrator changes, previews or test-sends one. The shipped templates read as they did, and every role still reads them. If you wrote a template of your own, preview it after updating: a template reads the document's own fields and no longer reaches other records, such as a customer's other invoices, and the preview names anything it cannot fill in. Email templates are still a work in progress: please review the preview carefully before sending (GHSA-r8xx-cjv7-43h9, reported privately).

**Security: pay rates in job costing.** Job costing and field tickets no longer show an employee's hourly rate, or the employee's name beside a labor cost, to a sign-in or API token that cannot run payroll. On a T&M field ticket a bookkeeper types the bill rate for an employee's labor, and a change order made from a ticket lists that labor as Labor. A change order prices each line at its cost, so the unit cost of that labor line is the employee's cost rate for anyone who can open the change order. A role that reads both time entries and job costs can still work out a labor cost rate from hours and amounts: give an employee a Job cost rate of its own to keep pay out of job costing. A T&M ticket whose bill rate an administrator leaves blank bills that labor at its cost rate plus the job's markup, so on a job with no markup the bill rate is the cost rate (GHSA-mgwc-h9m8-f53g, reported privately).
- **Security: pay elsewhere in the books.** The same rule now holds on the Time Off page (a bank's dollar value and Revalue are an administrator's), in time-off journal entries, in an account's register and in the Audit Log. A pay run's burden line for an employer-paid benefit is now written "Labor burden: Health (HLTH) — Name".
- **Bank rules with many `*`.** A rule whose pattern held many stars could hold up the bank feed. Patterns match what they matched before, at once.

**A Job cost reporting API pack (#1898).** An owner's dashboard, or a program that prepares the work-in-progress schedule a surety, a lender or an outside accountant asks for, had to be given a Read-only token, which reads all the books. **Job cost reporting** reads the figures of a contractor's jobs: contracts, budgets, cost by cost code and by vendor, the work-in-progress schedule, cost to complete, buyout and commitments, change orders, retainage, profitability with each job's unbilled costs, and equipment. It is 50 operations, none of them a write, and takes a Read-only token with no extra permission. Job Profitability also gives the income and costs tagged to no job, as one row. It leaves out job cost entries, unbilled costs and a job's transactions line by line, profit and loss by job, employees, time and payroll, and invoices, bills, purchase orders and change orders as records.

**A Certified payroll filing API pack (#1900).** A prevailing-wage reporting portal that files a covered job's weekly certified payroll needed a Bookkeeper token with Can run payroll, which also changes employees and processes pay runs. **Certified payroll filing** reads the jobs marked for certified payroll, the wage determinations and each week's report, as figures, CSV or PDF, and the hourly benefit plan credit of every employee who has one, and nothing else of payroll. It is 11 operations, none of them a write, and takes a Bookkeeper token with Can run payroll. A Social Security number is given as its last four digits. Marking a job, the week's statement and who signs it stay with a person in the app.

**An Estimating hand-off API pack (#1902).** A takeoff or estimating program that puts its finished bids in the books had to be given a Bookkeeper token, which can change all the daily books. **Estimating hand-off** looks up customers, jobs, cost codes, trade packages and items, adds a customer or a job, uploads a file and creates an estimate. It is 21 operations, 4 of them writes, and takes a Bookkeeper token with no extra permission. The pack says what these carry besides a name: the customer reads give the balance and tax ID, a new customer can come with a credit limit, and a new job with a contract amount and a status. It can't change or accept an estimate: a revised price arrives as a new one, and accepting, converting, voiding and emailing stay with a person in the app.

**A Progress billing and change orders API pack (#1904).** A contractor's own project management program had to be given a Bookkeeper token, which can change all the daily books. **Progress billing and change orders** reads a job's contract and schedule of values, creates, changes, submits, revises and withdraws change orders, and fills in and submits the month's pay application. Changing a pay application also sets its retainage, tax and deposit applied, and both kinds of document can be changed after a person submitted them, until they are approved. The reads carry the contractor's cost and markup, so it is not for a program an owner signs in to. It is 36 operations, 9 of them writes, and takes a Bookkeeper token with no extra permission. Approving, which moves the contract and makes the invoice, stays with a person in the app, as do rejecting and voiding, lien waivers and payments.

**A Field time API pack (#1926).** A time clock or crew app that sends hours to the books had to be given a Bookkeeper token, which can change all the daily books and approve the hours it sent. **Field time** reads the employee list, the jobs and the cost codes, sends each worker's hours and submits them. Hours sent again with the same `Idempotency-Key` after a dropped connection are saved once. It is 10 operations, 2 of them writes, and takes a Bookkeeper token with no extra permission; pay rates are blank. Approving hours, changing or deleting an entry and posting hours to a job stay with a person in the app.

**A Subcontractor compliance API pack (#1927).** A tracker that collects certificates of insurance, W-9s and lien waivers had to be given a Bookkeeper token, which can change every vendor and pay a bill. **Subcontractor compliance** reads each vendor's paperwork and what is missing, changes those facts alone, and records the lien waivers and notices that come in with their files. No answer it gets carries a vendor's tax ID. It is 14 operations, 4 of them writes, and takes a Bookkeeper token with no extra permission. Where SlowBooks Pro may hold bills for missing paperwork, recording the paper lifts the hold SlowBooks Pro placed, as it does in the app; a hold a person placed, and paying, stay with a person.

- **Income by Customer and Sales by Item have a Columns choice, like the Profit & Loss.** A column for each day, week, month or year across the dates, with a Total column, on the screen, in the PDF and in the CSV. The Total is the figure the report shows without columns, and each row and each column adds up on both bases. A year is the company's fiscal year (#1907).
- **Make Deposits' list of payments waiting sorts by its headings.** One press on Method puts the cash payments together; Date, Received From, Check # / Ref and Amount sort the same way, and ticked rows stay ticked through a sort. Once a heading has sorted the list, the deposit and its printed slip list the payments in that order; a deposit made from an unsorted list lists them oldest first, as before (#1908).
- **The Invoices list has From and To dates beside the status filter.** The list shows the invoices dated in the range, oldest first, and Print all follows it, still 200 at a time. Void invoices are left out of a printed range unless the status filter asks for them (#1909).
- **Form 940 line 8 is line 7 times 0.006, as the form figures it.** It was each paycheck's FUTA tax added up, each already rounded to the cent, which could leave line 8 a few cents from the form's own arithmetic; line 12, for a credit-reduction state, follows it. When the year's paychecks accrued a different amount, a note under the worksheet says how much, and the form's figures carry it as `futa_tax_accrued`. Form history's Check still matches a 940 generated before, and says both figures when line 8 moved (#1925).
- **A bill payment that names no account is not paid from an inactive Checking.** With no account named and no active default pay-from account, a payment sent through the API fell back to Checking even when Checking was inactive. It is now refused with a sentence that says to name an account or choose the default under Settings → Connections → Bill Payments, and nothing is saved. A credit card charge that names no card is refused the same way when the Credit Card account is inactive (#1906).
- **Approved time stays as it was approved.** A time entry the office entered takes no change once it is approved: the change is refused with "This time entry is approved. Reject it, change it and submit it again.", and a program that sends the entry back unchanged is answered as before. An approved entry can no longer be sent back to submitted without a reject, which took its hours out of the next pay run without a word, and hours that are on a pay run or posted to a job can't be submitted again. Hours on a pay run can't be rejected until the pay run is voided or discarded, and a rejected entry no longer shows who approved it before. Time an employee entered in the portal is reviewed a week at a time, as before.
- **Time entries honor an `Idempotency-Key`, as payments do.** A program that sends hours again after a dropped connection records them once (#1897).
- **A vendor's W-9, trade license and certificate of insurance can be read and changed on their own.** `GET` and `PATCH /api/vendors/{id}/compliance`, and a list at `/api/vendors/compliance`, carry those facts without the rest of the vendor and never its tax ID. The answer of a vendor edit also leaves the tax ID out for an API token limited to a pack that withholds it, as the vendor reads already did (#1897).
- **A lien waiver or a lien notice received through the API can arrive with its paper.** Upload the file to `/api/attachments/pending` and name its id in `pending_attachments`, as on a bill (#1897).
- **A certified payroll report downloaded with an API token saves nothing.** The download no longer saves the week or marks it printed; a signed-in person's print and download work as before (#1897).
- **The developer sandbox comes in a second kind.** An administrator can make a construction sandbox beside the first one: a made-up Construction company with jobs, pay applications, change orders, subcontracts, a lien waiver and a certified payroll week, with its own published answers (#1897, #1792).
- **The Chart of Accounts lists each account under its heading, a step in.** The kind of account (Bank, Accounts Receivable) was set in from the type above it, and the accounts under it were not, so the outline read backwards, most of all with account numbers turned off. An account's row now starts a step in from its heading, as the Balance Sheet lays them out, and a sub-account is a step further in as before (#1892, @jeremyrnelson).

### v2.34.0 — One balance wherever you read it, draft invoices, Stripe Invoicing with Stripe Tax, refunds and returned checks, a Sales Tax page, Form 1099-MISC, employee timesheets, real estate, and a LedgerSync bank feed with bank statements and check images

It carries everything in 2.33.6. **It changes how a company file is stored: a file 2.34.0 has opened does not open in 2.33 again**, so make a backup before you update. The first time it opens your books it checks every stored balance against what it is made of, corrects one that is off, and lists what it corrected in Books Check.

**Whole quantities: an item, or the whole company, can refuse a fraction (#1885, @jeremyrnelson).** Every quantity took four decimal places, so 2.5 of something sold only by the piece was saved without a word. The item form now has **Allow fractional quantities**, ticked as before; clear it and that item takes whole quantities only. **Settings → Sales** has the same choice for the company: clear **Allow fractional quantities** there and no item takes a fraction, services and hours billed included, so 1.5 hours can no longer be entered. While it is on, **New items allow fractional quantities** sets how a new item's box starts. A quantity that is not whole on such an item is refused in a sentence that names the line, "Line 2: Widget takes whole quantities, and 2.5 is not one.", and the line says so under its quantity box before the save is tried. That holds on invoices and drafts, sales receipts, estimates, recurring invoices, credit memos, bills, memorized bills, purchase orders, vendor credits, field tickets, inventory adjustments, an item's starting quantity and an invoice CSV import; a negative quantity is still taken where it was. Nothing already in the books is changed or rounded: an older document with 2.5 on it opens, prints, voids and reverses as before, and editing it holds only a new or changed quantity to whole numbers. An item that has 2.5 on hand can still have its box cleared; its form says the quantity on hand is not a whole number, and an inventory adjustment that brings it to one is taken. A document SlowBooks Pro makes from a saved one (an estimate converted, an invoice duplicated, a recurring invoice run, a purchase order billed) keeps the quantities it was saved with, and so does history imported from an IIF file. Migration `e5a8c1d7b3f2` adds the item's box. API: `allows_fractional_quantity` on an item, and `whole_quantities_only` on an item response says whether its quantities must be whole (#1885, @jeremyrnelson)

**Leases and a rent roll, for a company that keeps rental property (#1631, @benbakhshi).** They are the Property Management part of the Real Estate company type, behind its own switch: choose Real Estate under Settings → Company, then tick **Property Management** under Features. Brokerage is a separate box, and a company can use either or both. A property is a customer and each tenant a sub-customer under it. A lease holds the unit, the term, the rent and its steps, the monthly recoveries and the deposit, and **Set up billing** makes its monthly recurring invoice, which follows the lease: a rent step bills from its day, a first or last part-month is billed by the day unless the lease says otherwise (the form shows both amounts before you save), and a tenant who stays past the end of the term is marked **Holding over** and billed month to month until you enter a move-out date. The **Rent Roll** lists every lease as of any date, by property, with rent per square foot, what tenants owe and the weighted average term left, and exports to CSV.

**Form 941 line 2 leaves out pre-tax deductions, as W-2 box 1 does.** Line 2 held each paycheck's gross, so an employee's pre-tax 401(k), 403(b) or SIMPLE deferral, Section 125 premium and HSA amount were still in it. The form's instructions ask for the amounts that are also in box 1 of the W-2s, and line 2 is now figured by the same function: the year's four quarters add up to box 1 of the W-3. Roth contributions, a 2% shareholder's health premium and taxable employer benefits stay in, and an opening balance's quarter counts its gross less its pre-tax deductions. No tax changes, and neither do lines 3 and 5a to 12: a 401(k) deferral is still in the Social Security and Medicare wages of lines 5a and 5c. Form history's Check still matches a 941 generated before this and gives both figures. **If you filed a 941 from these figures** for a quarter in which employees had pre-tax deductions, line 2 was too high by them and the tax was right; ask your accountant whether to correct line 2 on a Form 941-X.

**Form 940 has lines 4, 5 and 6 apart, names the boxes for line 4, and lines 3 and 4 have what the company pays into employees' benefits.** Line 3 is every payment for employees' services, whether or not FUTA taxes it, and the form's instructions name employer contributions to a 401(k) plan and health benefits among them; line 4 takes the exempt ones off again. Both lines left out the employer side of the benefit codes: a 401(k) match, a company-paid health premium, an HSA contribution, a union fund. They are on both now, with those entered in an opening balance, and one that is taxable to the employee is still counted once. The taxable wages, the tax and the credit reduction are the same to the cent. The worksheet also printed the exempt payments and the pay over $7,000 as one figure on line 4. It now has line 4 (exempt payments), line 5 (pay to each employee over $7,000) and line 6 (the two together), as the IRS form does, and says which of boxes 4a to 4e to check and for which payments: a 401(k) match is 4c Retirement/Pension, a Section 125 or HSA amount 4a Fringe benefits, group-term life 4b. The kind comes from the benefit code's W-2 box 12 code, its Section 125 setting, or being one of SlowBooks Pro's own standard codes. A payment those do not classify, such as a union fund, is listed by name under 4e Other for you to look over; SlowBooks Pro has nothing that marks dependent care, so it never names box 4d. An opening balance is entered as totals, so for an employee already at the $7,000 base in it, only the exempt amounts in its benefit rows go on line 4; the rest is on line 5, and a note under the lines says how much. For programs using the API, `line_4_exempt_payments`, `line_4_boxes`, `line_5_over_wage_base`, `line_6_subtotal` and `opening_payments_undivided` are new on both 940 endpoints, and `exempt_payments` is still lines 4 and 5 together. Form history's Check still matches a 940 generated before this and says what was added. **If you filed a 940 from these figures** in a year the company paid into benefits, lines 3 and 4 were each low by that amount and the tax was right. If you copied the one figure onto line 4, it had line 5's amount in it; lines 6 and 7 add up the same.

**Two vendor records for one payee are counted together toward the 1099 threshold.** The threshold is for each person paid, and SlowBooks Pro measured each vendor record against it alone: a contractor kept as two vendors with the same tax ID, paid $1,200 and $1,100 in 2026, was over $2,000 and got no form. The payments of 1099 vendor records, active or not, with the same nine-digit tax ID, the same form and, on the 1099-MISC, the same box are now added together to decide. Each record still gets its own form with its own amount, and the 1096 counts and totals them. The 1099 Summary and the 1096 say which vendors were counted together and why, and `GET /api/tax-forms/1099`, `/api/tax-forms/1099-misc` and `/api/reports/1099-summary` add `counted_together`. A blank or incomplete tax ID matches nothing, and a vendor whose tax ID no other record has comes out as before. **If you filed 1099s from these figures**, look at the 1099 Summary for the year again if you keep two vendor records for one payee: if it now marks them REPORT, ask your accountant whether a form is still due.

**Sales tax has a page of its own, and Pay Sales Tax takes a collection allowance (#1830, @jeremyrnelson).** Paying sales tax was a button on Tax Reports, the income tax worksheet, and a state that lets a seller keep part of the tax for filing on time had no place for it: the payment was the amount sent, and the part kept stayed in Sales Tax Payable until a journal entry cleared it. **Accounting → Sales Tax** now shows what Sales Tax Payable owes, **Pay Sales Tax**, the Sales Tax report, and every payment made, with what was sent and what was kept. Pay Sales Tax has two new boxes, **Collection allowance** and the income account it goes to: the payment clears the amount sent plus the allowance from Sales Tax Payable, pays the amount sent from the bank, and books the allowance as income, in one entry. The amount fills itself in as the balance less the allowance until you type over it. The Sales Tax report, its PDF and its CSV show the allowance kept on a line of its own when there is one, and "Paid this period" is what was sent. Books Check counts the allowance kept with the tax paid, so its sales tax row still agrees with Sales Tax Payable. A payment with no allowance posts as it always has. The button stays on Tax Reports too.

**Onboarding opens on the employees who still have steps to do (#1828, @jeremyrnelson).** The Onboarding list showed every employee, finished or not, active or not, so the people who needed attention were mixed in with everyone hired years ago. It now opens on **Not finished**: active employees with a step still open. **Show** changes it to Finished, Inactive employees or All employees, and the list sorts by any column like the other lists.

**The item form says what each Type means (#1832, @jeremyrnelson).** Service, Labor, Product and Material were four choices with no word on the difference. The Type field has a hint: what each is for, that a product or a material can track inventory, that a product or a service can be a discount item, and that the type shows on the item reports and exports while the accounts stay yours to choose.

**A purchase order can fill an invoice older than the newest 500 (#1848, @jeremyrnelson).** The order form's **Fills invoice** list held the newest 500 invoices and no others, so in a company with more than that an older invoice could not be chosen. The same was true of **Link a PO…** on an invoice (the newest 500 purchase orders) and of **Bill or expense** on the fixed asset form (the newest 100 of each). When one of these lists is cut off, a box over it now finds the rest: type part of a number, or of the customer's, vendor's or payee's name, and the list shows what matched. Cleared, the list is as it opened, and what was chosen stays chosen. A company whose lists fit sees no change. For programs using the API, `GET /api/invoices`, `/api/purchase-orders` and `/api/bills` take `search` (a number, or the customer's or vendor's name).

**Form 1099-MISC and Form 1096 (1099-MISC), with a box chosen per vendor (#1833, @joshidell).** A vendor marked as a 1099 vendor of type MISC now has a **1099-MISC Box** on the vendor form (Box 1, Rents, by default), and Tax Forms generates the 1099-MISC for that vendor and the 1096 transmittal for the year. The 1099 Summary names the box on each MISC row, and a vendor is reportable only at or over the IRS threshold for that box.

**The 1099-NEC names Box 1a for 2026.** The IRS's December 2026 revision of Form 1099-NEC, the one used for 2026 payments, reports nonemployee compensation in Box 1a; Box 1 is now split into 1a, 1b (cash tips), 1c (the tipped occupation code) and 1d (overtime). The 1099-NEC SlowBooks Pro prints for 2026 and later says Box 1a, and a 2025 form still says Box 1. SlowBooks Pro does not track a vendor's tips or overtime, so boxes 1b to 1d are yours to fill in where they apply.

**A form can be moved, resized and made as large as the window (#1835, @draats).** Every form, document and report opened in the middle of the window at a fixed width: the list behind it could not be read without closing it, and a long invoice scrolled in a small box on a large screen. Drag the title bar to move it aside, drag an edge or a corner to resize it, and press **Fill window** beside the × (or double-click the title bar) to make it as large as the window; **Smaller window** puts it back to the size and place it had. From the keyboard, Tab to the move button in the title bar: the arrow keys move it, Shift and an arrow key resize it, and Home puts it back. The next one opens at its usual size and place. A report's own **Fill window** button is the same control, and is still the only one this computer remembers. In a very small window forms stay as they were, and nothing printed changes.

**On a Mac, Tab stays on Setup, sign-in and What's New (#1736).** With Keyboard navigation off, as macOS ships, Tab passes over buttons and links, and it could leave first-run Setup or the What's New screen for the search box they cover: Shift+Tab from **Your name** went there, and what was typed next went into it. Focus that lands on something these screens cover now goes back to the screen, to the next control along, so its buttons are reached too. Tab in the sign-in screen also walks its fields in order when a form is open underneath; it used to go back to the first one each time.

**Preview a bill’s attachments (#1565).** Open a PDF or image beside its record. Adjust the width or open the file in a new tab. Escape returns to the filename. Other file types still download. In the desktop app an image opens beside the record, and a PDF opens in its own window, as before.

**API packs: the operations one kind of outside service needs, listed together (#1792).** A program that prepares taxes or runs payroll from outside the app had the whole API to read through, more than a thousand operations, to find the seventy it needs. `docs/api-packs.md` now lists them by job, in the order the job uses them. The first two packs are **Tax preparation** (the year's statements, tax lines, tax forms, fixed assets, and posting adjusting entries: 73 operations, 2 of them writes) and **Payroll servicer** (employees, earnings and benefits, hours, pay runs, what is owed, and the quarter's and the year's forms: 77 operations). Each pack names the narrowest API token that reaches all of it, an Accountant token with Can read tax forms and a Bookkeeper token with Can run payroll, and says what it leaves out. No pack holds a full Social Security number, the direct deposit bank file, a restore, or anything that deletes. The tokens you have now reach what they did.

**An API token can be limited to a pack (#1792).** A token for a tax preparer's program had to be an Accountant token, which reads all the books: invoices, bills, customers and vendors as well as the year's figures. **Settings → Users and security → API Tokens** now has **Limit to**: choose Tax preparation, Payroll servicer or Receipt capture, and the token may use that pack's operations and nothing else. The form shows what the pack can read and change and what it leaves out, and sets the role and the permissions, which are the pack's own. A call outside the pack is refused with a message that names the pack. The list shows the pack on each token that has one, and `GET /api/whoami` tells the program. The pack is chosen when the token is made and can't be changed later: revoke the token and make a new one. Through the API, `POST /api/tokens` takes `pack`, and `GET /api/packs` lists the packs. A token with no pack works as before.

**A developer sandbox (#1792, @mseanbonner).** A program that fills in tax forms, runs payroll or posts receipts had no safe books to be tested on that held the cases it must get right. **Companies → Make a developer sandbox** now makes a separate, made-up company with a finished 2026: employees over the Social Security and FUTA wage bases, hired and gone mid-year and paid in two states, vendors just under and just over the 1099 threshold, paid partly by card or sharing a tax ID, rental properties as classes, and a year's depreciation. **Reset sandbox** puts it back to its starting state and refuses every other company (a sandbox encrypted since it was made is refused too, in a sentence that says so), and a line at the top of each page says the books are made up. `docs/sandbox.md` lists the cases and has the figures a program should arrive at, worked out apart from the app and held against the app's own forms each time the sandbox is built. `POST /api/companies/sandbox` and `POST /api/companies/sandbox/reset` are an administrator's, and no API token may call them. An ordinary company is not changed.

**A Receipt capture API pack (#1829).** A receipt-scanning tool or a local agent that posts scanned receipts had to be given a Bookkeeper token, which can change all the daily books. **Receipt capture** is a third pack: it looks up accounts, classes, jobs, cost codes and vendors, adds a vendor, uploads a receipt image, posts an expense, voids or replaces one, and checks the register for a payment already recorded as a register entry. It is 21 operations, 5 of them writes, and takes a Bookkeeper token with no extra permission. It leaves out deletes, changing or deleting a vendor, imports, bank-feed matching, bills, credit-card charges, refunds and vendor credits, payroll and tax forms. A token limited to this pack reads vendors without their tax IDs.

**A read-only tax preparation pack, and three more reads for tax forms (#1792, @mseanbonner).** A program that fills in tax forms and changes nothing had to take the Tax preparation pack's token, an Accountant's, which can post journal entries. **Read-only tax preparation** is a fourth pack: everything the Tax preparation pack reads and nothing it posts, on a Read-only token with Can read tax forms. Both packs also gain three reads: profit and loss by class (Form 8825, with one class for each rental property), the vendors with their addresses and tax IDs, and what a vendor was paid, to compare with what the 1099 counts. A token already limited to the Tax preparation pack reaches the three as well. Tax preparation is now 79 operations, 2 of them writes; the read-only pack is 77.

**Employee weekly timesheets (#1805).** Off until an administrator ticks **Employee Timesheets** under Settings → Company → Features; employees then see the names of active customers and jobs to pick from. Employees can record daily hours by customer, optional job and service or labor item in their existing self-service portal. Internal work needs no customer. Save a draft, submit a week and see returned reasons; an administrator, and no other role, reviews the submitted week in HR → Time Entries, and approved time feeds the existing payroll and job-cost paths. Paid or job-costed weeks are locked; an approved one that is neither can be returned to the employee to correct, and a draft or returned one nobody will finish can be deleted. The administrator can set a classification, union options and cost code on the time, never its hours. The Hours Report groups time by employee, customer, work type and status and saves CSV. No customer invoices are created.

**The Cash Flow statement lists what moved no cash apart (#1796, @sp7412).** Equipment bought on a loan is one journal entry with no bank account in it, and the statement showed it as money paid out under Investing and money received under Financing. Neither happened. An entry that changes a long-term asset against a loan or equity is now left out of both sections and listed below the statement, under **Noncash investing and financing activities**: "Equipment acquired with Equipment loan". With a down payment, the cash paid stays in Investing and the financed part goes in the note. The sections add up to the change in the bank accounts as before, and a statement with no such entry is unchanged, on screen and in the Financial Statements Pack. `GET /api/reports/cash-flow` answers with `noncash` and `total_noncash`.

**Refund a customer's credit (#1840).** A customer who overpaid, or returned something after paying, holds a credit, and there was no way to record paying it back: a negative payment was refused with advice that led nowhere. A payment with money not applied to an invoice, and a credit memo with a balance, now have **Refund**, and so does each credit on the customer page. It asks for the amount, the date, the bank or credit card account and a check number, and posts one entry: the customer's credit goes down and so does the bank. The customer's balance, A/R Aging and the statement follow, on the statement as a line of its own, and the cash-basis reports take back the income or the sale that was refunded. A refund from a bank account prints as a check. Voiding it gives the credit back. The API has `POST /api/payments/{id}/refund` and `POST /api/credit-memos/{id}/refund`.

**Returned Check (#1841).** When the bank sent back a customer's check, the only advice was to charge the customer again with a new invoice, which counted the sale twice. A payment that reached the bank now has **Returned Check**. It asks for the day the bank took the money back, the bank's fee and its expense account, and a fee to charge the customer. The bank account the payment was deposited to goes down on that day by the payment and by the fee, and the invoices it paid are owed again. The payment and its deposit stay as they were, so a deposit that is already reconciled still agrees with its statement. A fee for the customer is a new invoice. The invoice, the customer's statement and the bank register show the return on its own line, and the cash-basis reports take the income and the sales tax back out on the day of the return. A returned payment can't be applied, refunded, voided or returned again; **Void Return** undoes a return recorded by mistake. A payment still in Undeposited Funds never reached the bank and is voided instead. The API has `POST /api/payments/{id}/return` and `POST /api/payments/{id}/return/void`.

**An item's lines are a report of their own (#1790).** On Sales by Item and Purchases by Item, an item's name opens the documents behind its row. The top bar's Back did nothing over that list, Close left the report along with it, and Back from a document opened from one of its lines returned to the report and not to the lines. The lines now have an address, as the other reports have: Back and a new **Back to Sales by Item** (or **Back to Purchases by Item**) button return to the report with focus on the item's row, Back from a line's document returns to the lines, and the list can be reloaded and has **Fill window**. `GET /api/reports/sales-by-item/lines` and `GET /api/reports/purchases-by-item/lines` also answer with `item_name`, the row's name as its report shows it.

**Back works over a reconciliation opened from Reconciliation Reports (#1790).** Reports → Reconciliation Reports → View opened the reconciliation's report, and the top bar's Back did nothing while it was open; only Close left it. The report now has an address of its own, as the other reports have: Back returns to the list with focus on the row's View, Close does the same, and the list still answers Back after the report has been opened from it. The report can be reloaded or bookmarked, and it has **Fill window**. Opened from a bank account's own Reconciliations list it is a dialog over that page, as before.

**Form 941 lists the quarter's tax by month (#1753).** A monthly schedule depositor enters the tax liability for each month of the quarter on line 16, by the date wages were paid, and had to add it up by hand. The 941 PDF now lists the three months under line 12: federal income tax withheld and both shares of Social Security and Medicare. An opening balance is kept by quarter and has no month, so its tax is on a line of its own, and the three months and it add up to line 12. `GET /api/tax-forms/941` adds `month_liability` and `opening_liability`. Form history's Check still matches a 941 generated before this, and says the lines are new. No tax figure changes. Schedule B is still not produced.

**LedgerSync bank feed.** LedgerSync is a bank-data service, and a customer's bank accounts there can now feed SlowBooks Pro. Copy the one-time setup token from LedgerSync, paste it in **Settings → Connections → Bank Feeds**, and choose the bank account each checking or savings account imports into. **Sync LedgerSync**, on Bank Accounts, brings posted deposits and withdrawals into **To review**: a second sync skips what is already imported, and a paid check brings its number, so it finds the check written in the books. When a bank needs a new sign-in, a line on the feed says so; that is done at LedgerSync. SlowBooks Pro reads LedgerSync directly with a read-only token, stored encrypted, which cannot move money. Each account is listed with its bank under its name, so two accounts called Checking at two banks can be told apart. Credit cards, loans and accounts not in US dollars are listed and not imported in this version. A sync after the first reads what LedgerSync has recorded since, a request a second as LedgerSync asks, and an account removed and added again there does not bring its old transactions in twice. See `docs/setup-ledgersync.md`.

**Bank statements and check images from LedgerSync.** A bank can be shared a second time at LedgerSync for its statements and its images of checks and deposits. Such an account brings no transactions, and used to be listed as not imported. In **Settings → Connections → Bank Feeds** it now asks which bank account its files are for; when an account that imports is at the same bank and ends in the same four digits, that one is suggested, and nothing is chosen until you choose. After the transactions, **Sync LedgerSync** brings each statement PDF and each image once and keeps it in the company file, encrypted. LedgerSync takes one request a second, so a first sync with many files goes on for a while: the Bank Accounts card says how many are in and how many are to come, and a sync that is left carries on at the next one. A line in **To review** or the register that LedgerSync has matched an image to has a **Check image** button, and a deposit with several shows all of them, each with what the bank says of it beside what was read off the image. Images matched to no line are listed on the bank account under **Check images not matched to a line**. The register's **Statements…** lists the statements by date with View and Download, and Reconcile offers **View statement** for the statement of its period. An account that imports also brings its own statements when the bank's feed lists them. These files show full account numbers and signatures: anyone signed in who can read the bank register can open them, and an API token and the AI assistant cannot. They are not in an accountant's copy. Disconnecting keeps the files already brought in. LedgerSync is a paid service billed by LedgerSync. See `docs/setup-ledgersync.md`.

**A bank feed's times are in your own time.** "Last successful sync" on the Mercury and LedgerSync feeds, "Last sync" on SimpleFIN, and Mercury's "Balances updated" and "Last webhook received" showed the moment as the server stores it, in UTC: a sync at 1:20 in the afternoon in Chicago read `2026-12-24 19:20:11+00:00`. They now read as this computer's clock would, "Dec 24, 2026, 1:20 PM". And where a feed lists two accounts with the same name, a screen reader hears each one's **Imports into** box with what tells them apart: the last four digits, the bank, or both.

**An upload sent after the sign-in has ended opens the sign-in box.** Import on Interoperability, a bank file, an attachment, a logo, a backup to restore and the other uploads showed "Not authenticated" in red when the sign-in had ended (after four idle hours, by default) and left the person to work out why. They open the sign-in box now, as every other action does. The upload is not sent again by itself: the page reloads once the person is in.

**Real estate brokerages: deals, agents, commission plans, closings, earnest money and reports.** For #1696. Company Type (Settings → Company Information) has a fourth choice, **Real Estate**, which offers one new area under Features, **Brokerage**, off until it is ticked; no other company type sees any of it. A **deal** is one side of a sale or a lease, on a job of its own, so its income, cost and profit show as any job's do. An **agent** is a vendor with a license, a plan year, a team and a commission plan, so commissions go through Pay Bills and 1099s work as before, and what an agent owes the brokerage (a desk fee, insurance, dues) comes out of the next commission or is billed. A **commission plan** is the brokerage's own, none is supplied: the agent's percent, tiers by the commission brought in during the plan year, a cap on the company's share, and per-deal, franchise and team fees taken before or after the split. The **commission statement** shows every line before anything posts. **Close Deal** posts the commission, each agent's bill and each outside brokerage's, records commission the closing company paid an agent directly without passing it through the bank, and prints a disbursement instruction for the closing company; **Reopen** reverses it all so a deal can be corrected and closed again, with both in the audit log. **Earnest money** is kept on the deal, whoever holds it. Held by a title company, an attorney or the other brokerage, it is a record of who has it and when it was released, and posts nothing. Held by the brokerage, it goes in a bank account marked as a **trust account**: every receipt and payment is on a deal's own ledger, which can't go below zero; it is a liability, not income; bills, checks, payroll, transfers, deposits and journal entries refuse the account; the brokerage's commission moves out of it only once the deal has closed; and corrections are voids. A **three-way reconciliation** puts the bank statement, the books and the deals' ledgers side by side and lists what makes any difference. The **brokerage's own funds**, kept in a trust account for the bank's service charges, have a ledger of their own there and are counted in that reconciliation. Eight **Brokerage reports**, with print, PDF and CSV, cover agent production and cap progress, pending closings, commission by lead source or office, an agent's statement, earnest money by holder, and the trust ledgers. **State trust account rules** start with Illinois, 68 Ill. Adm. Code 1450.750 as amended effective July 7, 2025: due dates and warnings, each with its subsection, for depositing earnest money, giving a receipt for cash, paying it out, moving the commission, sending money to the closing agent, disputes, the brokerage's own funds and the monthly reconciliation; and the escrow journal, the ledgers by deal, the monthly reconciliation statement and the master escrow account log, to print. They remind and never refuse, and the broker remains responsible. A company in another state is told its state's are not added yet, and everything else works the same. Administrators only. Other states' rules and property management are not in it yet.

**A bank file's check number is kept.** An OFX, QFX or Web Connect file says which check a line paid, and the import read the line and dropped the number. It is kept now, so a paid check finds the check written in the books by its number: two checks for the same amount on the same day no longer leave both lines waiting. A bank feed that gives a check number passes it the same way.

**Questions and messages are SlowBooks Pro's own box (#1706).** Most of the app's questions ("Void this bill?", "Delete this account?"), short messages and one-line entries were the web view's own dialogs, which in the desktop app opened under a title such as `127.0.0.1:3001 says` and looked like nothing else in the program. They are now SlowBooks Pro's own box, with the same words and the same OK and Cancel: the keyboard starts on OK, so Enter is OK as before, Escape is Cancel, and the keyboard goes back to where it was. Where the question deletes, voids or removes something, OK is red.

**A list's row buttons are in view at every text size (#1682).** At Text size 150% beside the sidebar, a bank or credit card register's last column (Post on the entry row, Print Check, Edit and Void on the others) was cut off at the right edge, and in the smallest window the desktop app opens so were the buttons of most lists, at any text size. A list too wide for its window now gives way a step at a time: its columns stand closer together (in a register a long word in Payee, Memo or Category breaks, and the entry row's boxes narrow), then a row's buttons go under one **More** button, in the same order, and if that is still not enough the list scrolls sideways while its buttons stay at the right edge. Hide the sidebar or widen the window and the buttons come back. Registers, Journal Entries, Jobs, Invoices, Items, Bills, Expenses, the Chart of Accounts and every other list with row buttons do the same; Job Cost Entries, which has none, only stands its columns closer. A list that fits is drawn as it was, and nothing printed changes. For #1682. DawnofGenX sent the first fix for the cut-off register, a buttons column pinned to the right edge (#1683); that pinning is this fix's last step.

**More on a row that opens on a click opens its menu (#1819).** Where a list is too narrow for its row buttons, they go under **More**. On Jobs, Customers and Vendors a row opens on a single click, and in the smallest window a click, Enter or Space on a row's More opened the job, the customer or the vendor instead of the menu; only the down arrow opened it. More now opens its menu on every list, and a click in the menu is never the row's. An open menu is drawn over everything in the window, so the list it belongs to cannot cut it off: on a Mac at a large text size, a menu that opened upward lost its top items. And the **Actions** heading of a list scrolled sideways is whole, where it read "…ONS" or showed another column's heading.

**The 941 figures carry the company's name, address and EIN (#1753).** `GET /api/tax-forms/941` adds `company`, with `name`, `address`, `city`, `state`, `zip` and `ein` from Settings, as the 941 PDF prints them. A program that fills in the form no longer needs them typed in again. The permission is the one the figures already ask for, and no figure changes.

**Start a recurring invoice from an invoice (#1391, @OnlyGoodGit).** An invoice that should go out again every month had to be typed a second time as a schedule. An invoice's view has **New Recurring Invoice** beside Duplicate. It opens the recurring invoice form with the invoice's customer, lines, terms, sales tax rate, class, job and notes filled in and the start date a month after the invoice's, or today when that is past. Nothing is made until you press Save. A line below zero, such as a discount, is left off and the form names it, since a schedule takes none. Sales receipts, pay application invoices and invoices in another currency don't have the button.

**A customer's account in one list, with the balance after each document (#1391, @OnlyGoodGit).** The customer page showed the ten newest invoices and the ten newest payments in two tables, so finding where an account went wrong meant putting them together by hand. **Account history** on the customer page lists every invoice, sales receipt, payment, credit memo, refund and returned check in date order, with the balance after each, and a row opens its document. The last balance is the one the page shows. A customer with sub-customers billed to it has theirs in the list too, a journal entry on Accounts Receivable that names the customer is a row, and voided documents are left out. `GET /api/customers/{id}/account-history` gives the same rows.

**Costs passed on to a customer print in their own section, by kind (#1206, @izysmith).** A firm that bills its own work beside consultants' fees and expenses had one flat list of lines on the invoice and one markup for everything. **Settings → Sales documents → Cost Categories** now keeps the kinds of cost you pass on. Two are there to start with, Consultant services and Reimbursable expenses; make one active, rename it or add your own. Each has its own markup, on a line of its own or in the rate, and the income account the markup posts to, and says where its costs post: to the item's account as before, back to the account the cost was entered to, so the cost and what the customer pays for it cancel out, or to an income account you choose. An expense account or an item can name the category its costs start in. **Add job costs** groups the costs waiting by category, with a markup for each, and a cost can be moved to another there; a line you type on an item with a category, such as mileage, joins the same section. The invoice prints your own lines first, then each category under its name with its markup and total. An invoice with no line in a category prints and posts exactly as it did, and until a category is active no form asks for one.

**Card charges can be billed to a job's customer (#1206, @izysmith).** Add job costs on an invoice offered a job's billable bill and expense lines, and a cost paid by credit card had to be entered as an expense to be offered. Enter Credit Card Charge now has the same **Billable** box beside the job. A charge ticked there waits under **Add job costs** with the job's other costs, can be billed in part, and comes back when its line is taken off the invoice or the invoice is voided. While it is billed, the charge cannot be voided or changed. It shows on **Unbilled Job Costs**, in Job Profitability's Unbilled column, and on the job page as billed or part billed. Through the API, `POST /api/cc-charges` takes `is_billable`, and the unbilled costs lists give a card charge as `source` `cc_charge`.

**A journal entry opens its next line by itself (#1688, @KeithBerg321).** The form started with two lines, and every one after them needed **+ Add Line**. A journal entry and a memorized journal entry now keep a blank line under the last one: choosing an account, or typing a description or an amount, on the last line opens the next, and Tab goes on to it. An entry opened to edit has one waiting too. Lines left blank are not saved, and **+ Add Line** still adds more.

**A new account from a journal entry's line, and from "+ Add item" (#1687, @KeithBerg321).** An account missing from the chart meant leaving a journal entry unsaved, adding it on the Chart of Accounts, and starting the entry again. Each line of a journal entry and of a memorized journal entry now has the **Add** button that bills and expenses have beside their Account box: name the account, choose its type and what it is a sub-account of, and it is picked on that line and offered on the others, with everything typed so far kept. The form that **+ Add item** opens on an invoice, a bill and every other document has the same button beside its account: an income account on a sale, a cost of goods account on a purchase.

**Find screens and actions in the search box (#1565).** Ctrl+K (⌘K on Mac) now finds screens and common actions as well as records. Records come first. Results follow the company menu and sign-in permissions.

**Two messages say what they mean.** A disposal dated before depreciation already posted was refused with "This asset is depreciated through April 15" when April 15 was the date of the last depreciation entry and the asset was depreciated through April 1. It now says "This asset's last depreciation entry is dated April 15, 2026"; the date it asks for is the same. And a bank file with one line in it reads "1 transaction found" and "Import 1 Transaction".

**Lookups by customer, vendor, job and bill use an index (migration `a7c3e9f1b5d2`).** The database did not index 36 foreign-key columns on the largest tables (`transaction_lines`, `invoice_lines`, `transactions`, `invoices`, `bill_lines`, `payments`, `bills` and `bill_payments`), among them `invoices.customer_id`, `payments.customer_id`, `bill_lines.bill_id` and the job, class and cost code on every line, so a customer's, vendor's or job's records were found by reading the whole table. They are indexed now. On PostgreSQL each is built without blocking writes, in a second or two on a company file of this size; on SQLite the migration adds them in the ordinary way. No figure changes.

**A liability account for each state payroll item (#1731).** Everything a state has withheld or charged besides income tax and unemployment (disability, paid leave, workers' compensation, transit) went to one account, Other payroll deductions payable, with the garnishments, though each is paid to a different agency. Settings → Payroll Accounts now has **State payroll items**: a liability account per item, the employee's part and the employer's together, with the states you pay people in shown first. Left blank, an item posts where it always has, and nothing changes. The payroll tax liability schedule (`GET /api/tax-forms/liability`) lists an item with its own account on a line of its own, with the account's balance; an amount posted before the change stays in the account it is in, is still listed under State Other with that account's balance, and is paid from there. Garnishments and deductions typed on a stub stay where they were.

**Automatic Emails: one page for the emails SlowBooks Pro sends your customers (#1680).** Payment reminders, monthly statements and collection letters were managed in different places, and a monthly statement was turned on one customer at a time. **Settings → Email → Automatic Emails** now lists all three: whether each is on, paused or off and why, when it goes out, how many customers it applies to, when it last ran and, for reminders, when the next run is due. **Pause** stops one kind for the whole company and changes nothing else, so Resume puts everything back as it was. Open a kind to see who gets it, at which address, and why anyone is left out. On the monthly statement's list, tick customers and turn their statement on or off together. The Email Reminders box under Features works as before. Nothing is paused until an administrator pauses it, and only payment reminders go out by themselves: statements and letters still wait for someone to press Send.

**Single sign-on for the server edition.** A single-company HTTPS server can offer [sign-in through OpenID Connect](docs/oidc.md) and map directory groups to SlowBooks Pro roles, alongside sign-in with a password (#1627). It is off until the server's settings turn it on, and the desktop app does not use it. Multi-factor sign-in is the identity provider's job. Turning it on needs the Authlib and joserfc packages, which are already in `requirements.txt`.

**One balance for a customer, wherever you read it (#1843, @jeremyrnelson).** What a customer owes is now worked out in one place, inside the company file, and the customer list, the customer's page, the A/R Aging, the account history and the statement all read it; the same goes for vendors and the A/P Aging. Until now each worked it out its own way, and a row written by another program could leave two of them apart. If a figure stored on an invoice is wrong, the customer's balance no longer is.

- **Import takes Excel, tab-delimited and semicolon files.** The customers, vendors, items, chart of accounts and invoices imports took a comma-separated file only. They now read an Excel workbook (`.xlsx`, its first sheet, values and not formulas), a tab-delimited file and a semicolon-delimited one, with or without Excel's `sep=` first line. A file whose separator cannot be told from its heading row is refused with a sentence saying so, not guessed at, and an old `.xls` workbook is refused with what to save it as. Each import's template can be downloaded as an Excel workbook beside the CSV one (#1860, @draats).
- **On Windows, a right-click in a box you can type in offers spelling suggestions and Cut, Copy and Paste.** The Windows app underlined a misspelled word in red and a right-click on it did nothing. In a box you can type in, the menu now has the spelling suggestions, Add to dictionary, Undo, Redo, Cut, Copy, Paste, Delete and Select all; on selected text elsewhere it has Copy and Select all; anywhere else there is still no menu. Nothing else of the browser's menu is let through, in the main window and in every other one (#1861, @draats).
- **A date can be typed straight through in a report's From and To boxes.** A browser hands over a date after every keystroke, so a To date typed over an old one read as a January date after the first digit, and its year as 0002, 0020 and 0202 on the way to 2027. A report, the Classes list and a job's page took each of those as the date asked for, refused the ones earlier than From and put the old date back under the typing. They wait now for the year's last digit, for Enter or for the box to be left. A date picked from the calendar is taken at once, as before (#1866, @elainemakres).
- **A report of one day has one date box.** Books Check, the Balance Sheet, the agings and the other reports that read a single day showed **From** and **To** under Custom Date, and only To was read: nothing said the From date did nothing. They show one box now, **As of**. Books Check also says what its date means: each row compares two figures as they stood at the end of that day, on the accrual basis except the row about the cash basis (#1882, @jeremyrnelson).
- **A journal entry on Accounts Receivable that names a customer is on their statement.** It was in the balance on their page and in the A/R Aging, and missing from the statement they were sent. It has a row of its own, "Journal Entry", with its reference and "adjustment to the account" (your own description of the entry stays off what the customer reads), and the summary has a **Total Adjustments** line. A statement with no such entry prints as it did.
- **A document dated after today is said, not left to puzzle over.** The balance on a customer's or a vendor's page counts every document; the agings and a statement count those dated by their day. When the two differ the page says so under the balance: "of which $70.00 is dated after today".
- **A statement as of an earlier day leaves out a late fee added since**, as the A/R Aging for that day always has.
- **An invoice or a bill paid more than it comes to** shows the difference as a credit in the balance and the agings. It was left out of both.
- **A foreign-currency balance** converts each payment at the invoice's own rate, as its entry did, so the page and the aging can move by a cent to meet the ledger and the statement.

**Books Check looks at every stored figure (#1843, @jeremyrnelson).** Eight rows join it, each naming the documents that differ: every invoice's and every bill's balance against the payments and credits applied to it, so two that are off by the same amount in opposite directions no longer pass; what is left of every credit memo and vendor credit; every customer's statement against their balance, and every vendor's balance against the A/P Aging; every account's balance against its entries; every item's count against its movements; and the cash basis. The printed report has the eight rows too.

**Balances stay right whatever writes to your books (#1843, @jeremyrnelson).** The balance due and amount paid on each invoice and bill, what is left of a credit, each account's balance and the quantity on hand of each item are now kept by the company file itself. When a payment, a credit, a journal line or a stock movement is added, changed or removed, the figures that depend on it follow at once, even when an import, a script or another program made the change, and an invoice or bill turns paid, partly paid or open with them. A balance an older version left wrong is corrected at the update (below). A backup made by this version restores into it as before, and so does one made by 2.29.0 or later. Restoring or opening a backup always uses this version's own rules for these figures, never any the file brings with it.

**Figures an older version left out of step are corrected once, and listed (#1843, @jeremyrnelson).** The first time this version opens your books, or restores a backup an older version made, it checks every stored figure against what it is made of: the amount paid, balance and status of each invoice and bill, what is left of each credit, each account's balance, and the count of each item whose stock is tracked. One that is off is corrected. Nothing in the ledger changes, and neither does any payment, credit or stock movement, in a closed period or an open one. If anything was corrected, an administrator is told once when the company opens, and Books Check keeps the list: each document, account and item, what it said and what it says now. Documents stored as paid with no payment or credit on record have a heading of their own, since each now shows what is owed on it; the QuickBooks Online connection that 2.23.2 removed could leave an invoice that way when its payment was not brought over with it. An item's count becomes what its stock movements come to: before 2.27.0 a starting quantity typed on a new item was not recorded as a movement, so such a count goes down, and **Adjust Quantity** enters what is really on the shelf. Each correction is in the audit log too, as made by the update. Books with nothing out of step see no message.

**Turning on inventory tracking starts from the item's stock movements (#1843).** An item made without tracking could carry a quantity someone typed, with no stock movement behind it; turning tracking on kept that figure, and Books Check then named the item. The quantity on hand now starts at what the item's movements come to, which is zero for an item that never had one, and nothing is posted. Stock that is really on the shelf is entered with Adjust Quantity.

**Cash and accrual are two views of the same entries (#1843, @jeremyrnelson).** A payment used to store a second set of lines saying what it counted for on the cash basis, and an edit, a void, an import and every start had to keep them in step with the invoice. Nothing is stored now: a cash-basis report works its figures out from your invoices, bills and payments when you open it, so a change to a paid invoice shows at once, and there is no second set to go wrong. A period on or before your closing date keeps the cash-basis figures it had when it was closed, whatever is changed later. In an open period a few figures may move by a cent, where a payment had been voided or changed out of order. Books Check lists the entries that read differently from what an earlier version stored, and how many are held as filed. A journal entry you made for the cash basis only counts as you entered it. On a very large company, a cash-basis report takes a few seconds the first time.

**Closing a period says what it leaves on the cash basis (#1843).** On cash-basis reports, money received from a customer and not yet applied to an invoice is income of the period it is dated in (Unapplied Cash Payment Income), and money paid to a vendor and not applied to a bill is expense of it (Unapplied Cash Bill Payment Expense). A closed period keeps the figures it was closed with, so that money stays in the period even if it is applied to an invoice or a bill later. Saving a later closing date in Settings now says so first when there is any: it gives the amount on each side dated on or before the new date and asks before it closes the books. Books with nothing unapplied, and a date that closes nothing new, save as before. Through the API, `GET /api/settings/closing-date/unapplied?through=` answers the same question.

**A cash-basis report on a large company says it is working (#1843).** The cash basis is worked out from the accrual entries each time the books change, so on a very large company the first cash-basis report after a change can take a few seconds. A report still working after a moment now reads "Working out the cash basis. On a large company the first report after a change can take a few seconds." in place of "Loading report...". A report that answers at once, and one on the accrual basis, say nothing.

**Start-up jobs no longer fail in silence (#1843, @jeremyrnelson).** Each thing SlowBooks Pro brings up to date when it starts (account balances, closed periods on the cash basis and the rest) now runs on its own, and one that fails is named in the log while the others go on. On Server Edition, every company the server opens gets them, not only the one it was started for.

**The AI assistant's profit and loss is for the period you ask about (#1843, @jeremyrnelson).** Its profit and loss and balance sheet added up every account's balance for all time, whatever the question. They are now the Profit & Loss and Balance Sheet reports' own totals, for the dates asked, on your company's basis; the P&L analysis on the Analytics page follows the page's period.

**"Last used" and "Last login" on a PostgreSQL server outside UTC.** Where the database server's time zone is not UTC, an API token's last-used time was stored in the server's local time and read back as UTC, so it showed hours off and was written again on every request the token made, not once every few minutes. A user's "Last login", and the day a token or a user was made, read hours off the same way. All of them are stored the same way everywhere now; times stored before the update stay as they were. Company files, and servers in UTC, which is how the Docker setup runs, were not affected, and nothing printed changes.

**A payment applied to a journal line (#1288, @yisraelk).** A customer can owe you money that is not on an invoice: a journal entry on Accounts Receivable in their name, such as an opening balance. When $100.00 came in for an $80.00 invoice and $20.00 of such an entry, only the $80.00 could be recorded as applied, and the $20.00 was offered again as a credit. A payment can now be applied to the journal line as well, and a bill payment to one on Accounts Payable that names the vendor. The credit left, the balance, both agings, the statement, the cash basis and Books Check all count it once, and voiding the payment, or recording that the bank returned the check, opens the invoice and the entry again for what each was paid.

- **Where it is.** Through the API, for a program or an importer that has those rows: `ledger_applications` when a payment or a bill payment is recorded, and on Apply for a payment already there. The payment's page, the statement and a bill payment's check stub name the journal entry; choosing one on Receive Payment or Pay Bills is not there yet.
- **The entry stays while a payment is on it.** Voiding it, or changing the amount, account or name the payment settled, is refused until the payment is voided. Its other lines can be edited.
- **Not for a payment in a foreign currency**, nor for an entry whose income or cost counts on one accounting basis only. Each is refused with the reason.

**A draft invoice stays out of the books until you post it.** Every invoice was posted the moment it was saved, and Draft only meant it had not been marked sent. **Save As Draft**, beside the ordinary save, now keeps an invoice out of everything: receivables, income, sales tax, stock, job costs, the customer's balance and statements, aging, reminders and every report. You can change it as often as you like or delete it; it prints marked DRAFT, and it cannot be paid, credited or emailed yet. **Post Invoice** on its page posts it, on its own date, exactly as an ordinary save would. The ordinary save works as before. An AI assistant connected to your books is told the same: an invoice it makes is in the books unless it asks for a draft.

**Invoices that read "Draft" now read "Open".** Those invoices were always in your books, and they stay there: nothing moves, and no balance, report or closed period changes. Open means posted and not marked sent, and Mark Sent works on it as it did. The same goes for the drafts in a backup from an earlier version when you restore it. For API users: a new invoice answers `status: "open"` where it answered `"draft"`; send `status: "draft"` to save one without posting, `POST /api/invoices/{id}/post` to post it, and `DELETE /api/invoices/{id}` to delete it. An invoice list filtered by `status=draft` now finds only true drafts.

**Send an invoice through Stripe Invoicing, with Stripe Tax working out the sales tax (#1692).** An invoice written in SlowBooks Pro can now be sent by your own Stripe account as Stripe's invoice, with the sales tax worked out by Stripe Tax from each item's tax code and the customer's address. What Stripe finalized is what the books record: its tax and its total, with no rate of yours on top. If Stripe's total before tax is not the invoice's, the difference is shown and nothing is posted. Payments and their fees, partial payments, refunds, credit notes, voids and uncollectible invoices at Stripe are read back every hour while the app is open, or at once with **Check Stripe**. A refund takes its share of the sales tax back, as Stripe Tax does. The tax goes to Sales Tax Payable and is on the Sales Tax Report marked **Stripe Tax**. A sent invoice can't be edited; voiding it here voids it at Stripe too. It is beside the Pay Online link, not in place of it, and is off until you turn it on under **Settings → Connections → Online Payments** with a restricted key of its own. It was run against Stripe's test mode; try it with a test key in a developer sandbox company first. Disputes, and what Stripe charges for Invoicing and Tax themselves, are not recorded. A company that does not turn it on sees no change. Guide: [docs/stripe-invoicing.md](docs/stripe-invoicing.md).

**What a bank feed, a payment link and a log file keep to themselves.** A review of where details from Stripe and from a bank feed can be read, beyond the pages meant to show them, found no key or password given out. It did find details that reached further than they should, and they no longer do.

- **A bank feed's list of accounts.** The accounts a feed last saw at your bank (their names, last four digits and balances) are kept for the feed's own page. They also went out with the company's settings, which every sign-in and API token can read, into the audit log each time a balance changed, and into an accountant's copy. They are left out of all three now. The audit log still records that the list changed, and rows written by earlier versions read the same way. An account or card number inside an account's name, from any of the three feeds, is cut to its last four digits.
- **The address of a payment page.** Whoever holds the address of a customer's payment page can pay that invoice, so a read-only or accountant sign-in is not given it. It still reached them inside each invoice's details, and the address of Stripe's page for an invoice sent through Stripe Invoicing was kept in the audit log. Neither happens now, an accountant's copy carries neither address, and the Accountant's Package made by a read-only sign-in no longer includes the audit log, which that sign-in cannot open in the app either.
- **Log files and support requests.** Stripe's message about a key it refuses repeats part of that key, and the message went into the log, whose last lines are part of a support request. Stripe's errors are now recorded in SlowBooks Pro's own words, a support request leaves out anything shaped like a key, a token or a password inside an address, the log no longer records the address of a payment page, an employee's portal or a print page, and a database error is recorded without the values of the statement that failed.
- **The Publishable Key box** under Online Payments is shown as typed, so it now refuses a secret key entered there by mistake.
- **A refused request** to a page that takes a password, a key or a token no longer repeats what it was sent.
- **Printed documents** are drawn without the saved keys and passwords, as emails already were.
- **A checkout or a payment check that Stripe refuses** is answered with a sentence saying so, and a send through Stripe Invoicing that meets a database error part-way ends as "not known yet", to carry on from, where each was an error before.
- **For a program using the API.** `payment_token` on an invoice is empty for a read-only or accountant token. `GET /api/settings` no longer lists a bank feed's stored accounts, account matches and sync marks; the feed's own status address has them.

**Windows: the PDF libraries come from MSYS2's UCRT64 set.** The Windows app takes Pango and the libraries under it from MSYS2, which removed Pango from its older MINGW64 set on 2026-12-27, so the build could no longer be made. They now come from the UCRT64 set, built on the same C runtime as the Python the app runs on. GLib stays at 2.90.2. Nothing changes in how a PDF is made or printed.

### v2.33.6 — An expense entered for a 1099 vendor counts on the 1099

**An expense entered for a 1099 vendor counts on the 1099 (#1814, @mseanbonner).** The 1099-NEC, the 1096 and the 1099 Summary added up a vendor's bill payments and register entries, and left out what was entered with Enter Expense. So a contractor paid $2,600 from Checking that way showed $0 and got no form. An expense now counts by its expense and cost-of-goods lines, as a register entry does, unless it was paid from a credit card account, which the card processor reports on a 1099-K. A voided one is left out. **Before you file for 2026**, look at the 1099 Summary again if you enter 1099 vendors' payments with Enter Expense; if you filed an earlier year from these forms, ask your accountant whether a correction is needed.

### v2.33.5 — Bank imports that keep every line, a 1099 Summary that matches the form, depreciation that adds up however often it is run, and 2027 payroll tables for Minnesota, Vermont and Virginia

**A second payment the bank lists separately is not skipped as a duplicate (#1794, @sp7412).** A bank file or feed gives every line an id. When a later file held a line with a new id but the same date, amount and description as a line already imported (a second $100 at the same shop on the same day), the import counted it as a duplicate and left it out. Two lines from the same kind of source with different ids are now two lines, and so are two lines with different check numbers. The same month imported again in another format (a CSV and then an OFX file) is still recognised line by line and skipped.

**A payment nobody has recorded stays in To review (#1795, @sp7412).** A new statement line was set aside as already in the books when another line of the same date and amount was matched, even when the two had different ids, payees and check numbers. It was not lost (Show excluded listed it, with Restore), but it left the review list without being recorded. A line is now set aside only when the matched line could be the same line.

**A check is not cleared for another check's statement line (#1797, @sp7412).** When a statement line carried a check number and no entry in the books had that number, the match fell back to the amount and the date, and cleared a check with a different number if it was the only one of that amount nearby. An entry that carries a different check number is now passed over, and the line waits in To review, where it can still be matched by hand. An entry with no number, or with a reference that is not a number, matches on the amount and the date as before, and a number written with leading zeros (0001052) is read as the same check.

**The 1099 Summary and the 1099-NEC show the same total (#1801, @sp7412).** The summary added up what each bill payment was applied to bills, and the form adds up the payments. So a $3,000 payment with $1,000 on a bill and $2,000 left as a prepayment showed $1,000 on the summary and $3,000 on the form, and the two could disagree about whether the vendor gets a 1099. A 1099 reports what was paid to the vendor in the year, applied to a bill or not, so the form was right. The summary now reads the form's own total, from the same code. Payments made from a card and voided payments are left out of both, as before.

**Depreciation adds up the same however often it is run (#1802, @sp7412).** A run posts the whole months since the last one, and then set the asset's date to the day of the run, so the days past the last whole month were dropped. An asset bought January 1 and run on February 28 and again on April 15 had two months posted; run once on April 15, it had three. The asset's date now moves on by the months posted, so running monthly, quarterly or once a year gives the same total. The run's journal entry is still dated the day of the run. An asset that lost a month this way before the update still depreciates in full, and reaches the end that much later.

**A fixed asset can't be disposed of before it was bought, or before depreciation already posted (#1803, @sp7412).** A disposal dated before the purchase date was accepted, and so was one dated before depreciation already posted, which reversed depreciation from after the day of the sale and worked the gain or loss from it. Both are refused now, with the date in the way: "This asset is depreciated through November 1, 2026. Use that date or a later one." Nothing is posted and the asset stays registered.

**An inactive item's stock stays in the inventory valuation (#1804, @sp7412).** Making an item inactive posts nothing and leaves its quantity and cost alone, so the ledger still holds what the stock is worth. The valuation counted active items only, so the value dropped out of its total and Books Check showed inventory out of step with the ledger. An inactive item with stock on hand is valued with the rest now. It is still left off the low stock list.

**2027 payroll tables for Minnesota, Vermont and Virginia (#1392).** All three states have now published everything their 2027 tables need, so a pay run dated in 2027 figures them with 2027's tables and no longer stops to ask. Minnesota: the 2027 booklet's formula ($5,500 an allowance and the 2027 chart), Paid Leave at 0.88%, and the unemployment wage base, $46,000. Vermont: GB-1210-2027 ($5,600 an allowance and the 2027 brackets), the Child Care Contribution at 0.44%, and the unemployment wage base, $16,100. Virginia: the 2027 withholding formula, with $9,200 taken off in place of $8,750, and the unemployment wage base, $8,000. Twelve states still wait on a published figure; `docs/state-withholding.md` says what each one waits for.

### v2.33.4 — Card-paid bills left off the 1099, line 1 of Form 941, a report that fills the window, and tax forms for an API token

**A report's window can fill the app window (#1785).** A report opened in a small window in the middle of the screen, 700 pixels wide at most, and nothing made it bigger: on a laptop a Cash Flow statement or a Statement of Activities was read by scrolling inside it, with unused room on every side. Every report now has **Fill window** among its buttons at the bottom, beside Refresh where the report has one, which makes it as wide as the window and as tall as the room below the top bar, and **Smaller window** puts it back. The choice is kept on this computer, so the next report opens the same way. A short report is still only as tall as it is, the buttons at the bottom stay in view while a long one scrolls, and it holds at every Text size. Printing and PDFs do not change.

**A bill paid from a credit card is not counted on the 1099-NEC (#1756, @mseanbonner).** The IRS has the card processor report card payments, on a 1099-K, and a register entry on a card was already left out. A bill paid from a credit card account was added to the vendor's 1099-NEC, the 1096 and the 1099 Summary, so a vendor could be over the threshold for payments that belong on neither. It is left out of all three now, whatever the payment's Method says: the Pay From account decides, and one left blank is Checking and counts. A vendor's Payment history still lists and totals card payments. When a year's only 1099-NEC vendors were paid by card, the Tax Forms picker says none has payments to report and that card payments are left off, where it said none was paid. **Before you file for 2026**, look at the 1099 Summary again if you pay bills by card; if you filed an earlier year from these forms with card payments on them, ask your accountant whether a correction is needed.

**Line 1 of Form 941 counts the pay period that includes the 12th (#1752, @mseanbonner).** Line 1 printed everyone paid at any time in the quarter. The form asks for the employees on the payroll for the pay period that includes March 12, June 12, September 12 or December 12, so the count was too high in a quarter when someone left before that period or started after it. The PDF now prints that count. The pay period decides, not the pay date: a period that includes the 12th and is paid in the next quarter is counted. An opening balance has no pay periods, so when the quarter has one, a note beside line 1 says how many of its employees are not counted. `GET /api/tax-forms/941` adds `line_1_employees` and `line_1_opening_employees`; `num_employees` is still everyone paid in the quarter. Form history's Check still matches a 941 generated before this, and gives both counts when they differ. No tax figure changes.

**Oregon's 2027 payroll tables.** For #1392. The Department of Revenue published the Oregon Withholding Tax Formulas effective January 1, 2027 (150-206-436, Rev. 12-09-26): standard deductions of $3,000 and $6,000, a $272 personal exemption credit, up to $9,000 of federal tax subtracted (phased out in steps of $1,800), and new rate formulas. With the unemployment wage base ($58,600) and Paid Leave Oregon (1% of wages to $192,300) already published, Oregon's 2027 tables are complete, and a 2027 Oregon pay run is figured with them with no choice to make. 36 of the 51 jurisdictions now have 2027 tables. Hawaii's 2027 unemployment wage base ($67,200) is recorded and used when a 2027 Hawaii run is figured with its 2026 tables.

**An API token can read the tax forms without running payroll (#1755, @mseanbonner).** A program that only fills in tax forms needed a bookkeeper token with **Can run payroll**, which also makes and voids pay runs and edits employees. Settings → API Tokens has a new box, **Can read tax forms**, for a token of any role, read-only included. It reads `/api/tax-forms` (941, 940, W-2 and W-3, state unemployment, tax liability, 1099-NEC and 1096) and the local tax report with its CSV, and nothing else: no write, no pay runs, no employee records. A W-2 shows an employee's name, address, pay for the year and the last four of the Social Security number, so the box is off until an administrator ticks it, on tokens you already have too. Full Social Security numbers stay refused to every token. Migration `d94b7c2e1755`.

**Rhode Island's 2027 unemployment wage base and TDI rate.** For #1392. The Department of Labor and Training published them on December 21, 2026: the unemployment wage base is $32,000 ($33,500 for employers at the highest tax rate), and Temporary Disability Insurance is 1.2% of the first $100,000, up from 1.1%. The state's 2027 withholding booklet is not out yet, so a pay run dated in 2027 for Rhode Island still asks before it is figured with the 2026 tables. When you choose that, the run now takes TDI at 1.2% and unemployment on the first $32,000; income tax withholding stays as in the 2026 tables. An employer at the highest tax rate has the higher wage base, which SlowBooks Pro does not apply.

**A 2027 pay run figured with a state's 2026 tables uses the 2027 figures that state has published.** For #1392. Where a state's 2027 tables are not complete, a 2027 pay run still asks before it uses the 2026 ones. The 2027 figures the state has already published now replace the matching 2026 figures on that run: the unemployment wage base in Delaware ($16,500), Hawaii ($67,200), North Dakota ($47,800) and Vermont ($16,100), Hawaii's Temporary Disability Insurance weekly wage base ($1,564.18), Minnesota's 2027 withholding formula ($5,500 per allowance and the 2027 chart for single and married employees) and Mississippi's income tax rate over $10,000 (3.75%). The figures published for Georgia, Louisiana, Massachusetts and Virginia are the same as in 2026, as is Maryland's unemployment wage base. Maryland's family and medical leave (FAMLI) contributions start on January 1, 2027, and are figured: 0.45% from the employee and 0.45% from the employer, on wages up to the Social Security wage base (an employer with fewer than 15 employees owes no employer share). The question on the pay run form says the published figures are used and what the run leaves out (Rhode Island's higher wage base for employers at the highest tax rate), and the run and the audit log name each figure with its value. Pay runs already made are not changed. The State withholding guide lists every figure and whether it is used.

### v2.33.3 — A new company's first hour, W-2 box 12 and wages that are taxed and not paid in cash, Save As on a report, one copy of the app at a time, and an edited payment keeps its bank match

**Save As on a report (#1693, @KeithBerg321).** Save PDF and Save CSV always put a report in Documents/SlowBooks Pro/Reports, so a report meant for a client's folder had to be found and moved. In the desktop app a report's toolbar, and the Financial Statements pack, now have **Save As**: choose PDF or CSV, then the folder and the name in the system's own Save window. The next Save As opens in the folder the last one used, until SlowBooks Pro is closed. Save PDF, Save CSV and Print are unchanged.

**W-2 box 12, the Retirement plan mark in box 13, and a SIMPLE IRA preset (#1728).** A benefit code can carry a W-2 box 12 code for the employee's amounts and one for the employer's (Payroll & HR → Benefits, on the code): D for 401(k) deferrals, S for a SIMPLE IRA, AA for a Roth 401(k), W for an HSA, C for the taxable cost of group-term life over $50,000, DD for the cost of health coverage, and the rest of the list. The W-2 prints the year's total under each code in boxes 12a to 12d, a fifth code on an additional W-2 as the instructions say, and marks **Retirement plan** in box 13 for an employee with a 401(k), 403(b), SEP, SIMPLE or Roth amount (a 457(b) does not mark it). The W-3 has box 12a, deferred compensation. The benefit amounts of an opening balance for the year are counted; an opening with none, for an employee the benefit applies to, is named on the Tax Forms page. **Seed standard codes** has a SIMPLE IRA: before federal income tax, not before Social Security and Medicare, a 3% match, code S. A match is not reported in box 12. On upgrade the standard 401K, ROTH401K, GTL and HSA codes get their box 12 codes, so a W-2 for an earlier year figured again has box 12 as well: Form history's Check says so and that the pay runs behind the form did not change. Some states tax these deferrals (Pennsylvania does): clear **Reduces state wages** on the code there.

**Wages that are taxed and not paid in cash (#1729).** Some of what a company provides is taxable wages though no money goes to the employee: the health premiums an S corporation pays for a more than 2% shareholder, the cost of group-term life insurance over $50,000. An earnings type has **Not paid in cash (added to taxable wages only)**: a line of it on a pay run is added to the wages of each tax ticked on the type, on the paycheck, the W-2 (box 14 under the type's label), the 941 and the 940, and is not in gross or net pay. The tax on it comes out of the rest of the paycheck, and a paycheck that cannot cover it is refused in a sentence. It posts nothing: the cost was booked where the company paid it. The pay stub, the pay run and the Payroll Register show it apart, marked as not paid in cash. An employee has a **More than 2% S corporation shareholder** mark, an earnings type can be kept for those employees, and Earnings Types has **Add 2% Shareholder Health**, which fills the form in: a typed amount, not paid in cash, federal income tax only, box 14 "SCorp MP". States differ on these premiums, so the state and local ticks are the company's to set. **"Employer side is taxable to employee" on a benefit code now does what it says:** the employer's amount on each new paycheck is added to the wages of the taxes ticked beside it (for group-term life: federal, state and local income tax, Social Security and Medicare; not unemployment), with an optional box 14 label. Until now the tick was saved and did nothing, so a company that has it on a code with an employer amount will see tax on that amount from its next pay run: only the taxable cost belongs there, not a whole premium. Pay runs already made are not changed.

**The employee's share of state unemployment is owed with the employer's (#1730).** Alaska, New Jersey and Pennsylvania withhold a share of state unemployment from the employee, and it is paid to the state with the employer's on one return. A pay run credited it to Other payroll deductions payable with the garnishments; it now credits the SUTA payable account, and the payroll tax liability schedule lists it in the state unemployment line. The paycheck and the employer's expense are unchanged, and pay runs already processed are not moved.

**A printed document carries no web address (#1706).** An invoice printed on Windows from Print had the web view's own header and footer around it: the date, "Invoice", and `127.0.0.1:3001/print/` with a long code. No print page has them any more, checks, statements, pay stubs and reports included, and nothing on the printed sheet has moved. A document that does not number its own pages no longer has the web view's page count at the foot.

**Local Taxes, the fee's account box and the Payroll Register: small fixes.** On the Local Taxes list, a jurisdiction whose first rates have not started yet shows them with the date they start, such as 3.40% from Jan 1, 2027, where it showed dashes. In the register dialogs, choosing a line puts the keyboard on the name box, Rates' Close puts it back on the Rates button, and a line's focus ring shows whole. After filling rates from the register, the note says the collector is set on the jurisdiction's Edit form. A name or a code already taken is said on the form, not only in a passing message. Typing "Default" in a fee's Expense account box finds the Default line. On a Mac, the Payroll Register's Total row is no longer half under the scroll bar. The Payroll Register opens on the whole of this year: its range ended today, so a pay run processed ahead of its pay date was not listed until Through was moved.

**A new company can start as a nonprofit or a contractor.** For #1705. New Company did not ask what kind of company it was, so a nonprofit was set up as a business and switched afterwards in Settings. **+ New Company** and the desktop's company picker now have a **Company Type** choice (Business, Nonprofit or Construction; Business unless you change it), and the company is made with the accounts that type has in Settings.

**New Company says "File name" instead of "Database Name".** For #1705. The box now says what it is for: the name of the company's file, made from the company name when left blank. A name typed there on a desktop or on a server that keeps company files used to be ignored; it is now the name the file gets. A second company with the same name as one already on the list is refused, whatever its file is called. The box takes letters, numbers, hyphens and underscores, and the name is saved in lowercase: a capital, which macOS adds to the first letter typed, is no longer refused. A refusal is said on the form as well as in the message that fades. A file name that is taken is refused with what to do about it.

**Setup's Legal entity list has Nonprofit corporation.** For #1705. A nonprofit had no choice of its own on the setup screen or under Settings → Company → Entity type. Choosing it on the setup screen also sets a new company's Company Type to Nonprofit; choosing it in Settings changes the entity type alone. The Tax Reports page then says the company files Form 990.

**The unlock screen names the company as the company list does.** For #1705. A restored copy listed as "Lantern Hill Pottery (2)" opened on "Unlock Lantern Hill Pottery", the original's name. It now says "Unlock Lantern Hill Pottery (2)".

**Each company's Open on the company picker is a button.** For #1705. A company could be opened there only with the mouse: "Open ›" was plain text to a screen reader and the Tab key passed it by. It is now a button named for its company, such as "Open Lantern Hill Pottery", that Enter and Space press. The rows look and click as before.

**The desktop window opens inside the screen, and the first-run buttons stay in view.** For #1704. With Windows display scaling above 100%, the window could open taller than the screen: on a 1920×1080 screen at 125% its bottom edge was below the taskbar, and with it the only button on Setup and on the "What's new" screen after it. The window now opens within the screen's work area at any scaling, on a first run and when it goes back to where it was closed; where the work area is smaller than the window's usual 900×600 minimum, the window is that much smaller. On Windows a first window opens in the middle of the screen. Setup and the "What's new" screen now scroll inside their own box in a short window, with **Set up & continue** and **I understand** always showing below.

**+ New Bank Account says which account the bank details go to.** For #1708. The form opens on a bank account already in your chart, such as Checking, and saving added the bank details to it without saying so; the name typed in **Feed / statement name** was then not shown anywhere once a bank name was typed too. A line under **Ledger account** now says whether the details will be added to an existing account, and which, or a new account will be created. The message after saving names the account, and the account's row on Bank Accounts shows the name you typed beside the bank and the last four digits. What is saved in the books is the same.

**Importing a bank file asks for the account's bank details in plain words.** For #1708. The first **Import file** on an account asked to create "a bank feed (statement identity)". It now says that SlowBooks Pro asks for the account's bank details before the first file goes in and keeps them, so you are asked only once. The form that opens and the import after it are the same.

**Open a backup… starts where the backups are.** For #1708. On the desktop app's first screen the dialog started in Downloads, while the app keeps its own backups in a hidden folder that is hard to browse to. It now starts in that folder once it holds a backup, and in Downloads until then. In Settings → Backups, a line under the buttons says that a backup in the list is restored with **Restore…** beside it, and that **Restore from a file…** is for a backup from somewhere else, such as another computer.

**A new company starts with the automatic backup on.** For #1708. **Automatic backup when the company closes** (Settings → Backups) was off until an administrator found it. A company created from this version on starts with it on and keeps the last 5, whether it is made in the desktop app, under Companies, or by a server's first start; a PostgreSQL server without `pg_dump`, where it cannot work, still starts with it off. A company you already have keeps the setting it has. A backup that cannot be made never holds up closing.

**Save PDF says when the folder is synced to the cloud.** For #1708. Save PDF writes to `Documents\SlowBooks Pro`, and on a Windows PC whose Documents folder is a OneDrive folder the files are copied to OneDrive, which nothing said. The notice after saving still gives the full place with **Show in folder**, and now adds "This folder is synced to the cloud by OneDrive." when it is. An exported file such as a CSV says the same. A long path in that notice no longer breaks the words around it. Where the file goes and its name are unchanged.

**Ordinary events no longer read as errors in `launcher.log`.** For #1712. On Windows the desktop app's log filled with `ConnectionResetError` tracebacks whenever the window dropped a connection, and had a `No response returned` traceback when the app was closed in the middle of a request. Neither is logged as an error now. When a second copy of SlowBooks Pro is started at the same moment and finds the port taken by the first, the log says so in one line instead of a port error. Other errors are logged as before, including a port held by another program. On Windows the log is also opened so that every line goes to its end: the line a second copy writes as it closes was written over by the first copy's next line.

**Import from IIF says what became of every record.** For #1707. For a file Validate counted as 10 accounts, the result said "Accounts 8 imported" and nothing about the two that were already in the chart. Each list's line now accounts for all of its records, such as "8 imported, 2 already here", with any that were skipped or failed counted too and their reasons below; a list that was all here already is shown instead of left out. Over the API the import's answer has the same counts, in `records`. The page's file box is a button the keyboard reaches (Tab, then Enter or Space), and after an import the result takes the keyboard's place.

**After a QuickBooks Online import, the notes say what happened.** For #1707. The result of an import kept the Dry Run's words, so an account the import had just created still read "it will be created as a sub-account of" its parent. The notes now say "will be created" at the Dry Run and "was created" after the import. The other notes do the same: journals and report rows skipped because an earlier import brought them in, customers and vendors created with the open documents, a memo cut to fit, an account that cannot sit under its parent, and the opening journal, which is no longer announced again when an earlier import has posted it. The notes shared with the other Migrate Data sources (Xero, MYOB, Sage 50, Wave, Zoho Books and GnuCash) changed with them.

**Import from Report CSV has a Dry Run.** For #1707. A QuickBooks Desktop report was imported the moment it was uploaded, with no look at it first, unlike the other imports on the page. It now takes two steps, as Migrate Data does: **Dry Run** reads the file and shows what would come in and any problems, and writes nothing; **Import** then brings in that same file. Choosing another file or changing a box asks for a new Dry Run. A Transaction Detail by Account file with problems lists them at the Dry Run, to be answered as before. Over the API, `dry_run=true` on `/api/csv/import/qb-report` does the same; without it the report is imported, as it always was. After Import is pressed from the keyboard, the result takes the keyboard's place.

**One copy of SlowBooks Pro at a time.** For #1712. Nothing stopped the desktop app from being started twice. Two copies started close together could both open, with the second window running on the first one's server: it could show a different company than the one picked, and it stopped working when the first window closed. Now a second copy started while SlowBooks Pro is open says that it is already running, and closes. The same message appears while a copy just closed is still saving its backup; a moment later SlowBooks Pro opens as usual. A copy started with a different data folder is separate and still opens; to open a company in it while the first copy has one open, start it with a port of its own (`--port`). A company made on the first screen is on its list at once, also when the open that follows cannot go on. The app also no longer mistakes another SlowBooks Pro server on the same port for its own, such as one started by another person signed in to the same computer: it says SlowBooks Pro is already running instead. Closing the main window now closes the app's other windows with it (a saved PDF, a W-2, a pay stub, a printed page): one left open kept the app running with no window to come back to, and the next start then said it was already running. Where the older already-running sentence tells you to end the SlowBooksPro process by hand, it names Activity Monitor on a Mac (it said Task Manager everywhere).

**Editing a payment keeps its bank line matched.** For #1709. Opening a payment received from a bank line and saving it again (Void and Replace) sent the bank line back to To review, where it could be added a second time and count the money twice. The bank line now stays matched, to the replacement payment, with or without a processing fee. The same goes for an expense, a card charge, a transfer and a bill payment. If the edit changes the amount that reached the bank or the bank account, the line no longer fits and goes back to To review.

**Editing a payment opens with its own Apply amounts only.** For #1710. The form also filled the Apply boxes of the customer's other open invoices, so saving with nothing changed was refused because the amounts added up to more than the payment. Now only the invoices the payment was applied to are filled in, with any discounts it took, and saving it unchanged works. An edited payment or bill payment also keeps the class it was saved with: the Class box used to follow the invoices or bills applied, as on a new payment, so a class picked by hand could change on a save with nothing else changed.

**The Trial Balance shows one figure for every account.** An income, cost or expense account showed the period's whole debits in one column and its whole credits in the other, where a bank account or any other balance-sheet account already showed its balance in one. So a fee, sale or expense that was voided and entered again (as editing a payment does) was counted in both columns: the account read Debit $22.50 and Credit $15.00 for a $7.50 fee, and both totals were $15.00 too high. Every account now has its net in the Debit or the Credit column, as QuickBooks prints it. No account's net changes, the Profit & Loss and Balance Sheet are untouched and the report still foots; the two column totals are lower for a period in which an income or expense account had entries on both sides. With **Hide zero balances**, an income or expense account whose debits and credits offset is now left out, as it is on the Profit & Loss.

**Print all no longer heads its pages "Page 2 of 3".** Print all on the Invoices list headed every page after the first with its place in the whole batch, so the second customer's one-page invoice arrived reading "Page 2 of 3". Pages printed by Print all now carry no page line. An invoice that runs past one page is still headed with its number and "Page 2 of 2" when it is printed on its own.

**The IIF export leaves out voided deposits.** For #1711. A voided deposit was written to the file like a live one, and importing the file brought it in as a live deposit. It is now left out, as voided invoices and payments already were. Voided register entries, card charges and transfers had the same problem and are left out too. The CSV export of deposits leaves them out too.

### v2.33.2 — A card processor's fee on a payment or a deposit, earnings types you set up yourself, and Pennsylvania local taxes from the state's own register

**A card processor's fee can come out of a payment or a deposit (#1689).** A processor used outside SlowBooks Pro deposits an invoice's money less its fee, so a $100 invoice reached the bank as $97 and could only be paid $97. In a bank account's To review, **Match** → **Receive payment…** now takes the **Processing fee taken out**: the payment is the bank line plus the fee, the invoice reads paid in full, the bank keeps the figure on its statement, and the fee is an expense, in Merchant Account Fees unless you choose another account. For a day's card payments that arrived as one deposit, Make Deposits has **Less a fee**, which comes off the deposit's total. The payment's and the deposit's views show the fee, the deposit slip prints it above the net total, and voiding either one takes it back. The IIF import also reads a deposit with a line taken off, which it used to refuse. With no fee entered, everything posts and prints as before. For #1689.

**Earnings types: pay items a company sets up itself.** For #1690. Payroll & HR has an **Earnings Types** page (administrators only) for pay to list on its own: holiday, sick, bereavement or jury-duty pay, a shift differential, a commission. Each type has the name the pay stub prints; how it is figured (hours at the employee's rate, hours at the rate times a multiplier, a flat amount, or an amount typed on the pay run); a tick for each tax it is subject to (federal, state and local income tax, Social Security, Medicare, FUTA and SUTA); its own expense account, or the gross wages account; whether its hours count toward overtime; and an optional W-2 box 14 label. A new pay run takes lines of them for any employee, on top of the regular pay. The paycheck, the year-to-date wage bases, the W-2, the 941, the 940 and the state unemployment report all leave a line out of a tax it is not subject to, the entry debits each line to its account, and the pay stub prints each type on its own line with the year to date. Hours that count toward overtime are added to the employee's own, and the run says when they pass 40 a week; it does not figure the overtime, which is entered on the run as before. A pay stub or W-2 with none of these lines prints exactly as it did. The new **Payroll Register**, opened from the Payroll page, shows processed pay by employee, by pay run and by paycheck for any range of pay dates, on the screen or as a CSV, with a column for each earnings type that was paid. No W-2 box 12 codes yet.

**Local taxes by jurisdiction.** For #1691. Pennsylvania's local earned income tax (Act 32) and Local Services Tax, set up on a new page, Payroll & HR → **Local Taxes**. **A Pennsylvania municipality is found in the state's own register:** on Add Jurisdiction, type a municipality, a county, a school district or a PSD code, choose the line, and its name, code, resident and nonresident rates, Local Services Tax and low-income exemption amount are filled in from the Department of Community and Economic Development's official register for 2027 (all 2,617 PSD codes, rates in effect January 1, 2027), with the collector the register names shown beside them. The form says which register the figures came from and when it was read; every figure can be changed, and new rates for a saved jurisdiction can be filled the same way. A jurisdiction can also be typed in whole: its PSD code, resident and nonresident rates with the date they start, the Local Services Tax for the year, the tax collector and the account it is owed from. Choose on each employee where they live and where they work: a pay run then withholds the higher of the resident rate at home and the nonresident rate at work, and the Local Services Tax in equal shares over the year's pay periods ($10 or less at once), with switches for the low-income exemption (which ends at the jurisdiction's own amount, $12,000 unless its rates say otherwise) and for a tax another employer withholds. Both print on the pay stub with the year to date, post to **Local Income Tax Payable** instead of the other payroll deductions, and fill in the W-2 (Boxes 18 to 20, and Box 14 for the Local Services Tax). A **Quarterly Report** lists the tax by employee and by resident code for each collector, to print or save as a PDF or CSV, and **Make Bill** bills the collector for what is not billed yet. City and county taxes in other states are entered the same way. An employee with no jurisdiction chosen keeps the one Local tax rate (%), and their pay, stubs and W-2 are unchanged.

**Windows: every program file in the app is signed.** SlowBooksPro.exe and the installer were signed, but many of the files inside the app were not, and Windows 11's Smart App Control checks each of them as it loads. On a PC where Smart App Control had switched from evaluating to on, SlowBooks Pro stopped opening with no message (the log read "An Application Control policy has blocked this file"). The Windows build now signs every program file that does not already carry its own publisher's signature, the uninstaller that Setup installs among them, and a build with any left unsigned does not go out. Nothing to do but install this release; no setting in Windows needs changing.

### v2.33.1 — Union payroll, Features switches for Online Payments, Email Reminders and Classes, every record list paged the same way, 2027 payroll tables for three states, and updating from inside the desktop app

**Union Payroll (#1654).** Payroll for union contractors, and for shops that are not union on prevailing-wage jobs. A new switch under Settings → Company → Features, **Union Payroll**, is off until a company turns it on; with it on, Payroll & HR has a Union Payroll page. Enter each local you work under, its classifications (the rows of its wage sheet) and its funds (the columns: who pays each, what it is charged on, which fund office is paid), then the sheet itself, dated, the way the local prints it: classifications down, funds across, wages first. A wage is an amount, a percent of another classification or dollars over another, with an optional shift wage and an apprentice step after a number of hours; a fund rate can have a flat part and be charged at the overtime multiplier for one classification. Each sheet carries its premiums and daily allowances and the union's own options, each off until set. When the next sheet arrives, Copy Forward makes it from the last one with every rate, and the old sheet ends the day before and stays for history. SlowBooks Pro ships no local's rates.

*Employees and time.* The employee form has a Home local, a Union classification, an optional union member number, the hours toward the next apprentice step, and the funds the member chooses. A time entry has a union classification (the employee's own by default, another of the home local's, or one of another local's for work in its area) and a mark for shift or off-hours work, and shows only what the sheet in force that day turns on: an **overtime rule** (hours past a set number in a day, a second number for double time, hours past a set number in a week, Saturdays, and Sundays and holidays, each at 1, 1.5 or 2, with the day the sheet's pay week starts and its holiday dates) splits the entry's hours for you: type the day's hours and the form fills Regular, Overtime and Double-Time; change the split by hand and it is kept. A box marks hours with **deductions only, no employer contributions** (an apprentice school day), and the sheet's **premiums and allowances** are ticked on the entry. An employee with no home local sees a wage determination's classifications only on a job that determination governs, and nothing of the union's on any other job.

*Pay runs.* A pay run pays a union employee's hours from the sheet in force on each entry's date at that classification's wage, overtime 1.5x and double time 2x, not from the employee's pay rate, and the run shows which wage it used; **a sheet that starts at a pay week** takes over with the first pay week on or after its date. The home local's funds are charged from its sheet: on hours worked or paid, a percent of gross or of the straight-time rate, a flat amount per hour or once a month; an employer fund posts as an employer contribution, a member fund is deducted after tax, and a fund taxed as wages (vacation) is added to the taxable pay and then deducted. A **daily minimum** pays a short day up to the minimum at straight time, as its own "Minimum daily hours" line. **A partial hour counted as a full hour** rounds each day's hours up for funds charged on hours. A premium per hour is paid on its hours, overtime weighted, and a daily allowance once for the day, taxable or not as the sheet says, each as its own line on the run and the pay stub. A member-paid fund can be **the member's choice**, taken only for an employee who turned it on. **Apprentice steps advance by hours**: an employee's hours toward the next step grow with each processed pay run, and on reaching the step the employee moves up from the next pay period; the run says who, and a void puts it back. Each stub keeps the hours, base, rate and amounts by fund and classification, and the fund office's remittance bill includes them. A day with no sheet in force is refused in a sentence. A check too short for every member deduction brings the fund lines down to what was actually withheld, and the run and the report show the shortfall. Voiding a run whose fund lines are already on a bill names the bill to void or adjust. A company without the switch, or an employee with no home local, is paid exactly as before.

*Pay stubs.* The pay stub lists the wages by classification, the minimum, premium and allowance lines, and the deductions by fund, beside the company's own benefit codes as before. Union pay stubs list the **employer's fund contributions** in their own section, marked as not part of net pay (a setting on the Union Payroll page, on by default).

*Fund reports and paying the fund office.* The Fund Reports section makes the report each fund office expects every month: pick a local, a fund office and a month, and see it in one general layout: the company, its EIN and its account number with the office, then a row per member and classification with the Social Security number, the union member number, hours worked, hours reported, gross wages and a column per fund, with each fund's rate, who pays it, the totals and the total due. A run counts in the month its pay period ends in, or by pay date if the office counts that way; void runs never count. The printed report keeps every column readable: a local with many funds prints them in further tables that repeat the member and classification, and funds that count hours differently get lettered Hours reported columns with a key. Print it, save it as a PDF, or save the CSV. Make Bill bills the fund office for what is not billed yet, and the same pay shows as billed on Benefits → Remittance, so nothing is billed twice; pay processed before this version, whose remittance bills marked nothing, shows there as it always did, with a note that its billing was not tracked.

*The labor rate sheet.* The Labor Rate Sheet section prints the loaded hourly rate a general contractor asks for, by classification, in straight-time, time-and-a-half and double-time columns. Pick a local or a wage determination and one of its rate sheets (the one in force today by default), the classifications (all active ones with a wage by default) and a setup. Each column lists the base wage; vacation and other funds taxed as wages; a line per employer-paid fund, named as the fund is and charged as a pay run charges an hour of it (per hour worked the same in every column, per hour paid or at the overtime multiplier times the multiplier, a percent of gross on that column's wage, a percent of the straight-time rate the same in every column), with a flat monthly fund named in a note instead; Social Security, Medicare, federal and state unemployment; workers' compensation, on straight-time wages unless you count the overtime premium, with a percent and class code per classification; general liability insurance on wages or on wages and fringes; any lines you add (dollars per hour or a percent, scaled with overtime or not); then the subtotal, overhead, profit and the total. Each line is rounded to the cent, so every printed column adds up as printed. Your figures are saved as named setups, one per general contractor or per year, one the default; every percent is yours to type, and a new setup starts from the tax rates pay runs use. A local with wages and no funds still gives a sheet, and a shop that is not union quotes from a wage determination the same way, the sheet saying it is one. Print gives a portrait document with the company, the local and trade, the sheet's dates, an optional Prepared for and project, and a signature line; Save PDF gives the same page as a file, and Save CSV the same lines as plain numbers.

*Certified payroll and prevailing wage.* A job can be marked "certified payroll required" (project, location, project or contract number, awarding agency or prime contractor, prime or subcontractor, the first payroll's week ending), from the Certified Payroll section or the job's page, and each week makes a **certified payroll report** in the app's own layout: a row per employee, classification and rate paid with each day's straight-time and overtime hours, the rates (a premium named with the wage), fringes per hour (to plans or cash in lieu), the hours paid to reach a daily minimum shown as minimum pay rather than as hours worked on a day, gross on this project, and the pay period's gross for all work, deductions and net; daily allowances are listed under the table, outside the gross on the project, since they are not wages for the prevailing wage rate. Then the **Statement of Compliance** (signer, fringe choice of plans, cash or exceptions, remarks). It reads only processed pay runs; unpaid time on the job is listed and left off, a biweekly period is named on the employee's line, a week with no time is a "no work performed" report, and a week whose figures changed after it was printed says so. Printed landscape with the footer once, saved as a PDF, or saved as CSV. For shops that are not union, a local can be a **Prevailing wage determination**, and a certified job names the one that governs it: an hourly employee with no home local is paid at least the determination's wage for each entry's classification, overtime on that wage only, plus the fringes as taxable **cash in lieu** at straight time for every hour (the federal rule), less a typed plan credit; a higher own rate stands. A union employee on such a job is paid from the home sheet, and the run warns when the determination's wage and fringes come to more than the home sheet's wage and what the employer funds got for those hours. Everyone else is paid exactly as before.

*Social Security numbers.* The fund report and the certified payroll report show the last four on the screen and, by default, on the print, the PDF and the CSV; an administrator signed in can print or save them with full numbers, and each one read is recorded in the audit log, never the number itself; an API token is refused them, grant or not. Migrations `5b8e2d4c7a91`, `d72f2630e918`, `e4b7c2a9d130`, `a8fb9295db45` and `8f3880caf321`.

**An employee's full Social Security number can be kept, encrypted (#1654).** Union fund offices identify a member by the full number and year-end wage forms carry it, so the employee form now takes the full number (nine digits, dashes optional) as well as only the last four. It is encrypted in the company file with the payroll key, as direct-deposit account numbers are, and shows as `•••-••-1234` everywhere. An administrator signed in can press **Show** to see it and **Hide** to mask it again; each Show is written to the audit trail with who, which employee and why, and saving, replacing or clearing the number is recorded as "Social Security number changed" with no value. Numbers the Social Security Administration never issues are refused in a sentence. Other roles, API tokens (with or without "Can run payroll") and the AI assistant never see it; it is never written to a log, and the accountant's copy leaves it out. The union fund report and the certified payroll report print it only through one audited function, for an administrator who asks. Migration `ef0e37ee346e`.

**Activity shows each save as one entry, however long it took.** A record's Activity panel used to tell one save from the next by the clock, so on a slow or busy computer a single save could show as two entries (an edit beside the change you made), and two saves made by the same person within a couple of seconds could show as one. Each save is now marked as it is written, so every save is one entry and two saves are two, whatever the timing. History saved before this version reads exactly as it did.

**Three more Features switches: Online Payments, Email Reminders and Classes (#1648).** Settings → Company → Features has three new boxes, all ticked, so nothing changes until one is unticked. **Online Payments** off hides the Online Payments section of Settings, an invoice's Copy Payment Link button and its No online payment box, and invoice emails stop carrying the Pay Online link, so you never send a link you cannot see you are sending. Each invoice keeps its own choice, the payment provider stays connected, a link already sent still works, and a payment made through it is recorded as before; under the box it says which provider is connected and how many open invoices have a pay link. **Email Reminders** off hides the Collections page, its sidebar entry and Fast Rack button, the Collections section of Settings with the reminder rules, and a customer's Send invoice reminders box, and SlowBooks Pro sends no reminder while it is off. It cannot be turned off while Send reminders automatically is On: the box says so, and setting it Off in the same save is enough. The rules, the reminders already sent and each customer's choice stay as they are. **Classes** off hides the Classes page, its sidebar entry, Fast Rack button and Search results, the Classes section of Settings, the P&L by Class, P&L Unclassified and Reclassify Transactions reports, and every Class field, column and filter on the forms, the register and bank feed, bank rules and the reports, which are now all drawn by one shared set of class pickers. An invoice or bill edited while it is off keeps its class, and a new one is saved with no class, as one left blank always was; the warning about a blank class says nothing while it is off. It cannot be turned off while a class other than Uncategorized is still active, or a bank rule, a line waiting in To Review, a memorized transaction or a recurring invoice names one: the box counts each and says to archive the classes and clear the class on those first. Classes on past transactions stay in the books, exports keep their Class column, and imports go on reading a file's classes, archived ones included. A nonprofit keeps Classes on, since its funds are its classes. Nothing is deleted with any of them, and the API and the AI assistant answer as before.

**A draft bill counts nowhere until it is posted (#1586).** A bill marked draft, which SlowBooks Pro never makes itself but a file carried over from elsewhere can hold, posts nothing to the books, yet several screens counted it as if it did: it was in the vendor's balance on the Vendors list and on Enter Bill, it was billed against its purchase order on the commitment, Commitment Status and the buyout, it was a purchase on Purchases by Item, it raised a missing lien waiver on a pay application, it was in the IIF export of bills, it was a cost waiting to be billed to the customer, the AI assistant listed it among the unpaid bills and added it to the expenses in its tax summary, and it could be paid or have a vendor credit applied to it. Now none of these counts a draft, and paying it, applying a credit to it or billing its cost to a customer is refused with a sentence saying it is a draft and is not posted yet; Pay Bills and Apply Credit never offered one, and still don't. The Bills list and the recent bills beside Enter Bill still show a draft, marked as one, so it is not entered twice. Saving a draft from its Edit form posts it: it becomes an unpaid bill, and only then does it count everywhere, its purchase order lines included.

**Budgets go by fiscal year when the fiscal year starts after January (#1517).** A company on a calendar of months whose fiscal year starts in, say, July entered its budget for January to December, and Budget vs Actual compared January to December, while every report's fiscal year ran July to June. The Budgets page now shows such a company its fiscal year, named as the reports name it (FY2027 for July 2026 to June 2027), with FY2026 and FY2028 on the arrows: twelve months in fiscal order, each headed by its month with its calendar year beneath, and a Total column that keeps up as amounts are typed. Budgets are still kept by calendar month, and nothing already entered moves or changes: each box reads and saves its own month of its own year, so a budget entered by calendar year before simply shows up in the fiscal years its months belong to, and the page says so. Budget vs Actual, its Print and the Budgets sheet's Print go by the same fiscal year, comparing each month's budget with the actuals dated in that month, with the twelve months' total. The API's budget reads take a new `fiscal_year` beside `year`, which still reads a calendar year as before. A company whose fiscal year starts in January sees no change.

**Employee numbers.** An employee can now have your company's own employee number, typed on the employee form beside the name: letters, digits and dashes, up to 20 characters, optional. SlowBooks Pro never makes one up. Each employee's number is different (upper or lower case counts as the same number), and a number already in use is refused with the name of the employee who has it. A Social Security number does not go in this field: nine digits, or a number written 123-45-6789, is refused with a sentence saying so, on the form and over the API. Once any employee has a number, the Employees list shows a sortable Employee no. column; a company that does not use numbers sees the list it always had. The Employees list has a search box (name, email or number), the search box at the top of the window finds an employee by name or number, the employee's details show the number, and Import / Export has Export Employees for administrators. The certified payroll report prints the number under the worker's name; a worker without one prints exactly as before. A change an employee makes in the self-service portal is now logged as "employee: Name, no. 1042 (portal)" when the employee has a number; earlier entries in the audit log keep their words. The opening balance import's template has an Employee number column: a row with a number is matched by it, a row without by the name as before. Pay stubs and union fund reports print as they did.

**CSV Import/Export refuses a file in another layout, and says what it is (#1500).** QuickBooks Online's Account List shares several headings with the chart of accounts import, so the import brought in the one card account whose detail type it knew (renaming the credit card account to it) and reported row errors for the rest, with no word that the file was in a layout it does not read. The chart of accounts import now refuses whole a file whose headings are not its layout, naming the columns it expects; QuickBooks Online's Account List, with or without its title rows, is pointed to Migrate Data → QuickBooks Online export, which reads it. The Customers, Vendors, Items and Invoices imports on the same page look at the heading row first too: the Account List is refused there the same way, and a file whose headings are another import's on the page (a chart of accounts given to Customers or Items, a customer list given to Items or Chart of Accounts) is refused naming the Entity Type to choose. Nothing is imported from a refused file; a customer, vendor, item or invoice file in the import's own layout, extra columns and all, imports as before.

**Budgets: clearing an amount or typing 0 and saving sets that month's budget to nothing (#1515).** On a company with a Months fiscal calendar, Save All left out a box that was empty or held 0, so an existing monthly budget could not be taken back out: the old amount was back the next time the page opened. A box that held an amount and is cleared or set to 0 now saves 0, as the grid by fiscal period already did, also when it is cleared after a Save All on the same visit; an empty box that never held an amount still saves nothing.

**Budget vs Actual no longer shows a Dates choice it did not use (#1516).** The report reads the year chosen on the Budgets page, so changing Dates changed nothing; its window now leaves out the Dates box and custom date range, and the year shown, chosen with the year arrows on the Budgets page, is the only choice. On a period fiscal calendar the Columns picker stays. An older Budget vs Actual address that still carries dates opens on its year without a word about them.

**An invoice's View window names the item each line was (#1646).** The lines table starts with an Item column before Description, showing the item's code and name as the item picker does; a line with no item, and a pay application's retainage row, leave it blank.

**Safari's Add to Dock on a Mac uses the chosen app icon (#1523).** The page now names the company's manifest and touch icon in the HTML the server sends, before any script runs, so Safari's Add to Dock does not build an app with the stock turtle when Settings → Company → App icon chose another picture. The App icon hint no longer promises Add to Dock.

**Sales tax forms label the rate "Sales Tax Rate (%)" and gray it out while the sale is exempt (#1649).** On the invoice, estimate, sales receipt, credit memo, recurring invoice, Quick Entry, purchase order and vendor credit forms, and the Settings default, the rate box now says Sales Tax Rate instead of Tax Rate. While Sales tax exempt is checked (or the customer is non-taxable), the Sales Tax Rate box is disabled and shown in its gray disabled style, and it returns to normal when the sale is taxed again; the rate value is kept.

**Delete a backup from Settings (#1652).** Backup / Restore now has a Delete button beside Download and Restore, for an administrator signed in. It asks first, then removes that backup's file and its record; another company's backup is not in the list and cannot be deleted, and no API token can delete one whatever its permissions. The audit log records who deleted it.

**A QuickBooks Online import that fails part-way leaves the books as they were (#1462).** Migrate Data's QuickBooks Online import wrote the chart of accounts and the Journal and saved them before bringing in the customers, vendors, employees and the carried open invoices and bills, so a failure in that second part showed an error over books that were half imported. The whole import now commits once, at the end, and rolls back together: when any part fails, nothing from the file is kept, and importing again once the problem is put right brings everything in.

**The QuickBooks Online import carries a customer's deposit as an unapplied payment (#1461).** The A/R Aging Detail report shows a customer's deposit with no invoice as a Deposit row. The import left such a row out, so what it carried differed from what the Journal left on the receivable, and when that receivable was account 1100 the dry run refused the report. A Deposit row with money received is now read the way a Payment row is (as the screen's Change type to Payment does): as that customer's unapplied payment, ready to apply to an invoice, so the carried total matches the receivable. A Deposit row with an amount owed is still left on the export's receivable account with a note.

**Account picker on the entry forms stays inside its cell (#1475).** The Account box in Enter Expense, vendor credits, Bill Quick Entry, the bank review and purchase-order conversion no longer sizes itself to the longest account name in the chart, so one long name no longer makes the line table wider than its window; the box takes its cell's width beside its Add button, as the bill form's has since #1452, and a long name shows whole in the list.

**Line items can be moved with Alt+Shift+Up/Down, and a bill carried in by a QuickBooks Online import says why its lines stay as they came (#1458).** Beside the keys that insert a line (Alt+Enter below, Alt+Shift+Enter above), Alt+Shift+Down moves the line the keyboard is on down one place and Alt+Shift+Up moves it up, on every document's line grid (Option+Shift on a Mac). Alt+Down and Alt+Up alone stay the keys that open and close a type-ahead picker's list, so a line's Item and Account boxes keep them. The keyboard stays on the field it was on, which moves with its line, and a screen reader reads its new place ("Description, line 2"). The keys work only where the line's Move line up or Move line down button can be pressed, and those buttons now name their keys. A bill carried over from QuickBooks Online as an open balance, whose lines the server keeps as they came (even a blank line added there was refused at Save), opens its Edit form with the carried lines locked, no line to add, insert, move or remove, and a note explaining that its lines and amount stay as they came.

**The default pay-from account now opens Enter Expense and is the API's fallback (#1457).** Settings → Connections → Bill Payments → Default pay-from account already opened Pay Bills on the account. Enter Expense now opens its Paid From on it too, falling back to its old starting account (the default deposit account, then the first active checking) when none is chosen or the account has been made inactive or deleted since. A bill payment sent through the API (or by an AI assistant) without `pay_from_account_id` now pays from the default and records that account, falling back to Checking when none is usable; the AI assistant's answer says when it used the default. A bill payment already saved keeps its own account, and with no default an API payment still pays from Checking as before.

**An invoice's view lists the payments and credit memos applied to it (#1653).** The bottom of the invoice detail view shows each payment and credit memo that settled it, with its date and amount; click one to open that document. A payment's Applied to Invoices rows and early-payment discounts, and a credit memo's Applied to Invoices rows, now open their invoice (and credit memo) with a click or a double-click.

**Email Templates: Send Test, automatic defaults, and clearer Name and Type (#1655).** Settings → Email → Email Templates no longer has a **Seed Default Templates** button: opening the page creates any missing default templates on its own, while saved templates are left as they are. Each template row has **Send Test** beside Edit, which renders the saved template with sample customer, invoice, estimate or gift data and emails it to the configured From address so the result can be checked in an inbox. The list and editor now explain that **Name** is the template's fixed lookup key (such as `invoice_email`) while **Type** is the kind of email it renders.

**A document edited keeps a line's item after the item is made inactive.** The entry forms offer active items only, so an invoice, estimate, bill, purchase order or recurring template opened for editing showed "--" on a line whose item had been made inactive since, and saving it took the item off the line. The line now shows its own item, marked inactive, and keeps it when the document is saved; the item is not offered on other lines. An invoice's View names a line's item whether the item is active or not.

**Contacts on invoices, sales receipts, estimates, credit memos and purchase orders, and Receives flags on vendor contacts (#1231).** An invoice, sales receipt, estimate, credit memo or purchase order can pick one of its customer's or vendor's contacts as **Attn:**, chosen on the form, shown on its View and printed at the right end of the address block's heading (Bill To, Sold To, Prepared For, Credit To, Vendor) in the PDF and print view: it takes no line of its own, so a document with a contact has every other line exactly where the same document has it without one, and a name too long for the heading's line is cut short there. The contact's name is saved with the document when it is picked, so a document already issued keeps printing the name it was issued with after the contact is renamed, made inactive or removed. The selection is `contact_id` on create, edit and every document response, with `contact_name` for the name saved; a contact of another customer or vendor is refused, and so is an inactive one unless it is the one the document already has. Moving the document to another customer or vendor clears the old contact; an invoice made from an estimate, and a copy of an invoice, keep it. A document with no contact prints exactly as before, and the Attn contact changes no recipient: the Receives flags still decide who an emailed document goes to. A vendor's contacts now carry the same **Receives** flags as a customer's (**Invoices and estimates**, **Statements**, **Reminders and collection letters**), with the same email requirement; they show in the contact list and form as a customer's do. A purchase order's View has an **Email** button that sends its PDF to the vendor the way an estimate is emailed: the vendor's own email is the recipient, its active contacts that receive invoices and estimates are copied, and a vendor with no email of its own is written to at the first of them; the send window opens with those addresses filled in, and either box can be changed before sending. Migration `b1231f7a9c2e` adds the nullable `contact_id` columns to `invoices` and `purchase_orders`, and `c2331b2a7c02` adds `contact_id` to `estimates` and `credit_memos` and the saved `contact_name` to all four; nothing already in the books changes.

**Payroll: 2027 tables for Illinois, North Carolina and Montana (#1392).** A pay run dated in 2027 in these three states is now figured with their 2027 tables instead of asking to use 2026's: Illinois at 4.95% with $3,025 per IL-W-4 allowance (IL-700-T 2027) and the $14,592 unemployment wage base; North Carolina at 3.59% with the $12,750 / $19,125 standard deductions and $2,500 per allowance (NC-30 2027) and the $35,600 wage base; Montana at 4.7% and 5.4% above $65,000 single, $130,000 married and $97,500 head of household, after $16,600 / $33,200 / $24,925 (the 2027 employer guide), and the $49,600 wage base. The 2027 federal figures already in SlowBooks Pro were checked against Publication 15-T and Publication 15 for 2027 and are unchanged. The State withholding page now lists, state by state as of December 21, 2026, the 35 states with 2027 tables and what each of the other 16 still waits for.

**Financial Statements Pack: comparative statements, changes in equity, notes and the Balance Sheet first (#1459).** The pack's choices have four more. **Compare with** prints each statement with a column for the prior period (the same length just before) or the prior year beside the current one, totals included; the Balance Sheet compares with the earlier period's end date, and an account with an amount in only one period still prints. **Statement of Changes in Equity** (Statement of Changes in Net Assets for a nonprofit) adds a page after the Profit & Loss: equity at the start of the period, the period's net income, what the owners put in and took out, and equity at the end, which matches the Balance Sheet's total equity to the cent. **Notes to the financial statements** is a box for the accountant's own text, saved with the company and printed as the last statement page, ahead of the Trial Balance, and listed on the cover. **Balance Sheet first** opens the pack with the Balance Sheet, as compiled sets usually do. The page legend at the foot of each statement page now prints larger and darker, so it reads as part of the statements.

**Construction: what each piece of equipment earned against what it cost (#1568).** A bill line has an Equipment column in construction mode, so a repair, fuel or a rental can be coded to the unit it was for, and Settings, Equipment links a unit to its fixed asset. The new Equipment Earnings and Cost report shows, per unit over the dates you pick, the hours charged to jobs and what they earned at the unit's rate, the bill lines coded to it, its depreciation, the total cost, cost per hour and net. Click a unit for the bills, job cost entries and depreciation behind its row; Print, PDF and CSV are there as on the other construction reports.

**Construction: a log of pending change orders (#1570).** A potential change order, or an owner change order still in draft or pending, is scope you have priced and the owner has not approved. The change order form now keeps who it was sent to, the day it went and your notes, Submit asks for the first two, and Withdraw takes one back before the owner answers; a withdrawn or rejected one stays on the log. The job's Overview and Contract tab show Pending change orders (how many and their price) and Contract if all approved, and the Budget and Change orders tabs a line with the same figures and the cost estimate. None of it posts or changes the contract or the budget: that still happens only when an owner change order is approved. The new Pending Change Order Log in the Report Center lists them per job and across jobs, filtered by status and job, with print, PDF and CSV. Promoting a potential change order makes its one owner change order, carrying its lines, and a second promote of the same one is refused.

**Update now: install a new version from inside the desktop app (#765).** On Windows and macOS an administrator can turn on **Install updates from inside the app** under Settings → Users and security → Updates (off unless turned on). With it on, when a new version is out the notice at the top of the menu also offers **Update now**: SlowBooks Pro downloads the installer for this computer, showing how far it has got with a Cancel button, checks that it is the published file and that it is signed by the SlowBooks Pro publisher, and opens it. On Windows you click through the installer as usual; on a Mac the disk image opens in the Finder for you to drag SlowBooks Pro to Applications. Then open SlowBooks Pro again. Nothing installs on its own, and the app does not restart itself. If a check fails, nothing is opened, the downloaded file is deleted, and the notice says which check failed with a link to the download page. Each update tried is in the Audit Log (INSTALL, with who, the version from and to, and how it ended). The notice itself is unchanged and always on; with the setting off, on Linux, or for anyone but an administrator, it links to the download page as before. The notice's link is now only ever an https page of the SlowBooks Pro site or its GitHub project; any other link the release list carried is replaced by the download page.

**Lien notices: a supplier's or sub-subcontractor's joint check joins the paperwork holds (#1569).** A lien notice received from a second-tier party (a supplier or sub-subcontractor of one of your Subs) now names the Sub it stands behind (**Works for (your Sub)**) and can be marked **Joint check asked for**. The job's Lien papers tab shows both, and a Sub's notices include the ones from the parties behind it. While the mark stands, the Sub's open bills on that job get "a joint check with <the sender> was asked for on this job" as a suggested hold, or, with **Hold bills for missing paperwork** on, SlowBooks Pro holds them, exactly as for the other paperwork reasons: a person can release the hold, and clearing the mark or deleting the notice lifts SlowBooks Pro's own hold. Nothing is a new hard block, and no deadline is worked out.

**An imported line that names an account by its short name posts to the top-level account of that name (#1435).** A chart can hold a top-level account and sub-accounts with the same short name: a Property Taxes expense, and a Property Taxes sub-account under Accrued Expenses. A line naming Property Taxes could post to the sub-account, and on PostgreSQL the first posting usually went to the right account and the later ones did not, so an expense moved to a liability with every total still balancing. Every import that finds an account by name (IIF, Import from Report CSV with the ledger and the categorized bank sheet, the migration imports, the item list's Income Account) now takes the top-level account of that name, or the only account of that name. When only sub-accounts have the name, the line is not posted: the import says which account and lists the paths it could be ("Rental One:Repairs", "Rental Two:Repairs"), so the file can name it by its whole path.

**Every record list pages the same way, with its headings held (discussion #1647).** The Invoices and Bills lists showed the newest 500 with a Show all link, and the other lists drew every row at once, however many there were. Every record list (invoices, bills, estimates, sales receipts, payments, credit memos, purchase orders, vendor credits, pay runs, customers, vendors, items, employees, jobs, collections, memorized transactions, the audit log and the rest) now has one pager under it: Rows per page (50, 100, 200, 500 or All, remembered on this computer), a count such as "Records 1–100 of 432", and First, Previous, Next and Last. The count, the status filter, the search box and a sort cover the whole list, and a sort or a filter goes back to the first page; coming back to a list keeps its page, its sort and its filter. A list opens with its first rows and reads the rest in the background, and only the page in view is drawn, so a company with tens of thousands of invoices opens the list as fast as one with a hundred. The list scrolls inside the page with its headings held and the pager always in view, and printing the page prints every row. The status filter sits beside the list's title. Print all on Invoices prints the whole list as filtered and sorted; past 200 it offers the list in parts ("1–200", "201–400", ...), each opened in turn. The Actions column is only as wide as its buttons, its heading over them, and the amount headings use the same type as the others, in the dark theme too. A row's buttons now sit in the same places on every row: one the row cannot use (Write Off on a paid invoice, Void on a void bill, Approve on approved time) stays in its place, grayed, and says why when pointed at or reached with the keyboard ("Nothing is open on this invoice"), doing nothing when pressed, while a button your sign-in may not use is still left out. The lists added in this version work the same way: Union Payroll's locals, a local's rate sheets, classifications and funds, Certified Payroll's jobs and plan credits, and a job's change orders, whose every button now shows on every row (Approve on a potential change order says it is promoted, not approved). A change order's row is one line: Edit or View, its next step (Submit on a draft, Approve or Promote on a pending one) and PDF stay on it, and every step (Submit, Approve, Reject, Withdraw, Promote, Revise, Make sub order and Void) is under a More button beside them (on a page narrower than 1280 px, which a larger text size makes of a wider window, the row leaves its next step to More so the table still fits), a menu the mouse or the keyboard opens (Enter, Space or Down; the arrows, Home and End move in it; Escape closes it), each one it cannot use listed grayed with its reason written under it, the menu leaving out what your sign-in may not use and kept inside the window on the last row too. The shorter tables of records got the same buttons column, its heading reading Actions (where some had a blank one a screen reader could not read): the chart of accounts, tax lines, journal entries, a customer's or vendor's contacts, a customer's jobs, an employee's bank accounts and documents, benefit rates and enrollments, the onboarding checklist, saved reports, reconciliations and reconciliation reports, transfers, excluded bank lines and the postings a line can match, recent deposits, a bill's payments, field tickets, billing milestones, pay applications and owner deposits, lien waivers and notices, and the Settings lists (users, tokens, reminder rules, messages, payment terms, classes, cost codes, trade packages, cost types), with a button the row rules out grayed in its place and saying why (Void on a void transfer, Remove on a tax line with accounts on it, Delete on a control account).

**Windows: the build ships a fixed GLib.** The Windows app takes its PDF libraries from MSYS2, which moves on its own schedule. After GLib there went from 2.90.2 to 2.90.3, some builds of the app passed their self-test and then ended with an access violation as the process closed. The build now installs GLib 2.90.2 from its exact package file, checked against its checksum, and stops if any other version is in place.

**Receive Payment: changing the date keeps the amounts typed in Apply (#1639).** Any change to the payment date filled the Apply column again oldest invoice first, so amounts moved by hand between invoices were lost, and a discount typed by hand with them. Only early-payment discounts depend on the date. A date that moves no discount now leaves the form as it is. When the date does move a discount, amounts and discounts typed by hand stay, and only the discounts nobody typed follow the terms; with nothing typed, Apply is filled again as before.

**A bill's dialog closed while the Bills list is being updated stays closed, and Close goes back to the bill's View button.** On the Bills list, a lien waiver recorded or deleted, or a payment hold put on or released, from a bill opened with View redraws the list behind the dialog. Closing the dialog before that redraw finished (on a slow connection) left the list showing the old ON HOLD marks and opened the Lien waivers dialog again by itself; moving to another page at that moment opened it over that page. The dialog now stays closed and the list shows the change as soon as it is read, and a move to another page is left alone. After a waiver change or a hold, Close now puts keyboard focus back on the View button of that bill's row, as a plain View and Close always did, instead of leaving it on the page; if the list's status filter no longer shows that bill, focus goes to the status filter. A dialog opened from inside another dialog now returns focus to the control that opened the first one.

**A read-only sign-in opens a change order.** On a job's Change orders tab, a read-only or an accountant's sign-in saw only PDF on each row: View shared the edit's button, which those sign-ins are not offered. Each row now has View for them, which opens the change order with every field locked and no Save.

**On a Mac, the keyboard goes back to the button a dialog or a question was opened from with the mouse.** Safari and the Mac app do not give a clicked button the keyboard, so after a dialog opened with the mouse was closed, or a question such as "Void this bill?" was answered Cancel, the keyboard was left on the page and Return did nothing. It now goes back to the button that was clicked, as it does on Windows and when the button is pressed from the keyboard.

**A long To review list no longer stops the window (#1686).** A bank account's To review list drew every statement line waiting, each with its category, name and job pickers, and drew the page again after every Add. With a year of bank history just imported that was thousands of lines: the register took a minute or more to open, the window froze for half a minute after each line was added, and it held gigabytes of memory. To review is now the list every other list is: the page in view is drawn (Rows per page 50, 100, 200, 500 or All, the one choice every list shares), with the count and First / Previous / Next / Last under it. A line added, matched or excluded leaves its row and the next line moves up, so the page stays full; what is typed on another row stays, as before. A tick is on a line shown, so turning the page clears the ticks, and **Exclude all shown** sets aside the lines on the page in view and says how many that is (it used to mean the whole list, which was all in view). **Add all categorised** and **Apply rules** still work on every line waiting, and the heading still counts them all. The column of a line's buttons is headed Actions, as on every list. The register under the list is still drawn whole: with a thousand entries in view an Add takes two or three seconds, and a From date above the register shortens it.

**Bill Quick Entry's Job box tells apart jobs whose names differ in the middle.** Two jobs such as "Maple Court Unit 12 Kitchen" and "Maple Court Unit 14 Kitchen" read alike in a line's closed Job box, which cut a long name in its middle, and the cut fell inside words at both ends ("Ashfi…ition"). The Job column is now wider and the Account column narrower, so the two are closer to even (the Job box at least 140px, the Account box at least 170px, Enter Bill unchanged). A long job name is now cut after and before whole words where that fits ("Ashfield…Addition"), and the cut keeps the part that sets the job apart from the other jobs in the list where the box has room ("Maple…12 Kitchen" and "Maple…14 Kitchen"). The full name still shows on hover and when the box has the keyboard, and choosing, typing and saving a line's job work as before.

**Reports have their own Settings section, and every report names its basis (#1630).** Report Basis and PDF Paper Size moved out of Invoice Defaults to a new Reports section under Settings → Company, after Closing Date; their saved values are kept, so nothing changes for an existing company. A report's Basis box now has two choices, Accrual and Cash, with the basis the report will use already picked: the company's, unless one was picked on the report or comes in its address or saved report. "Company default" is gone from the box. A report left as it opened still follows the company's setting if that changes later; a basis picked in the box is kept with the report as before. A report on the accrual basis now says so as a cash one does: " · accrual basis" beside its dates on the screen and "(accrual basis)" after the period on its PDF and in its CSV. A report that has no basis, such as an aging, says neither.

**An invoice no longer shows Linked purchase orders with Purchase Orders turned off (#1636).** With Purchase Orders unticked under Settings → Company → Features, an open invoice still drew its Linked purchase orders section, with the Create PO and Link a PO buttons. The section now goes with the rest of the area. Links already on an invoice are kept and show again when Purchase Orders is turned back on.

**An income or expense account's drill-down runs from zero (#1635).** Opening one account's lines from a report used the bank register's layout for every account: an Opening figure, a Balance brought forward row, a running balance and a cleared column. On an income or expense account the balance brought forward was every year since the books began, so the Running column ended on a lifetime figure. Such an account now shows no Opening figure, no Balance brought forward and no cleared column, and its Running column starts at zero and ends on the figure the Profit & Loss shows for the dates. Save CSV and Save PDF follow. Asset, liability and equity accounts read as before.

**The currency rate lookup checks its codes and asks the feed once a day.** The rate lookup put the currency codes it was given straight into the Bank of Canada address; it now takes only three-letter codes and answers anything else with "invalid currency code" without asking the feed. A rate the feed gave is kept for the rest of the day, as the Bank of Canada publishes once a day, and a lookup that failed is kept for five minutes, so a feed that is down no longer holds each lookup for up to three five-second timeouts. At most 500 pairs are remembered at once, the stale ones dropped first.

**AI Insights answers from a reasoning model on any provider (#1679, reported by gandelloyd).** A model that thinks before it answers spends its thinking out of the same budget as the answer. SlowBooks Pro gave the larger budget and the longer wait only to the OpenAI and Claude models it knows by name, so a reasoning model on Groq, Grok, Cloudflare or Gemini, or behind a custom endpoint such as OpenRouter, could use the whole small budget thinking and return nothing, or run out of time. Every provider whose model names do not say whether a model reasons now gets the larger ceiling and the longer wait. Both are ceilings: a model is billed for what it writes, so one that does not think costs what it did. A Gemini reply that stops at its limit with nothing written now says so, as the others do.

**The AI assistant's tax summary reads its dates for expenses too.** Asked for a period, the tax summary gave the sales tax collected in that period beside the expenses of every bill ever entered, and counted a void invoice's tax as collected. The expenses are now the bills dated in the period asked for, and a void invoice collects nothing.

### v2.33.0 — Contacts on customers and vendors, billing schedules, bill job costs, a fiscal calendar of periods, a Bank Accounts overview, and lists and forms that work from the keyboard

**The 2027 edition.** The edition goes beside the version number and into print. The sidebar and the splash read "2027 Edition", and the "Generated by" line at the foot of every printed document and PDF reads "SlowBooks Pro 2027" (invoices, estimates, bills, credit memos, purchase orders, statements, deposits, change orders, pay stubs, letters, the 940, 941, W-2, W-3 and new-hire report, the Analytics PDF and its CSV). The product's name does not change with an edition: the window's title, the company picker, the first-run page, the "Powered by" line on the online pay page and the employee portal, the test email, the launcher's dialogs, the exe's Properties and the Windows installer's pages and its entry in Windows' list of installed apps read "SlowBooks Pro 2026", as before. The year is the edition's, set at a release, and is never read from the computer's clock: `PRODUCT_NAME`, `EDITION_YEAR` and `EDITION_NAME` in `app/__init__.py` are the definitions, the print templates, the launcher and the exe take them from there, and a test keeps the static page, its scripts and the installer script equal to them. On Windows the Start-menu and desktop shortcuts are now named "SlowBooks Pro", with no year; an upgrade replaces the old "SlowBooks Pro 2026" shortcuts with them, so there is still one of each. A pin on Start or the taskbar keeps working; a taskbar pin's tooltip keeps the old name until you pin it again. The install folder (`SlowBooks Pro 2026` under Program Files, or under your own Programs folder), the Start-menu group, the data folder and the installer's identity are what they were, so an upgrade lands on the copy that is there. A local template (`docs/local-templates.md`) that carries its own footer text keeps its own words; `{{ product_name }}` gives it the name as the built-in footers print it.

**Sign in with Google or Microsoft for outgoing email.** Microsoft is turning SMTP basic authentication (a username and password) off by default for Exchange Online at the end of December 2026, with final removal announced for the second half of 2027 (Exchange Team blog, January 27, 2026), and Outlook.com stopped accepting passwords for SMTP on September 16, 2024 (Outlook blog, June 11, 2024); Google Workspace and Gmail accept app passwords today, but signing in with Google avoids keeping a password at all. Settings → Email (SMTP) has a Sign-in method: Password (the default, unchanged), Sign in with Google, or Sign in with Microsoft — an administrator's setting; other roles see only which method is in use. SlowBooks Pro uses OAuth 2.0 and sends with SMTP XOAUTH2 over STARTTLS on port 587 (smtp.gmail.com for Google; smtp.office365.com for Microsoft 365; smtp-mail.outlook.com for Outlook.com accounts), filling in the host, port, Use TLS and username when you connect. The wizard asks who hosts your email: Google (Gmail or Google Workspace), Microsoft (Outlook.com or Microsoft 365) or Other (the username and password, as before); nothing is looked up to guess it. A personal Gmail can take an app password instead (with smtp.gmail.com, port 587 and the username filled in). Google takes three steps: create the project and its sign-in screen, allow Gmail and create a Desktop app key — drop the downloaded client_secret JSON on the wizard and it reads the ID and secret in the browser — then sign in. Microsoft is one step (a device code) through the project's built-in app, for work or school accounts and personal Outlook.com ones alike, with 'Use my own Entra app' for the full registration; Copy buttons for every value, live checks of the client ID, tenant and secret, a Send test email button and a Connected card with Disconnect finish it. Anyone still using a password with smtp.office365.com or smtp-mail.outlook.com sees a warning with a button to switch, and a send Microsoft refuses says so; existing password setups are unchanged. The refresh token, the Google client secret, and a sign-in in progress are stored encrypted in the company file with the same Fernet encryption as the SMTP password, shown as ******** to the API and left out of an accountant's copy; access tokens (one hour) are kept only in memory, never on disk or in logs. Once a day the server checks companies already open and refreshes a sign-in that hasn't been refreshed in 7 days, so it doesn't expire while no mail is sent (SLOWBOOKS_EMAIL_KEEPALIVE=0 turns it off), and it never opens or unlocks a company file. All sign-in routes are under /api/settings/email-oauth/ and are administrator-only (7 operations on 7 paths); there is no new unauthenticated route and nothing listens on a port. See `docs/setup-email-google.md` and `docs/setup-email-microsoft.md`.

**Send all email to a test address (#1556).** Settings → Email (SMTP) has **Send all email to a test address** (Off unless turned on) and **Test address**, an administrator's settings like the rest of the mail server's. While it is on, every email SlowBooks Pro sends goes to the test address instead of the recipient, with no Cc, Bcc, Always CC or Always BCC: invoices, estimates, statements, payment reminders (the automatic ones too), collection letters, acknowledgments, giving statements and test emails, with a password or a Google or Microsoft sign-in. Its subject starts "[Test mode, for" and the address it was meant for, and a note at the top of the message names that address and the copies. The email dialogs, the Collections page and every question before a batch of sends say "Test mode is on: every email goes to" the test address, "not to the recipient", the answer after a send says where it went, and Recent sends lists the test address under To with the recipient in the subject. Turning it on needs a test address: Save refuses one that is empty or is not a single email address, and should the setting ever be left without one, nothing is sent and Recent sends says why. A backup holds it with the company's other settings, so restoring a backup brings back whether test mode was on. Contributed by wbumgardner-max.

**Budgets by fiscal period, and Budget vs Actual by period (#1504).** On a company with a period fiscal calendar (13 four-week periods, or 4-4-5, 4-5-4 and 5-4-4), the Budgets page shows a fiscal year, FY2026 and the years beside it on the arrows, with a column per fiscal period: each is headed by its name with its dates on a second line, and in full with its weeks on hover, and a Total column adds up the row as amounts are typed. Every box is named for its account and its period, so a screen reader says which is which. Budget vs Actual compares each period's budget with the actuals dated in that period, with a Columns choice of Period or Quarter (three periods each; 13 four-week periods have no quarters, and say so) and the year's total; nothing is prorated. Print on the page and in Budget vs Actual prints the periods too. Monthly budgets entered before the company chose a period calendar are kept exactly as entered and are not spread into periods: for that year the page says so in a sentence and has a button that shows them, read only, by calendar month, with their own Budget vs Actual by month, which says in a line at its top what those budgets are. A fiscal year on the period calendar takes its own budget by period. The AI assistant reads and writes budgets by period through the API (`period` in place of `month`, and `GET /api/budgets/calendar` for the year's periods), and backups carry them. A company on Months sees no change.

**A bill's due date can be set on the form (#1496).** Enter Bill, the bill's Edit form and Bill Quick Entry have a Due Date box beside Terms. It is filled from the date and the terms, the vendor's or Net 30, and follows them while you change the date, the terms or the vendor. Type a date of your own, for a regular payment day or to step around a weekend, and it stays: the box says Set by hand, and a Use terms date button gives it back to the terms (so does clearing the box). Editing a bill whose due date was set by hand opens it that way. The date in the box is the one saved, and the A/P aging, Pay Bills and the bills-due lists go by it. A due date before the bill date is refused with a sentence saying so, as an invoice's is. The invoice form's Due Date box now keeps a date you type the same way, instead of replacing it when the date or terms change. While the box holds a date set by hand, the line under a bill's Terms says what the terms would give ("Terms give Oct 31, 2026") rather than a second due date; untouched, it still reads "Due" and the date.

**Payment holds on bills (#1555).** A bill's view has **Put on hold**, which asks for an optional reason, and **Release hold**. While a bill is on hold it shows an On hold badge and "This bill is on payment hold:" with the reason, and it can't be paid: Pay Bills lists it with its row disabled under a note saying how many bills are held and for how much, and a payment, an early-payment discount or a vendor credit applied to it is refused with the same sentence, whether from Pay Bills, the bank feed, the API or the AI assistant. Putting a hold on and releasing it move no money, so a bill in a closed period can be held, and both show in the bill's Activity with who, when and the reason. A paid or void bill can't be held, and voiding a held bill ends the hold. The API takes `on_hold` and `hold_reason` on a bill, and `POST /api/bills/{id}/hold` and `/release-hold`.

**Tax lines of your own: rename, add, remove and reorder the lines the tax report totals by, and choose each account's line (#1574).** The tax report drew Schedule C, or page 1 of Form 1065, 1120 or 1120-S as the entity type chose, on lines fixed in the software, so a company that files something else, or whose form changed, could not get its year-end figures. Tax Reports has a **Tax Lines** page: pick a worksheet (Schedule C, Form 1065, Form 1120, Form 1120-S, or Own tax lines), rename or renumber its lines, add a line and say what it adds to (gross receipts, returns and allowances, cost of goods sold, other income, or expenses and deductions), put lines in order with Up and Down, and remove a line once no account is on it. Each income, cost of goods sold and expense account has a Tax line picker there and on its own Edit Account form: its default line, any line of the worksheet, or No tax line. **Tax Reports draws** chooses the worksheet the report uses (following the entity type, as before, or any worksheet), so a nonprofit or any company can total its books by lines of its own. **Start Over from a Set** replaces one worksheet's lines with a starting set's after saying what will happen; on Schedule C or a form it also removes the tax mappings saved before tax lines, naming each first, and every other worksheet keeps its lines and choices. The starting sets name their IRS source: Schedule C as SlowBooks Pro has always drawn it, the 2026 Schedule C (which numbers interest 16a, 16b and 16c and puts other expenses on line 27b), Form 1065 (2026), Form 1120 (2025) and Form 1120-S (2026), page 1 of each, and No lines for a list built from nothing. The report lists the accounts that make up each line and, under On no tax line, any account with activity that is on no line, with the net income the totals leave out; the page and the CSV say it is a worksheet for preparing a return, not a filed form and not tax advice. A company's figures are the same after the upgrade until someone changes a line: a worksheet nobody has changed is exactly what the report drew before, mappings included. Whoever can edit accounts can change tax lines; a read-only sign-in reads them.
**Lien waivers received, lien notices received, and payment holds from the paperwork (#1569).** In construction mode, SlowBooks Pro keeps the lien waivers subs and suppliers give you. **Lien waivers** on a vendor's page, on a bill's view, and the new **Lien papers** tab of a job list them, and **+ Record waiver** records one: the vendor, the job, the bill (its purchase order comes with it), the kind (conditional or unconditional, progress or final), the through date, the amount, the day it came in, who signed it and notes, with the signed paper attached as any other file is. A bill named must be the vendor's, and a job named must be the bill's. The same tab keeps the **lien notices received** on the job (a preliminary notice, a notice of intent to lien, a lien claim, or another), with the dates on the paper as you type them and the paper attached. SlowBooks Pro works out no deadline or lien date of any kind: lien periods are each state's law. For a Sub's open bill, three facts already in the books say it should wait: the Sub's certificate of insurance has expired, no W-9 is on file, or an earlier bill of theirs on the same job was paid and no unconditional lien waiver for it is on file (an unconditional waiver naming that bill, or one for the job through a date on or after the bill's, or a final one; a bill whose lien-waiver status says Unconditional or Not required counts as settled). By default these are only suggestions: the bill's view and its Pay Bills row say "Suggested payment hold:" and why, with **Put on hold** filling in the reason, and nothing is held. Settings → Connections → Bill Payments → **Hold bills for missing paperwork** (off unless turned on, construction only) lets SlowBooks Pro place the hold itself: when the setting is turned on, when a bill is entered or edited, when a Sub is paid or their paperwork changes, when Pay Bills opens and when a payment is made. Such a bill reads "SlowBooks Pro put this bill on payment hold:" with the reasons, and its Activity says "Put on hold by SlowBooks Pro". A person releases it with **Release hold**, as any hold, and the release sticks: the facts that stood then neither hold the bill again nor show as a suggestion for it, while a new fact (another paid bill without its waiver, a certificate that expired on a later date) does. An API token or the AI assistant can't release, or reword, a hold SlowBooks Pro placed (403); a person's own hold is released as before. Placing and releasing are in the audit log with who did it: a hold SlowBooks Pro places is SlowBooks Pro's ("paperwork missing"), after the change of the person that set it off, which stays that person's. A hold SlowBooks Pro placed lifts itself when its paperwork arrives: once the waiver, the W-9 or a current certificate is on file, SlowBooks Pro releases the hold (in the audit log as SlowBooks Pro's, "paperwork on file"), or, with part of it still missing, keeps the hold naming only that, with the setting on or off (a certificate whose date is changed to another past date is still missing: the hold stays and takes the new date); a person's hold, and a hold a person released, are left as they are. The API takes `GET/POST /api/incoming-lien-waivers`, `GET/PUT/DELETE /api/incoming-lien-waivers/{id}`, the same for `/api/lien-notices`, `POST /api/bills/apply-program-holds`, the setting `program_payment_holds`, and attachments of type `incoming_lien_waiver` and `lien_notice`; a bill returns `hold_placed_by` and `hold_suggestions`.

**Journal entry: a line's Account box shows its account, and the entry's view names it by its path (#1502).** On a journal entry and a memorized journal entry of a company with a job or a class, each line's Account box was about 112 pixels wide, so `Rental One: Insurance` read "Rental One: Ins…", an inactive account's "(inactive)" mark was out of sight, and the box had no tooltip. When a line shows Job, Class or another column beyond Account, Description, Debit and Credit, the form now opens as a wide dialog, as the bill form and Edit deposit do, and the Account box is at least 240 pixels wide. Holding the pointer over the box shows the account's whole name, mark included, and it follows each new choice. A journal entry's view now names each account by its path too, so the same account reads the same on the form and the view. The fields, their order, the shortcuts and Save are unchanged.

**Bank entries: a cost code and a cost type of their own, for a cost put on a job (#1501).** The register's New Register Entry and Edit entry forms show **Cost Code** and, in construction mode, **Cost Type** beside the Job box while a job is chosen, as the bill form's lines have them (the Cost Code box once the company has cost codes). A split entry's lines have a Cost Code and Cost Type each. The job's Cost Detail then shows the entry under the type and code chosen, ahead of the cost type its account would give it; an entry that names neither still reads by its account. A blank type is the cost code's own. A cost code or cost type on an entry with no job is refused with a sentence saying to choose the job, an unknown code or type is refused as on a bill, a transfer takes neither, and taking an entry off its job takes them off too. A void carries them. The API takes `cost_code_id` and `cost_type` on a new entry, its split lines, an edit, a statement line added from the feed and Reclassify Transactions (which skips a line that is on no job and says why), and an entry's detail returns them, with `cost_code_names` giving each code's code and name. A cost code made inactive since reads by its code and name with "(archived)" in the Edit entry form and its split lines, never by a number.

**Reports by fiscal period (#1504).** On a company with a period fiscal calendar (13 four-week periods, or 4-4-5, 4-5-4 and 5-4-4), the Profit & Loss's Columns choice adds Period: a column per fiscal period in the dates, the first and last cut to the dates like weeks, each headed by its period and dates ("Period 3: Feb 20–Mar 19, 2022"), with the Total column, the click-through to transactions, saved reports, the PDF and the spreadsheet working as they do for months. Quarter there means the fiscal quarter, titled Profit & Loss by Fiscal Quarter on the screen, the PDF and the spreadsheet, and is not offered on 13 four-week periods, which have no quarters; Month stays calendar months. Every report's dates gain This Period, Last Period and Period to Date, and This and Last Fiscal Quarter where the year has quarters; a saved report on one of them opens on the period of the day it is opened, and ‹ Prev / Next › steps a period at a time. Comparing with last year now compares period 7 with last year's period 7: a period, quarter or year, or any of them to date, reads the same periods of the prior fiscal year (the Profit & Loss, the Balance Sheet, the Statement of Activities and Functional Expenses), and in a 53-week year the longer period compares whole with last year's. A company on months sees no change.

**On a period fiscal calendar, the dashboard and Analytics count by period (#1504).** A company on 13 four-week periods or 4-4-5, 4-5-4 or 5-4-4 now sees its periods where the dashboard counted calendar months: Monthly Revenue becomes Revenue by Period, a bar for each of the last 12 or 13 periods; P&L: This Month vs Last becomes P&L: This Period vs Last, with this period, the one before it and the same period of last fiscal year side by side, the change against each, and a Full P&L link for the period's own dates; the profit card's strip has one bar per fiscal period of the year so far, adding up to the card's net; and the Balance Sheet Trend shows period-end balances. Analytics offers Period to Date (its default there) and Fiscal Quarter to Date, keeps the calendar month and quarter under those names, and draws its revenue trend, PDF, CSV and AI brief by period; the API's `period=fiscal_quarter` on a 13-period year answers with a sentence saying it has no quarters. Weekly Revenue stays on the calendar month's weeks. A company on months sees no change anywhere.

**A fiscal calendar of periods: 13 four-week periods, or 4-4-5, 4-5-4 and 5-4-4 (#1504).** Settings → Company Information has a Fiscal calendar choice beside the first month of the fiscal year: Months, as before, or a 52-week year cut into 13 four-week periods or into 12 periods in quarters of 4, 4 and 5 weeks. Settings, the server's refusals and the budgets' note name each scheme in the same words, such as "4-4-5 (12 periods, quarters of 4, 4 and 5 weeks)". A period year ends on the weekday you choose, the last one in a month or the one nearest that month's end, and the next year starts the day after; when the rule gives a year of 53 weeks, the extra week goes to the last period or to the one you name. Under the fields a sentence says the dates the current fiscal year runs and how many weeks it has, so the rule can be checked before it is saved. Once a company is on a period calendar it stays on it: Save asks first, and afterwards the fields are shown locked and the server refuses any change to them. On a period calendar, reports asked with no dates, the This and Last Fiscal Year presets, year to date, the Journal Entries page, the dashboard's profit card and nonprofit year to date follow the period year. Nothing posted changes when the calendar is chosen; payroll forms, sales tax, 1099s and Schedule C stay on the calendar year. Reports by period and budgets by period have their own entries above.

**Bank feed: the To review row and bank rules take a cost code and a cost type (#1501).** A line waiting in To review shows **Cost Code** under its Job box (once the company has cost codes) and, in construction mode, **Cost Type**, while the row's Job holds a job. They are kept on the line as the row's other picks are and post with it on **Add**, **Add selected** and **Add all categorised**, so a feed line no longer has to be added and then edited to land under the right type and code in the job's Cost Detail. A bank rule that sets a job can set a cost code and cost type too, beside its Job in the rule's dialog; a line comes in with them when it goes on the rule's job, a job picked on the row takes none of the rule's, and a cost code or type picked on the row wins over the rule's. **Rule…** on a row carries the row's pair to the new rule. Both are checked as an entry's are: a cost code or type with no job, a code not on the chart or a type the company does not have is refused, and taking the row or the rule off its job takes them off too. A kept cost code deleted since, or kept on a line left with no job, is passed over when the line is added, as a kept job that is gone is. A cost code a bank rule names cannot be deleted (mark it inactive, or change the rule). In the API: `cost_code_id` and `cost_type` on `PATCH /api/banking/transactions/{id}`, on each line of `POST …/feed/add-all` and on `/api/bank-rules`; a statement line returns `pick_cost_code_id`, `pick_cost_type`, `rule_cost_code_id` and `rule_cost_type`, with `pick_cost_code_name` and `rule_cost_code_name` (so a code made inactive since reads by its code and name with "(archived)" on the row, never by a number), and a rule `cost_code_name`. Four new nullable columns, `bank_transactions.pick_cost_code_id` and `pick_cost_type`, `bank_rules.cost_code_id` and `cost_type` (migration `c1501d7a4e2b`); nothing already in the books changes.

**Job Cost Detail: a cost on a cost type's default account shows under that cost type (#1501).** A bank entry categorized to an expense account and put on a job carries no cost type and no cost code, so the job's Cost Detail showed it under Other > No cost code even when the account was a cost type's own default account, such as Material's 5100 Materials Cost. Such a line now shows under the cost type whose default account it posted to, on that type's No cost code row, on screen and in the Cost Detail PDF and CSV. Nothing stored changes, and a line that names its own cost type or a cost code reads as before. When two or more cost types share the account, or none has it as its default account, the line stays under Other.

**Allocate a Cost: spread by self-performed costs, or by costs weighted per cost type (#1567).** **Spread by** has two more ways. **Self-performed costs in the period** weighs each job by its cost without the Subcontract cost type; **Leave out material too** leaves Material out as well, so only labor, equipment and other costs count. **Costs weighted by cost type in the period** shows **Count each cost type at**, a percent box per cost type starting at 100: each job weighs the sum of its cost in each type times that type's percent, so labor 100, equipment 100, material 35, other 50 and subcontract 10 gives a self-performing contractor's own work most of the overhead. A line's cost type is the one the job's Cost Detail shows it under (its own, else its cost code's, else its account's cost type, else Other). A percent below 0 or above 100, a blank one, or every percent at 0 is refused with a sentence, and so is a run where no ticked job has any cost the way counts; nothing is posted. The percents are part of the run, not a setting: the entry keeps how it was figured as every line's description, and as its memo when none is typed ("Allocated by costs weighted by cost type from 2026-07-01 to 2026-07-31: Labor 100%, Material 35%, Subcontract 10%, Equipment 100%, Other 50%"). Both ways are columns in the preview. The other ways give the same shares as before. API: `method` `self_performed` with `leave_out_material`, and `cost_type` with `type_weights` (a cost type left out counts at 100).

**Allocate a Cost shows what each job would get before it posts (#1567).** Job Cost Entries → **Allocate a Cost** has a **Preview** button, and **Allocate** now previews first: a table with a row per ticked job and a column per way of spreading the amount (labor hours, revenue, costs, equally, the weights typed), side by side, the column chosen in **Spread by** marked "(chosen)" and placed first, beside a Job column that stays in view as the other ways scroll sideways, and a Total row equal to the amount. Each share is the one the allocation would post, to the cent, the last job taking what rounding leaves. A way with nothing to spread by shows a dash and a sentence saying why ("None of the chosen jobs has labor hours from 2026-07-01 to 2026-07-31, so there is nothing to spread the amount by. Pick another way to spread it, or another period."), the same sentence an allocation by it is now refused with in place of "Nothing to allocate on: no jobs carry weight for that method". Pressing **Allocate** with the table on screen posts; changing the amount, the way, the period, the jobs or a weight takes the table away, so the next press shows it again. The preview writes nothing to the books and is a read, so a read-only sign-in can use it too: for that sign-in the screen has the amount, the way, the period and the jobs, a **Preview** button and no **Allocate**, and says it can preview but not post. Posting still needs a bookkeeper or an administrator. API: `GET /api/job-costs/allocation-preview` (`amount`, `start_date`, `end_date`, repeated `job_ids` and `weights` as `job id:weight`).

**Allocating by costs no longer counts overhead already allocated (#1567).** Allocate a Cost Across Jobs, spread by **Costs to date in the period**, weighed each job by every cost posted to it in the period, the lines an earlier allocation had put there included. A second allocation over the same dates therefore weighed jobs partly by the overhead they had already been given: with $3,000 of cost on one job and $1,000 on another, a $1,000 allocation spread equally and then a $1,000 allocation by costs gave $700 and $300 where the jobs' own costs give $750 and $250. An allocation's own lines are now left out of the cost base, as are its void, and, for an allocation offset to 2010, its reversal and that reversal's void. Spreading by **Revenue in the period** leaves them out the same way. Allocations already posted are not changed; one posted by costs after an earlier allocation in its period may carry a different split than it would now.

**Bank feed: a To review row moved off its bank rule's job leaves the rule's cost code behind (#1521).** On a row a bank rule filled with a job and a cost code, changing the row's Job to another job kept the rule's cost code and cost type in the boxes, and Add posted the entry on the new job under them. The boxes now empty when the job changes, so the entry posts with no cost code unless one is picked; a cost code or cost type picked by hand stays, and putting the row back on the rule's job shows the rule's pair again.

**Budgets by period: an amount cleared after Save All is saved as cleared (#1522).** On a company with a period fiscal calendar, clearing an amount and pressing Save All again without leaving the page left the old amount in place, and Budget vs Actual still used it. The clear is now saved whether or not the page was left in between, and "Saved N budget entries" counts it.

**Report CSV import: same-day checks to one payee, and equal same-day deposits, all come in (#1541).** A Check Detail import took a check for one already imported when an earlier check had the same date, payee, number and memo, whatever its amount and bank account. Several unnumbered payments to one payee on one day, such as a utility drawing one payment per meter, lost all but the first: the rest were counted under Duplicates skipped and never posted. A Deposit Detail import did the same to a second deposit of the same amount to the same account on the same day. A check is now matched on its date, payee, number, memo, bank account and amount, and both imports match by count: an upload skips as many look-alike checks or deposits as the books already hold and posts the rest. Two checks alike in every column both post. Uploading the same file again still posts nothing twice, and uploading a file again on books that lost checks this way brings in only the missing ones. A check whose amount was changed in QuickBooks after an earlier upload now comes in as a new check when the file is uploaded again; the earlier one stays, to be voided by hand.

**Register: Post, Edit and Void are in view when the window has room (#1550).** A bank or credit card register was drawn no wider than the rest of the pages, which is the least its eleven columns fit in. In the Mac app, a register whose rows had buttons was wider than that, so Post and the row buttons sat past the right edge at any window size, reached only by scrolling sideways. A register now takes the window's width, up to 1,600 px.

**Email sign-in: a Microsoft sign-in code says which kind of account it is for, and one button swaps it.** With the built-in app, the choice between a work or school account and a personal one is off the screen once a code shows, and a code asked for the wrong kind is refused on Microsoft's page with no way back in view. A line under the code now names its kind, with a button beside it that gets a code for the other kind.

**Email sign-in: swapping a Microsoft code for the other kind keeps the new code on screen.** While a code shows, SlowBooks Pro checks with Microsoft every few seconds to see whether the sign-in is done. If the button that gets a code for the other kind of account (or Cancel followed by Get my sign-in code) was pressed while one of those checks was still waiting, the late answer for the dropped code was taken as the new code's: the new code disappeared and the wizard said there was no sign-in waiting, though Microsoft was still holding the new code. An answer now counts only for the code it was asked about, so the new code stays and keeps being checked. The "no sign-in waiting" and "code expired" messages now name the button that starts a sign-in (Get my sign-in code, or Sign in with Google) instead of a Start button that does not exist.

**Email sign-in: the From Email box shows the address a sign-in saved, and a sign-in keeps sending with the box empty.** When a company with an empty From Email signed in with Google or Microsoft, SlowBooks Pro saved the signed-in mailbox as the From address, but the box on Settings → Email stayed empty, so the next Save Settings wiped the address out and every send then failed as not set up while the page still said Connected. The box now shows the address the sign-in saved, without counting it as an unsaved change, and a later Save keeps it. A From address you typed yourself is left as it is, and one you typed and have not saved yet stays in the box as an unsaved change. And while a Google or Microsoft sign-in is connected, a send with no From address goes out as the signed-in mailbox instead of failing; a username and password setup still needs a From address.

**A read-only sign-in is not offered the delete button on a payment's attachments.** In a customer payment's or a bill payment's window, each attached file showed its X (delete) to a read-only sign-in, though the server refused the delete. The X is now hidden for that sign-in, as on an invoice's attachments, including when the list fills in after the window opens. Attach was already hidden.

**Financial Statements Pack: nothing opens until Save PDF or Print is pressed.** The dialog opened the pack's PDF as soon as it drew, before the dates or the pack's choices could be set, and opened another at every change of dates. It now waits: pick the dates and the pages, then press Save PDF or Print.

**Mac app: Open lookup on a reseller permit opens the browser.** In the Mac app, a page of another site opened by a button, such as a state's reseller-permit lookup, did not open: the app's window handed only a clicked link to the browser. Such pages now open in the default browser on every desktop platform.

**A wide logo printed large gives way to the document's title.** With Logo size when printed set to Medium, Large or Extra large and a wide logo, a long title could print on top of the logo or touch it: SALES RECEIPT and PURCHASE ORDER at Extra large, DONATION RECEIPT, GIVING STATEMENT and CHANGE ORDER at Large or Extra large, and APPLICATION FOR PAYMENT from Medium up, on Letter and A4. The title now keeps its room and the logo prints as wide as its size allows up to that room, with the same space between them as always; where there is room, as beside INVOICE, the logo prints at its full size. Small prints exactly as before.

**A backup each time the company closes (#1538).** Settings → Backups has **Automatic backup when the company closes**: **Make a backup each time this company closes** and **Automatic backups to keep** (5 unless set from 1 to 30), saved with **Save automatic backups**. It is off until an administrator turns it on; no other role and no API token, the AI assistant's included, can change it. When it is on, closing the company makes one backup the same way Create Backup does, in the same backups folder, named with `-at-close`: on the desktop app when the app quits, when Sign out, Switch company or Choose a different company goes back to the company list, and when a run without a window is ended (the launcher asks the company's server for it before stopping it, and if the launcher is gone first, the server makes it before it exits); on a Server Edition server, Docker or uvicorn when the server stops, for every company it opened. Each one's record says it was made at close, and only those are ever removed: after each new one, the automatic backups beyond the number to keep are deleted. Backups made with Create Backup, the safety backup a restore takes, a file brought in with Restore from a file and a file copied into the folder by hand are never removed, whatever their names. A backup at close never holds up closing: one that cannot be made (a full disk, a folder that cannot be written to, the app stopped part-way) is logged, nothing older is removed, and the next time the company opens an administrator sees a notice at the top of the window with when and why, until they press Dismiss or a later close makes its backup; a copy cut off part-way is written under a hidden name and never listed as a backup. An encrypted company file's automatic backup is encrypted under the same key, like one made by hand, and none is made when the key is not at hand. A company on PostgreSQL gets it wherever Create Backup works there (with `pg_dump`, as in the Docker image); without `pg_dump` it cannot be turned on and says why. A 1 GB company file is copied in about 3 seconds, about 12 when encrypted; the desktop app waits up to 2 minutes for it before closing anyway. The compose files give the container 2 minutes to stop (`stop_grace_period`). `GET`/`PUT /api/backups/at-close` and `POST /api/backups/at-close/dismiss`; no migration. See `docs/backups.md`.

**A restore is in the restored books' audit log.** A restore wrote its `RESTORE` row into the books it was about to replace, so the row lived on only in the safety backup and the Audit Log's RESTORE filter showed nothing afterwards. Once a restore has finished, the restored books now carry a `RESTORE` row of their own, with who ran it, when, the backup's name and the safety backup's. A restore never fails because this row could not be written.

**Bill payments: the check number or reference is changed in place (#1549).** A saved bill payment's view has a **Check no. / reference** box with Save. A payment that went out online can be marked EFT, or a mistyped check number corrected, without voiding the payment and posting it again: the number is not in the books, so nothing posted changes and a closed period does not refuse it. A number the paying account already has is asked about, as Pay Bills asks. `PUT /api/bill-payments/{id}/number`; a void payment is refused.

**Bill payments: Keep the number keeps a check number already used.** Changing a saved bill payment's check number to one the paying account already has asks whether to keep it. Pressing Keep the number showed an error, the payment kept its old number, and the box still showed the new one. The payment now saves with the number you chose, as Pay Bills does.

**Attachments on payments received and bill payments (#1547).** A customer payment's view and a bill payment's view have an Attachments box, as a bill's has: the customer's check or remittance advice, or the vendor's statement, is kept on the payment itself. The payment's Activity says when a file was attached or removed. `/api/attachments` takes `payment` and `bill_payment`.

**Settings: how big the logo prints (#1548).** Settings → Company Logo has **Logo size when printed**: Small (the size it has always printed, and the default), Medium (0.9 in tall), Large (1.25 in) and Extra large (1.6 in). Every printed form with the logo follows it; a wide logo stops at its width limit first. `invoice_logo_size` on `PUT /api/settings`.

**Expenses: Duplicate (#1546).** The Expenses list has a **Duplicate** button beside Edit. It opens Enter Expense filled in with the same payee, paid-from account, lines, class, job and memo, dated today with the reference blank. Nothing is saved until Save and the original is untouched; a void expense can be copied too.

**Receipt scan: a scan from a cancelled form no longer fills the next one (#1546).** A receipt still being read when its form was cancelled could fill in the next form opened a moment later. A scan whose form is gone is now dropped when it comes back, and its stored image deleted.

**Report CSV import: sub-accounts in a one-column Transaction Detail export post to the right account (#1471).** QuickBooks Desktop can export Transaction Detail by Account with every account heading, sub-accounts included, in the one column before Type. The import read nesting from the column a heading sat in, so `Payroll Liabilities` > `FUTA Payable` came through as plain `FUTA Payable`: it posted to a top-level account of that name when the chart had one, and was refused as not in the chart when several parents shared the name. The import now nests those headings by their `Total` rows. A report cut short, or with nothing nested, is read as before.

**IIF import: inactive accounts, customers, jobs, vendors and items come in inactive (#1478).** QuickBooks Desktop marks an inactive list entry `HIDDEN=Y`. Only classes honored it; everything else came in active. Now each comes in inactive, a hidden sub-account still nests under its hidden parent, an opening balance still posts to an inactive account, and an account the chart already had is left as it is.

**Journal entry: the account list names each account by its path and leaves inactive ones out (#1480).** On a journal entry and a memorized journal entry, same-named sub-accounts under different parents read alike, and inactive accounts were offered beside them. The list now reads `Rental One: Insurance`, in the chart's order, with active accounts only. A line already on an inactive account still shows it, marked "(inactive)".

**The first click on a line's buttons works while its long description shows (#1485).** With the cursor in a line's Description and its whole text showing under the box, the first click on a button of the document (Insert line above or below, Remove line, Split and the rest) could miss: the press moved the cursor out of the box, the text under it closed, the line shrank, the dialog scrolled back and the button moved out from under the pointer, so nothing happened until a second click. It showed most on an invoice after **Add job costs**, whose cost lines have long descriptions and land at the bottom with the cursor in one. The whole text now stays until the click is over and then closes, so the first click does what it says. Leaving the box with the keyboard closes it at once, as before.

**Alt+Shift+Enter and Alt+Enter work from a line's Item box after a click in it (#1486).** A click in a line's Item (or Account) type-ahead opens its list, and with the list open, Alt+Shift+Enter (Option+Shift+Return on a Mac) and Alt+Enter did nothing. Both now close the list as Tab does, keeping the line's item, and insert the line above or below. The keys are also known by the Return key itself, whatever a Mac's Option and Shift make it type.
**Quick Entry's Qty and Rate take four places, as the invoice form's do (#1484).** On invoice Quick Entry, a rate such as 10.005 or a quantity such as 1.005 was stopped at Save & Next by the browser's own bubble, while the New Invoice form takes both. Quick Entry's line now takes the same figures the invoice form does and saves them; its Tax Rate box no longer has a limit of its own that the invoice form's lacks, so a minus there gets SlowBooks Pro's sentence.

**Edit deposit shows the whole of each other line (#1487).** At a 1280-pixel window, the Amount column of Edit deposit's other lines sat past the dialog's right edge, so the table had to be scrolled sideways to see it. The dialog now opens wide, as the other dialogs with a line table do, and every column, Amount included, shows; in a narrower window the table scrolls inside the dialog as before.

**Books Check's open-accruals row is titled with the chart's name for 2010 (#1488).** After 2010 Accrued Job Costs was renamed, the row's sentence and lines used the new name but its title still read "Open accruals = Accrued Job Costs". The title and the row's account column now use the name in the chart, and so does the refusal when an item is pointed at that account ("would put its ... row out").
**Print on Windows draws a report's page footer, and the Financial Statements Pack's legend with it (#1483).** In the Windows window, and in a browser's Print, a report printed with no footer: no "<company> — page 1 of 3" at the foot of each page, and on the Financial Statements Pack no page legend ("See accountant's compilation report.", "No assurance is provided on these financial statements."). Save PDF and Print on the Mac were right. Print now draws the same footer as Save PDF on every report, and the pack's cover and accountant's report still print without one.

**The Financial Statements Pack says when a browser held its PDF (#1489).** Choosing the pack opens its PDF at once, and the dialog said it had opened even when a browser (Safari against Server Edition) held it as a pop-up. When that happens the dialog now says so and that Save PDF opens it. The desktop window opens it as before.

**Choose the installed app's icon (#1495, contributed by joshidell).** Settings → Company → **App icon** is a picker, for an administrator, that replaces the turtle on the home screen, the dock, the taskbar and the launcher of SlowBooks Pro installed as an app (Install app in Chrome or Edge, on a computer or on Android, and Add to Home Screen on an iPhone, an iPad or a Mac). The choices are the turtle (as before, and the default), the turtle on a dark square, a gray turtle silhouette on a dark square, the turtle in a Santa hat, the company logo (a PNG, JPEG, GIF or WebP logo; an SVG logo cannot be drawn) and icons the administrator uploads with **Upload your icon**: up to 10 of them, each a tile that can be chosen or deleted (with a question first), and deleting the one in use gives the turtle. An uploaded icon is a PNG, JPG, WebP or still GIF (the first frame of an animated one), at least 192 pixels on its shorter side (under 512 pixels is taken with a warning that it will look soft), square looks best, up to 5 MB; a phone photo stands upright by its orientation tag, and a HEIC or HEIF photo is refused with a note to export it as a PNG or JPG. **Icon background** (white, black or dark) is the color the see-through parts of the logo or an uploaded icon are drawn on, and it is used even when the image has none; an image of any shape is fitted whole, never cropped. The icons are drawn on the server: 192 and 512 pixels, a 512-pixel maskable icon with the picture inside Android's safe zone, and the iPhone and iPad's 180-pixel apple-touch-icon. Uploaded icons are kept in the company's own database, so a backup or a copy of the company carries them. Removing the logo gives the turtle when the logo was the choice. On a server with several companies the icon follows the company the page is signed in to (or the one its sign-in screen is for). A phone or a computer keeps one installed app, and one icon, for each server address, and an app installed before the change may need installing again to show the new icon; installing as an app needs https:// (or the computer's own address), not plain http://. The manifest and the icons are answered before a sign-in, at `/api/auth/app-manifest` and `/api/auth/app-icon/{192,512,512-maskable,180}`, since a browser fetches them with no session. The icons are fetched by the browser, usually without the sign-in: on the usual server of one company that is all they need. On a server that serves several companies, the page asks for the manifest with the session cookie (same origin), so it is the company the browser signed in to; a browser that asks without the cookie, and the icon files themselves where a browser fetches them without it, get the company the server was started for or the turtle, never another company's picture, and a ?file= naming a company other than the session's is answered as the turtle. The service worker, the "can't be reached" page and the desktop app keep the turtle. Under the picker a note says that an app already installed may need to be removed and added again to show the new icon: iPhone, iPad and Mac Safari keep the old icon until then, while Chrome, Edge and Android update it on their own, usually within a day.

**The amounts in a form's rows are refused in SlowBooks Pro's own words too (#1442).** The amount boxes in the rows of a table still carried the browser's own limits: a bill's lines and Bill Quick Entry's, the Discount and Apply columns of Record Payment and Pay Bills, Apply Credit (from a payment, a credit memo, a vendor credit or an invoice), a deposit's other lines, an in-kind gift's fair values, a register entry's split lines, Receive payment and Pay bills on a statement line, the schedule of values, a pay application's This period and Stored, a purchase order's To Bill and retainage release, an employee's opening year-to-date figures, an asset's depreciation already taken, Bill job costs on an invoice and a memorized bill. A figure finer than a cent, a minus where the rows take none, or one over its balance was stopped by the browser's bubble, or did nothing you could see in the desktop app, and several of these forms rounded a figure finer than a cent to the cent without a word. Each is now the app's amount box, with the calculator tape and the decimal-point preference, and Save says what is wrong at that row: the sentence ("Apply to 1001 is in whole cents; 10.005 isn't.") shows above the form's buttons and is read out, the row's box is marked invalid and has the keyboard, and the same sentence shows as a message; nothing is saved and the form stays open as typed. SlowBooks Pro also refuses such a figure with a sentence where it used to round it: a bill's line, a deposit's other line, an in-kind fair value, a split line, an amount applied from a statement line, a pay application's lines, a purchase order's This period and release, the opening year-to-date figures and depreciation already taken. Whole-cent figures save as they did.

**A sub's bill with its job on the lines shows its retainage as one row on the Retainage report (#1453).** A bill with retainage typed in by hand, whose job was chosen on its lines rather than at the top, showed as three rows: the bill on its job, the same amount under "No job: journal entries and other", and that amount again as released on the job. It now shows once, as retainage held on the bill's job (split by the money on each job when its lines are on more than one), with nothing under "No job" and nothing released. The job's Overview tiles and the dashboard's retainage tile read the same way. The totals and the Balance Sheet are unchanged.

**The Financial Statements Pack has an accountant's choices (#1446).** Under its Print and Save PDF, **Pack choices** adds the Statement of Cash Flows (accrual basis only), keeps or leaves out the Trial Balance, and adds a cover page, a basis line under each statement's title ("Income Tax Basis"), a legend at the foot of every statement page, and an accountant's report: a preparation prints "No assurance is provided on these financial statements." on each page, and a compilation prints the accountant's own report as a letter ahead of the statements, with **Use standard wording** to start it and `{company}`, `{statements}`, `{as_of}`, `{period}` and `{basis}` filled in when it prints. The choices are saved per company; with none chosen the pack prints as before, and the Accountant's Package is unchanged.

**The bill form's lines fit beside the vendor summary, or the summary moves below them (#1451, #1452).** At a 1280-pixel window, a bill with the vendor summary open drew its line table wider than the room beside the summary, so Amount and the line buttons sat past the visible edge until the table was scrolled sideways. The Account box now takes its column's width rather than the width of the longest account name, and wherever the lines still would not fit beside the summary, the summary moves below the form, back beside it when the window is widened. On a nonprofit's bill and journal entry, the Function box no longer runs a few pixels over the Split button beside it in Chromium on a Mac, where a click on Split's left edge landed on the Function box.

**Two small wording fixes.** The chart of accounts import's preview said a detail type "is a asset type"; it reads "an asset type" (and "an equity", "an income", "an expense"). On a nonprofit, the refusal to void an invoice by editing its status pointed at `POST /api/pledges/N/void`, which is no route; it names `/api/invoices/N/void`.

**A QuickBooks Online export with account numbers no longer fails its import over the A/R Aging Detail report (#1448).** With account numbers on, the export's receivable reads "11000 Accounts Receivable" and lands on 1100 Accounts Receivable here. When the report's carried rows did not add up to what the Journal leaves on it (a Deposit row, which is not carried over), the dry run passed and the import stopped with HTTP 500 after the chart and the Journal were written. The dry run now gives the sentence a receivable named as 1100 gets, naming the export's account and saying it is 1100 here, and the import writes nothing. The carry-over finds the receivable the way the chart import places it, and one it cannot find is a sentence before anything is written.

**Settings save again when a default account has been made inactive (#1449).** With the default pay-from account or the default deposit account made inactive after it was chosen, Save Settings refused the whole page ("Nothing was saved") until that choice was changed. The other settings now save, the default is left as it was, and a notice after "Settings saved" says it needs another account or None. Choosing an inactive account anew is still refused.

**The Recent screens menu closes as soon as a screen is picked (#1445).** It stayed open over the sidebar until the new screen had finished loading.

**A renamed 2010 Accrued Job Costs is named as the chart names it (#1454).** The Chart of Accounts' refusals to change or delete it, the reversal-date and Accounts Payable refusals on a job cost entry, and Books Check's own-accounts note still printed the default name after the account was renamed. Each now uses the name in the chart.

**On a journal entry, the sentence about a refused amount takes its own line (#1455).** On the journal entry form, Quick Entry, Bill Quick Entry, Edit Deposit and a memorized journal entry, it sat in the row with the totals and the buttons and squeezed "Save Journal Entry" onto three lines. It now sits above that row.

**Books Check: a row about an account's type reads "Needs a look" (#1456).** In "Accounts the app posts to on its own", an account of the wrong type holds no money, yet its Result read "Difference $0.00" and the summary "1 difference". The Result now reads "Needs a look" with no figure, and the summary counts it apart: "1 check needs a look".

**Server Edition: a company taken off the list no longer hangs the next company to open.** After a company file was taken off the served list, the first request that opened a company not yet open waited for ever: opening it read the company list, which gave up the removed company's connection under the same lock the open already held. Every later open then waited behind it. The open now finishes and gives up the removed company's connection on the way.

SlowBooks Pro 2.33.0 brings contacts on customers and vendors (#1231), a billing schedule on a job (#1090), billing job costs onto invoices (#1206), the Bank Accounts overview with bank feed setup in Settings (#1322), and a fiscal calendar of periods, with the Profit & Loss, report dates, last year's comparison, the dashboard, Analytics and budgets by period (#1504). Lists and forms work from the keyboard: a shorter sidebar (#1319), double-click and keyboard row selection on lists (#1317), one rule for Save buttons and the save key (#1316), and a line that goes in above or below any line of a document (#1411). The Features switches in Settings → Company turn off the areas a company does not use (#1320). Beside them: a cost code and cost type on a bank entry, a To review line and a bank rule, and Job Cost Detail by a cost type's default account (#1501); a bill's due date set on the form (#1496); the journal entry's Account box (#1502); Profit & Loss with a column per week (#1341); the Weekly Revenue card; installing SlowBooks Pro as an app from a browser, with a choice of the installed app's icon and an Install app section in Settings (#1495, #1498, contributed by joshidell); bank rules with an amount; the SimpleFIN accounts a company syncs and its first day; a job's Budget tab that lists the codes the job uses and keeps a budget on an inactive code (#1412, #1413); a default account to pay bills from (#1423); amount boxes that say why a figure was refused, on a form and in its rows (#1442); the Financial Statements Pack's accountant's choices (#1446); renaming an account the app posts to on its own (#1432); federal withholding for 2027 pay dates; a closed period that can warn (#1277, #1287); the discount on the printed invoice (#1009); invoices kept off online payment (#1295); deposit slips with an office copy (#1010); companies listed by name (#1384); Connect to AI assistant with Muse; Switch company waiting for an AI assistant's request (#1401); a Server Edition company open that no longer hangs; a document tax rate that is never empty (#1366); a QuickBooks Online import with account numbers (#1448); the bill form's lines beside the vendor summary (#1451, #1452); the Retainage report's rows (#1453); a report window that scrolls to its last row; the Features notes' wording; and smaller fixes (#1445, #1449, #1454, #1455, #1456). Opening a company file brings it up to 2.33.0, and a file 2.33.0 has opened does not open in 2.32 again, so make a backup before you update. It also carries everything in 2.32.1 through 2.32.4, listed below.

**A closed period can warn instead of refusing (#1277, #1287).** Settings → Closing Date has a new choice, **Without a password**: **Refuse the change** (the default, as before) or **Warn, then let it be saved**. With the warning on and no closing-date password set, a change dated on or before the closing date asks "Save the change anyway?" and is saved when you say yes; Cancel leaves it unsaved. A password, when one is set, is still asked for either way, and a stored password that can no longer be read still counts as one, so that period refuses and never warns. Only a signed-in person can confirm the warning: an API token or AI assistant always reads a refusal saying the change was not saved and that a signed-in person must confirm it in SlowBooks Pro, and no token can turn the warning on. Each save made past the warning is written to the audit log under its own source, apart from a password override, and the **Closing Date Exceptions** report (on screen, PDF and CSV, which gains a How column) says for each event whether it was made with the password or confirmed at the warning. Field tickets keep offering Void on a delivery or posted slip in a closed period that warns.

**A shorter sidebar (#1319).** The sidebar has six sections where it had eight, and nothing was taken out of the app. **Employees** and **Payroll** are under **Payroll & HR** with the rest of payroll. **Items & Services**, **Fixed Assets** and **Opening Balances** are under **Accounting**. **Migrate Data**, **Interoperability** and **CSV Import/Export** are under **System**. The Manage and Interop sections are gone, and Banking is down to Bank Accounts, Bank Rules, Make Deposits and CC Charges. **Recurring Invoices** no longer has an entry of its own: its schedules were already listed on **Memorized Transactions** (under Customers & Sales) with Enter now, Pause, Resume, Edit and Delete, and that page now has a **Recurring Invoices** link to the page itself, which says in turn where the rest of the schedules are. Every page opens at the address it always had, so bookmarks, Back, Recent and links keep working; `#/recurring` still opens Recurring Invoices, with Memorized Transactions lit in the sidebar. Keyboard shortcuts, what each role is offered, the nonprofit pages and every Fast Rack button (Recurring Invoices included) are as they were. A company that had hidden the whole Manage or Interop section in Settings → Sidebar keeps those pages hidden where they sit now, and Settings lists them one by one, unticked. A section that is still there and was hidden whole keeps hiding the pages it held before: with Payroll & HR hidden, Employees and Payroll stay shown; with Accounting hidden, Items & Services, Fixed Assets and Opening Balances stay shown; with Banking hidden, Fixed Assets, Opening Balances and Migrate Data stay hidden where they went; with System hidden, Settings, Migrate Data, Interoperability and CSV Import/Export show. Hide the section again in Settings → Sidebar to hide everything in it as it is now. A company that had hidden Memorized Transactions and kept Recurring Invoices shown gets the Memorized Transactions entry back, since it is now the way to Recurring Invoices; hide it again in Settings → Sidebar if neither is used.

**SlowBooks Pro installs as an app on a phone, a tablet or a computer.** A browser can now offer "Install app" (Chrome, Edge, Android) or **Add to Home Screen** (Safari on iPhone and iPad) for a SlowBooks Pro that is reached over `https://` or at `localhost`: it opens in its own window with the turtle as its icon, named SlowBooks, and no address bar. Reached at a plain `http://` address, such as a server's name on the office network, a browser does not offer installing, and the app works as it always has; put the server behind HTTPS ([tls-proxy-setup.md](docs/tls-proxy-setup.md)) or reach it over a VPN that provides it to install it on a phone. The app's service worker (`/sw.js`) keeps no copy of the books: it is network-only, stores only the "can't be reached" page and its icon (refreshed when an upgrade changes them), never a page, a report or an API answer, and when the server cannot be reached shows that page with a Try again button. The browser's own cache works as it does for any website, so what it has fetched can stay in it as it would in a browser tab; the app does not work offline. `/sw.js` is the one new address that answers without a sign-in, since a browser asks for it first; every `/api` address still needs one. On an iPhone or iPad the installed app is drawn to the screen's edges, with the top bar solid and below the status bar (iOS 26 blurs and fades a plain status bar), in the light and the dark theme; an app installed from Chrome or Edge, on a computer or on Android, keeps the stock top bar, and a browser tab looks as it did. The browser's bar takes the color of the top of the page, light or dark with the theme (the navy band in the iPhone and iPad app). The desktop app is unchanged: it does not register the service worker.

**An Install app button in Settings (#1498, contributed by joshidell).** Settings → Preferences has an **Install app** section that shows only where this browser can install SlowBooks Pro: in Chrome, Edge and Android Chrome it is an **Install SlowBooks Pro** button that asks the browser's own install question (the browser's address-bar icon and menu entry still work as before); on Safari on an iPhone or iPad it is the steps, "Tap Share, then View More, then Add to Home Screen." The section is about this browser, not the sign-in, so every role sees it, and it is not shown when SlowBooks Pro already runs as an installed app, once the browser reports it installed, in the desktop app's window, or at a plain http:// address (which cannot be installed). Nothing else changes: no new address, no setting, and the iPhone and iPad app's top band is as it was.

**Turn off the areas a company does not use (#1320).** Settings → Company has a new section, **Features**, with a box for each area a company may not need: **Estimates**, **Purchase Orders**, **Payroll & HR**, **Budgets**, **Fixed Assets**, **Reseller Permits** and **Foreign currencies**. Every box starts ticked, so an upgraded or new company looks exactly as before. Unticked and saved, the area leaves the window for every sign-in: its sidebar entries, its pages (opened by an address they say the area is turned off), its Fast Rack buttons, its results in Search, its cards in the Report Center and on the Home page, and the form fields that belong to it. Estimates takes the Estimate Closing Rate report and a job budget's Seed from an estimate with it; Purchase Orders the Open Purchase Orders card; Payroll & HR takes Employees, Payroll, Onboarding, Time Entries, Time Off, Benefits, Garnishments and the payroll sections of Settings, and leaves **Tax Forms** for vendors' 1099s and the year-end forms; Budgets the Budget vs Actual report (a job's own budget stays); Fixed Assets the Fixed Asset Reconciliation report; Reseller Permits its page, while a customer's page still lists any permit on file, which still counts as the exemption certificate; Foreign currencies the Currency and Exchange Rate fields on invoices, sales receipts and bills (a document keeps the currency and rate it has). Nothing is deleted, nothing already posted changes, and ticking the box again brings everything back. An area that holds records says what stays as soon as its box is unticked, before the save (the estimates kept, the pay runs that stay in the ledger), and the save says it again. **Foreign currencies** stays on while any invoice, bill or payment is in a currency other than the home currency, and says so. A construction company keeps **Estimates**, **Purchase Orders** and **Payroll & HR** on, since its contracts, commitments, field tickets and job cost labor are built on them; a choice made before the company type changed is kept for when it changes back. Only an administrator changes the boxes, and each change is in the audit log as every setting is. The API is unchanged, so connected AI assistants and integrations reach every area as before; `GET /api/settings/features` lists the boxes, and each is a company setting (`feature_estimates`, …) of "true" or "false". Classes, Job Costing and Sales Tax are not among the boxes yet: each is a field on nearly every form, and sales tax posts from a rate a hidden field would still apply.

**A discount has its own row on the printed invoice (#1009).** On an invoice's PDF and Print page, discount lines were netted into the Subtotal and an early-payment discount taken was counted in Paid, so a customer could not see the discount. With discount lines (lines on an item marked Discount or concession, or the item a QuickBooks Online discount came in on), Subtotal is now the amount before them and a **Discount** row takes them off ahead of Tax and Total, which is the same total the invoice form shows; an early-payment discount taken prints as its own **Early-payment discount** row above Paid, and Paid shows only what was paid. The figures add up to the cent: Subtotal - Discount + Tax = Total, and Total - Early-payment discount - Paid = Balance Due. Total prints as the larger, bold figure at the right. An invoice with no discount prints the same rows as before, and so does one whose only negative lines are a smaller scope, such as an accepted deduct alternate or a deductive change order on a pay application. A local `invoice_pdf.html` receives two new values for this, `line_discount` and `early_discount` (docs/local-templates.md).

**An invoice can be kept off online payment (#1295).** An invoice paid some other way, such as by check or through a payment system of the customer's own, can say **No online payment (no pay link)**: a box under **Online payment** on the invoice form, and `no_online_payment` on `POST /api/invoices` and `PUT /api/invoices/{id}`, shown in the API schema. Such an invoice has no pay token, so it has no public pay page and no checkout; reading or making its payment link (`/api/payments/payment-link/{id}`) answers 404, the same as an invoice that is not in the books; its emails carry no Pay Online link; and its view has no Copy Payment Link. A payment entered under Receive Payments or through `POST /api/payments` applies to it by its invoice id as usual. Ticking the box on an invoice that already had a link ends that link; unticking it gives the invoice a new one. While an online checkout opened for the invoice could still take a payment (still open at the provider, or paid there and not yet recorded), ticking the box is refused with a sentence saying so, and **Check Payment Status** on the invoice shows when it has finished. A pay application's invoice, which otherwise edits only its notes, can be switched too. Duplicate keeps the box, and a recurring invoice has its own for every invoice it makes. It is off by default, so every invoice already in the books keeps its link. Migration `c1295b4d6e8a` adds the column, false on every row.

**Double-click opens a row (#1317).** A double-click on a row of a list opens it, on every list whose rows have a way to open them: it does what the row's **View** button does, or its **Edit** button on a list that has no View (Items & Services, Bank Rules, the Chart of Accounts, Memorized Transactions), or **Details** on Employees. Invoices, Sales Receipts, Estimates, Credit Memos, Payments, Deposits, Bills, Purchase Orders, Vendor Credits, Expenses, the journal, pay runs and the lists in Settings all answer it, on the page and in a dialog. In a bank register a double-click opens the entry its memo link opens, whatever the memo says, and the Edit form of an entry made in the register itself; a completed reconciliation opens its report, under Banking → Reconciliations as in the Report Center; and a line of a transaction report opens the document its own link opens, for every sign-in, never the Edit form. A row's opener is one of its buttons, or a link the list names for it: a record whose name happens to read "View" or "Edit" changes nothing. A Collections row opens its invoice, as its invoice number's link does. Lists whose rows have no View or Edit button are as they were, and a double-click opens nothing there: Fixed Assets and Time entries. **A row can be selected from the keyboard alone.** Each list that selects rows has one Tab stop among them: its selected row, or its first row while none is. Tab reaches it, and the row draws the keyboard's gold ring; the Up and Down arrows move the selection and the stop to the row above or below, Home and End to the first and the last, and Enter opens the selected row as a double-click does. Tab from the row goes on into that row's own buttons and then on through the list as before, so a list's rows add one Tab stop, not one a row. A click on a row selects it and leaves the focus where the click put it, so Tab after a click goes on from the point clicked, as before; Enter then opens the row clicked, and an arrow, Home or End moves the selection and gives that row the focus. A list keeps its selected row while the focus is elsewhere, marked by a gold line over and under it, so it stands apart from the row under the pointer; in Windows High Contrast the selected row is outlined dashed and the focused row solid, in the system's highlight color. A double-click on a button, a link, a checkbox or a field inside the row is still that control's alone. Customers, Vendors, Jobs, Job Costs, In-Kind gifts and Classes open on a single click, as they did, are no Tab stop, and a job still opens on its own page. A row opens only what the sign-in may open: where a read-only sign-in has no Edit button, a double-click does not open the Edit form. **Vendor Credits and Credit Card Charges have a View button on every row**; the lists had no way to open a credit or a charge (a charge opens as its journal entry, at the charge's own address).

**A line goes in at any place, and a long description reads whole (#1411).** Every document line grid (invoices, estimates, sales receipts, credit memos, recurring invoices, bills, memorized bills, Bill Quick Entry, purchase orders and vendor credits) has **Insert line above** beside **Insert line below** on each line, so a line no longer has to be added at the bottom and moved up a step at a time. Each button is named by its line ("Insert line above, line 3") and has a key: **Alt+Enter** inserts a line below the line you are on and **Alt+Shift+Enter** one above it, from any field or button on the line (Option+Return and Option+Shift+Return on a Mac; the buttons' tooltips name the key). The keyboard goes to the new line's first field, the totals follow, and the order is saved, printed and reopened as shown. A read-only sign-in, a locked document and a payment application's invoice offer no insert, by button or by key. A new line starts blank: job costs billed on an invoice line, a bill line's purchase order line and a purchase order's received and billed amounts stay with the lines they were on. **A long line description can be read whole**: while its box has the keyboard and its words run past the box, the whole text shows under it, wrapped to the column, and follows the typing; the row's other fields stay level at the top, and the table never grows sideways, at any text size. With the pointer on a box whose words run past it, the tooltip shows them all. The box stays a one-line box, so Enter, Tab, the save keys and the amount calculator work as before, and nothing saved or printed changes. This applies to the line description on Enter Expense too. The wide line dialogs are up to 1348px wide, 24px more, to keep the line buttons on one row; in a narrower window the six buttons fold into two rows of three, and every column of a construction company's bill still shows at a 1264px window (its Bill? and Use tax headings have 2px sides and its amount box is at least 80px wide).

**A form opened while SlowBooks Pro is still starting stays open (#1425).** A form opened from the toolbar or a shortcut before the first page had appeared (while the company's settings, the sign-in and, in the desktop app, the update check were still being read) closed by itself the moment that page arrived, taking what was being typed with it. With **Automatically place the decimal point** on, the amount being typed was also cut short and its point placed in what had been typed so far: 12345 could leave the field reading $0.01. The first page now appears under the form, which stays open with its fields as they were and the cursor where it was.

**A bank rule's amount is refused in SlowBooks Pro's own words.** On the Bank Rule form, a minus in **Amount from** or **Amount to** (-25), or a figure finer than a cent (25.005), was stopped by the browser's own bubble ("Value must be greater than or equal to 0", "Enter a valid value") before the rule's own sentence could show, and in the desktop app Save did nothing you could see. The two boxes are now amount boxes like every other in the app, with the calculator tape and the decimal-point preference, and Save sends what was typed: the rule is not saved, the form stays open as typed, and the sentence ("A rule's amount is entered without a minus sign; pick Money out under Direction for money leaving the account.", "A rule's amount is in whole cents; 25.005 isn't.", or Amount from above Amount to) shows under the amount boxes and is read out, the box it is about is marked invalid and has the keyboard, and the same sentence shows as a message. Blank boxes still mean any amount and the same figure in both still means that amount exactly. A billing schedule's PO value and milestone amount boxes lose the same browser limits, so a minus or a figure finer than a cent there is refused with the schedule's own sentence too. **The same holds on every form that saves an amount (#1442).** Record Payment, Enter Expense (its amount paid and its lines), Write Off Balance, Take Discount on a payment and on a bill payment, a register entry, Transfer Funds, a bank account's statement balance and a reconciliation's, a payout's gross, a provider payout's net and fee, a credit card charge, a customer's credit limit, a sales receipt's fair value, Pay Sales Tax, a garnishment, an employee's pay rate, cost rate and withholding figures, a benefit's caps and balance, a fixed asset's price, salvage value and disposal proceeds, a job's contract amount, fee, cap and contingency, a job deposit, a pay application's retainage release and deposit applied, an allowance return, Allocate Overhead, a release from restriction, a journal entry and a batch payment: each amount box is the app's amount box with no browser limits, so a minus, a zero where an amount is wanted or a figure finer than a cent reaches SlowBooks Pro, and its sentence shows under the box it is about (or above the form's buttons when it is about no one box), is read out, marks the box invalid and gives it the keyboard, and shows as a message too; typing in the box takes it away. A required amount left blank says "Amount is required." the same way, in place of the browser's bubble. Nothing is saved on a refusal, and a figure that saved before saves as it did. SlowBooks Pro now refuses, with a sentence, a figure finer than a cent on each of these forms but the provider payout, which still rounds to the cent (before, most rounded it quietly) and a minus garnishment, retainage release, deposit applied, release from restriction or disposal proceeds, which only the browser's limit had stopped.

**Federal withholding for 2027 pay dates: Publication 15-T (2027).** The 2027 STANDARD and Form W-4 Step 2 checkbox schedules for single (and married filing separately), married filing jointly and head of household are in, from the IRS's final Publication 15-T (2027), dated Dec 2, 2026; the line 1g amounts ($12,900 / $8,600) are unchanged. Until now every 2027 pay date was refused for want of them. Now a pay run dated 2027 is figured when each employee's work and withholding state has its 2027 tables, or the employee has no work state, and is still refused by default, naming the states, when one has none yet; a refused run writes nothing. The refusal is not a dead end: the sentence says how to go on ("SlowBooks Pro does not yet have 2027 payroll tables for Georgia. To run payroll now, choose to figure Georgia with its 2026 tables; the choice is recorded on the run."), and the pay run form then shows a tick, "Figure Georgia with its 2026 tables", unticked. With the tick the run is made: the state's withholding, unemployment wage base and other state items come from the newest tables SlowBooks Pro keeps for it (2026's), and the federal figures stay the pay date's year. The run keeps the choice (a new `prior_state_tables` column on pay runs, in the run's API answer) and its view says "Georgia figured with 2026 tables (chosen when the run was made)"; the audit log gets an OVERRIDE row on the pay run naming who chose it and each state with its tables' year. A state that has the year's tables needs no tick and records nothing. The tick (`use_prior_state_tables` on the run's request) is a person's: it is not in the published API schema, and an AI assistant's request is told that a person must make the choice in the app. A pay date in a year with no federal schedules is refused as before, tick or not (#1590). A 2028 pay date is refused. The checkbox schedule for single carries the publication's own column C, which is a few cents a year off what its rounded bounds would add up to. The refusal sentence lists the years as "2025, 2026 and 2027". The states with 2027 tables, each from the state's own 2027 publication, are California, Colorado, Florida, Iowa, Kentucky, Missouri, Nebraska, Nevada, New Hampshire, Oklahoma, South Carolina and Washington, and now New York (the NYS-50-T-NYS (1/27) schedules, Paid Family Leave at 0.452% to $451.81, a $18,600 unemployment wage base), Pennsylvania (3.07%, the 0.07% employee unemployment contribution), Texas, South Dakota and Wyoming (#1392).

**Bill Quick Entry has Job and Cost Code columns (#1587, @wbumgardner-max).** When the company has active jobs, each line of Bill Quick Entry has a **Job** picker, and when it has cost codes, a **Cost Code** picker, between Account and Description. Both are optional. The bill posts them to the job's costs exactly as the full bill form does, and a bill whose lines all name one job carries that job on the bill. A company with no jobs or cost codes sees the form as before.

**Fixed assets: the register against its ledger accounts (#1588, @wbumgardner-max).** The fixed asset reconciliation, opened with **Register vs. Ledger** on Fixed Assets, now has a second table that puts each asset type's cost account and accumulated depreciation account beside the register: the register's amount, the ledger's balance and the difference, with net book value at the foot and the date depreciation in the register runs through. A difference is the ledger less the register, which points at an asset whose purchase is not posted, a journal entry made by hand, or depreciation not yet run.

**2027 payroll tables for thirteen more states (#1590).** A pay run dated 2027 is now figured in Alabama, Alaska, Arizona, Connecticut, the District of Columbia, Indiana, Maine, Michigan, New Jersey, Ohio, Utah, West Virginia and Wisconsin, each figure cited to the state's own publication, statute or agency page, for 30 with 2027 tables in all. A state's 2027 tables are either its 2027 publication or the withholding table it still has in force on January 1, 2027, with no end date, no year limit and no revision announced; Alabama, the District of Columbia, New Jersey, Ohio, Utah, West Virginia and Wisconsin are figured that way, so their withholding is the same as in 2026. What changed for 2027: Indiana withholds 2.90% (was 2.95%); Michigan's personal exemption is $6,100 (was $5,900); Maine's 6.75% bracket starts at $28,250 single / $56,500 married and its 7.15% bracket at $66,850 / $133,750, its standard deduction is $13,750 / $30,350, its exemption $5,450 and its 2% surcharge starts above $1,030,400 / $1,545,600; Maine's and Connecticut's paid leave stop at the 2027 Social Security wage base, $192,300; New Jersey's disability and family leave insurance are 0.24% each to $177,100 and its employee unemployment and workforce contribution stops at $46,400; Alaska's employee unemployment contribution stops at $56,900. The 2027 unemployment wage bases are Alaska $56,900, Connecticut $27,900, New Jersey $46,400 and Utah $52,700; Alabama $8,000, the District of Columbia $9,000, Indiana $9,500, Maine $12,000, Michigan $9,000 ($9,500 for an employer delinquent on its unemployment taxes), Ohio $9,000, West Virginia $9,500 and Wisconsin $14,000 are unchanged.

**Idaho payroll in 2027.** A pay run dated 2027 is figured for an Idaho employee. Idaho publishes no table per calendar year: the Tax Commission's percentage table (EPB00744, 07-23-2026, 5.3% over $16,100 single or head of household and $32,200 married, allowances worth $0) stays in force until it is revised, so it is the one for 2027 pay dates. The unemployment wage base is $61,500, from the Department of Labor's 2027 Notice of Tax Rate (#1590).

**Kansas payroll in 2027.** A pay run dated 2027 is figured for a Kansas employee. Kansas publishes no table per calendar year: the Department of Revenue's withholding guide (KW-100, Rev. 10-24, for wages paid on or after July 1, 2024) stays in force until it is revised, and the Department's Notice 26-11 says there is no rate reduction for tax year 2027, so its tables are the ones for 2027 pay dates (5.2% and 5.58%, a $9,160 personal exemption, $18,320 married, and $2,320 for head of household and for each dependent). The unemployment wage base is $15,700, up from $15,100, from the Department of Labor's employer rates table (#1590).

**Weekly Revenue on the dashboard.** A new card beside Monthly Revenue shows this month's income by Sunday-to-Saturday week, the first and last weeks clipped to the month. It reads income exactly as Monthly Revenue does, income dated later in the month included, so a month's weeks add up to its Monthly Revenue bar. A nonprofit sees it as **Weekly Revenue & Support**, as Monthly Revenue reads Monthly Revenue & Support; a contractor's card leaves the WIP schedule's entries out, as Monthly Revenue does, with the caption "Billed revenue by week; WIP adjustments are on the P&L". It is in the default layouts; a saved layout finds it under Customize. `GET /api/dashboard/weekly-revenue?month=YYYY-MM` gives any month's weeks.

**An import finds the top-level account for a plain name.** A QuickBooks chart can have a top-level account and a sub-account with the same short name, such as an Insurance expense and an Insurance sub-account under a payables account. A line of an IIF, Report CSV or categorized import that named plain "Insurance" could post to the sub-account, with the entry still balancing. A plain name now means the top-level account; with none, the one account of that name; and where only several sub-accounts share it, the import says the account was not found instead of picking one. Write the name as Parent:Child to reach a sub-account. An underscore or a percent sign in an account name is also matched as written.

**Receive payment and Pay bills from a To review line put the cursor in the customer or vendor box at once (#1406).** In a line's Match dialog, **Receive payment…** or **Pay bills…** opened its form but left the cursor on the button until the open invoices or bills had been read, so a key pressed meanwhile went to the button, and the cursor then jumped back to the box from wherever Tab or a click had taken it. The **Customer** or **Vendor** box now takes the cursor as the form appears, and the invoices or bills fill in below it.

**Pre-printed deposit slips: an office copy, and the layout as a file (#1010).** Settings → Check Printing → Deposit slips has **Print an office copy** (off by default): every figure of a deposit on pre-printed slips prints a second time on the same sheet, moved by the copy's own left/right and up/down offset (inches, −11 to 11; 0 and 3.5 by default, one generic slip's height below), for a slip whose office copy sits beside or below the bank's. **Save layout to a file** saves the layout, the office copy and the nudges, as they stand in the form, as a small JSON file, and **Load a layout file** (an administrator's) reads one back into the form, checked by the same rules as Save Settings: a file over 16 KB, one that is not a layout file, one with a key the format does not have, or one with a value out of bounds is refused with the reason. A loaded layout takes effect when the settings are saved. Through the API: `office_copy` in `deposit_slip_layout`, and `GET`/`POST /api/settings/deposit-slip-layout-file` (docs/banking.md).

**Renaming an account the app posts to on its own no longer splits it in two (#1432).** Several accounts are made by SlowBooks Pro the first time a feature needs them: Retainage Receivable and Retainage Payable, Use Tax Payable, Customer Deposits, Contract Revenue and the other construction accounts, the nonprofit net asset, In-Kind Contributions and Bad Debt Expense accounts, the cash-basis Unapplied Cash accounts, the Stripe, PayPal and Square clearing accounts, Merchant Account Fees, the job-costing Applied accounts and Job Costs, and an Opening Balance Equity made without its number. They were found by their name, so renaming one in the Chart of Accounts or by a chart import made the next posting create a second account under the old name and post there, and the Retainage report, the sales tax report's Use tax section, the WIP schedule's adjusting entry and Books Check's retainage rows read only the new one. Each is now remembered as that feature's account, so renaming it changes only its name: postings keep going to it and the reports keep reading it. A company from an earlier version needs to do nothing: the account the app was posting to stays the one it posts to, including an account you made yourself under the same name. An account that is empty can still be deleted, and is made again when it is next needed; one with postings is refused, as every account is. A company that already has two accounts from a rename in an earlier version keeps both as they are, and nothing is merged or moved. Books Check now says so in a row of its own, naming the two accounts, what they hold and the older one's balance, and that a journal entry can move that balance (there is no step that merges two accounts); it also names one of these accounts set up as the wrong type once the app posts to it, such as your own Use Tax Payable made as an expense, and says to change its Type in the Chart of Accounts.

**A document's tax rate is never empty (#1366).** Invoices, estimates, credit memos, recurring invoices, bills, purchase orders and vendor credits always keep a tax rate now. When a company file is upgraded, any of them whose rate was stored empty (written to the books by something other than SlowBooks Pro) gets 0, which is what 2.32.3 already showed for it; nothing else on the document changes. From then on the books refuse an empty rate, and a document saved without one gets 0. An edit through the API that sends a tax rate of `null` does what it did: on an invoice, estimate, purchase order or recurring invoice the rate becomes 0, and a bill keeps the rate it had.

**Clearing a tax rate on an edit takes the tax off the total.** Editing an invoice or a purchase order and clearing its tax rate set the rate to 0 but kept the old tax and total, and a posted invoice's journal still carried the old tax in Accounts Receivable and Sales Tax Payable. The tax, total and balance due are now worked out at no tax, exactly as when the rate is set to 0: a posted invoice is posted again at the new total, and an invoice already paid in full is refused, since its total would fall below what was paid. Estimates and recurring invoices already did this; a bill still keeps its rate when the rate is left empty on an edit.

**Connect to AI assistant works with Muse.** Muse, Meta's assistant, can now be connected to the books under Settings → Connections → AI assistants → **Connect to AI assistant**, alongside Claude and Grok.

**An employee's pay stub downloads from the self-service portal (#1426).** On the portal's Pay Stubs page, **Download PDF** answered `{"detail":"Not authenticated"}` wherever sign-in is on, because the link went to the payroll office's own download, which needs a SlowBooks Pro sign-in the employee does not have. The link now opens the pay stub as a PDF through the portal's own sign-in. Each employee gets only their own stubs, the ones the page lists; any other stub is not found. The payroll office's download is unchanged.

**An assistant's call no longer fails when the desktop app switches companies.** Switch company closes the window's server, and the next company's server opens the connection again; that new server did not know the assistant's session, so the first call after the switch was answered "Session not found" (a 404 and a JSON-RPC error) although the books it named were still connected. The connection now keeps the sessions it opened (a hash of each session's id, never the id, in `claude-relay-sessions.json` beside the connection file, readable by you only) and the next server of the same connection takes them up, so that call is served. A session the assistant ended, one unused for an hour, or one opened on an earlier connection is still not found, and Disconnect removes the file. Server Edition, which switches companies without restarting, is unchanged.

**Switch company waits for an AI assistant's request to finish (#1401).** On the desktop, Switch company stops the company's server and starts one for the next company. A request from an AI assistant that changes the books, cut off by the switch before its answer got back, could be sent again by the connection and made a second time on the next company's server (a customer, an invoice or a bill; payments and bill payments carry their own key and were already made once). Now the switch first waits for the assistant's requests running in the company to answer, 30 seconds at most, and the company list says "Waiting for the AI assistant to finish a request in the company you left…" while it waits. A request that comes meanwhile is not started there: the connection sends it again once the next company is open, and it is run once (a request that names a company that is not open is answered so, as before). A request still running after 30 seconds is stopped as before, and the list says so and asks you to check that its last change was made only once. When no request is running, Switch company is as quick as before. For the API: `POST /api/auth/window-closing`, which only the desktop app's own window can make.

**Bank Accounts shows every account at a glance, and bank feed setup is in Settings (#1322).** The Bank Accounts page lists each bank and credit-card account in a row of its own with its **Balance**, when it was **Last reconciled** (or Never) and how many lines wait **To review** (0 when none do); a row opens that account's register, by a click or from the keyboard, as its card did. Bank feed setup moved to Settings → Connections → **Bank Feeds**: connecting SimpleFIN or Mercury, the **Imports into** choice for each feed account, Reverse signs, Refresh accounts, Move this mapping to…, Update token…, Disconnect and Mercury's balance webhooks. A choice of account or of Reverse signs is saved as it is made, and a choice the books refuse (two feeds into one account) goes back to what is saved. The Bank Accounts page keeps what is done with a connected feed day to day, **Sync Now**, **Fetch older history…**, **Sync Mercury** with its date, Mercury's **Refresh accounts** and its live balances, shows each feed account and where it imports as text, and has a **Bank feed setup** link that opens the section in Settings; with no feed connected it says so beside the same link. Sync imports through the saved mapping for every sign-in. Setup is still an administrator's, a bookkeeper still runs the syncs, and the feeds' addresses in the API are unchanged. The page's heading now reads **Bank Accounts**, as the sidebar and Fast Rack name it, and so does its entry under Recent and every message that sends you there; the sidebar's Banking section and the page's address are unchanged. The name Bank Rules, the full-screen register, card charges and where a reconciliation starts are as they were.

**SimpleFIN: only the accounts you choose, and a first day for syncs.** Each company chooses what its bank feed brings in, in Settings → Connections → Bank Feeds: an administrator's **What syncs…** reads the accounts the SimpleFIN connection offers (balances only, saved nowhere) and shows a box per account with its name, bank and SimpleFIN account id, and a **Do not import lines dated before** date. Every request asks the provider for only the ticked accounts, and any other account in the answer is left out before it is saved, so a personal account on the same bank login never reaches the account table or the audit log; an account unticked leaves the table when you save, and one that imports into a SlowBooks account is set to not imported before it can be unticked. With every box ticked, every account syncs, one added later included. The first day is for books moved from another program whose last weeks are already entered: no request reaches below it, **Fetch older history…** skips the slices before it, and any line from before it is dropped. When the account list can't be read the dialog says so and the first day can still be saved. A company that chooses nothing syncs as before, and each company file keeps its own choices: nothing in the `.env` sets them. Connecting again or disconnecting clears the account choice (a new connection's ids are its own); the first day stays. Connecting asks the provider for balances only. For the API: `GET /api/simplefin/offered-accounts` and `POST /api/simplefin/limits` (an administrator's), and `only_accounts` and `not_before` in `GET /api/simplefin/status`. The settings are `simplefin_only_accounts` and `simplefin_not_before`; no migration.

**A default account to pay bills from (#1423).** Pay Bills opened with no account in **Pay From Account**, so the account had to be chosen on every run, and a run paid from the wrong one had to be voided and entered again. Settings → Connections has a new section, **Bill Payments**, with **Default pay-from account**: a picker of the accounts Pay Bills itself offers, the chart's active bank and credit card accounts. Pay Bills, from the Bills page or from a vendor's page, opens with it chosen, and it can still be changed for a run; Edit on a bill payment keeps the payment's own account. With none chosen Pay Bills opens on Select... as before, and so it does when the account chosen has since been made inactive or deleted (Settings then names it *(unavailable)* until another is picked). The setting is an administrator's to change, like the rest of Settings, and its changes are in the audit log. It saves through `PUT /api/settings` as `default_pay_from_account_id` (an account id, or `""` for none); an account Pay Bills does not offer, an inactive one or an id not in the chart is refused with a 422 and nothing is saved. It chooses where the form starts and nothing else: a bill payment sent to the API without `pay_from_account_id` still pays from Checking, and a payment already saved keeps its account. Enter Expense, the bank register and Pay Sales Tax keep their own starting account as they were.

**A job's budget on an inactive cost code stays on its Budget tab, and Save Budget keeps it (#1412).** A job's Budget tab listed active cost codes only, so a job budgeted on a code that was later made inactive lost that line on the tab, though its Overview and the job reports still counted it, and pressing **Save Budget** on that tab deleted the figure. The tab now shows an inactive code when the job has a budget on it, marked "(inactive code)", and its figures can be changed and saved like any other line; an inactive code with no budget on the job stays off the tab. `PUT /api/jobs/{job_id}/budgets` no longer deletes a hand-entered row on an inactive code just because the request left that code out; sending 0 for the code still clears it.

**Renaming 2010 Accrued Job Costs no longer stops its accruals (#1369).** The account could be renamed in the Chart of Accounts or by a chart import, and a nonprofit's 2010 "Accrued Grant Costs" was treated the same way when the company changed its type to business or construction. From then on the accruals waiting on it did not reverse on their dates, a new accrual was refused, and Books Check left out its Open accruals row, with nothing saying why. The account is now known by its number whatever it is called, so renaming it changes only its name. A company whose accruals stopped after a rename in an earlier version needs to do nothing: at the next start the accruals whose dates have passed reverse, and the account keeps the name it was given.

**Contacts on customers and vendors (#1231).** A customer or a vendor can hold any number of contacts beside its own email and phone, which stay as they are: the person who orders the work, the accounts payable desk, the owner, a vendor's sales rep. The customer's and the vendor's page has a **Contacts** section with **+ Add contact**: a first and last name, a title or role (a contact can be a desk with a title and no name), an email, a phone and a mobile, notes, and a **Primary contact** mark that puts one contact first. **Make inactive** keeps a contact who has left, shown as inactive, and **Make active** brings one back; no contact is deleted. A customer's contact also says what it **Receives**: **Invoices and estimates**, **Statements**, **Reminders and collection letters**. When one of those is emailed, the customer's own email stays the address it is sent to and each active contact that receives that kind of document gets a copy (CC). A customer with no email of its own is written to at its first such contact, the primary one if it is among them, and the others are copied; before, that customer could not be emailed a statement or a reminder at all. This applies to an emailed invoice or estimate, the statement batch, the monthly statement, payment reminders and collection letters. The Email Invoice and Email Estimate windows open with those addresses already in the recipient and CC boxes, and you can change either before sending. The search boxes on the customer and vendor lists also find a customer or vendor by a contact's name, title or email. The search box at the top finds one by an active contact's name, title, email, phone or mobile, listed after the customers and vendors matched by their own name and naming the contact that matched ("Harbor Supply · Contact: Avery Quill"); it opens the customer's or vendor's page. A phone or mobile is matched on its digits, so "5550142" finds 555-0142, and only when what is typed is written as a phone number with at least four digits, so a short number or a document number like INV-1001 does not list every contact whose phone holds it. A contact made inactive, or a contact of an inactive customer or vendor, is not found there, since that search leaves inactive customers and vendors out. Each contact added, changed or made inactive is in the audit log and in the customer's or vendor's Activity, and a read-only sign-in can read contacts and change none. For the API: `GET` and `POST /api/customers/{id}/contacts`, `PUT` and `DELETE /api/customers/{id}/contacts/{contact_id}` (DELETE makes the contact inactive), the same four under `/api/vendors/{id}/contacts` without the three `receives_` flags, `GET /api/customers/{id}/send-to?document=…` for who a document goes to, and `contacts` in every customer and vendor answer, and `contact` on a customer or vendor `GET /api/search` found by one of its contacts. An invoice or estimate emailed through the API with `cc` left out copies the contacts that receive it; a request that names `cc`, empty or not, sends to exactly that. Migration `c1231a7b9d2e` adds the `contacts` table; no row is made for any customer or vendor already in the books.

**A billing schedule: a customer's purchase order invoiced in milestones (#1090).** A job has a new **Billing schedule** tab, on every company type. It holds the customer's PO number, date and value and the **milestones** that value is invoiced in ("25% upon order", "25% upon drawing approval", "balance upon delivery"), each a percent of the PO value or a fixed amount. Each milestone has a **Taxable** box, off unless you tick it: a milestone's amount is before tax, as the PO value is, so a milestone's invoice line is taxed only when its box is ticked, and then the invoice adds sales tax on top of the milestone's amount (none for a tax-exempt customer or job, whose line is left untaxed; the **Invoice** button asks about the amount "plus any sales tax"). A milestone names what it waits on: an event, a date, or an event with the date it is expected. An event is yours to decide: **Mark complete** records the day it happened (so "the earlier of commissioning or 120 days after delivery" is marked on whichever came first), and a milestone with only a date is ready when the date arrives. A milestone that is **Ready to invoice** has an **Invoice** button that makes an ordinary invoice for that milestone alone, to the job's customer, with the PO number, the job and the milestone's description on it; the other milestones are left as they are. A milestone is invoiced once: a second try is refused and names the invoice, and voiding the invoice makes the milestone ready again, at its share of the PO value as it is then. A milestone's invoice keeps its lines, customer and job, the line's taxable state following the milestone (its dates, terms and notes edit as on any invoice), and a milestone is not marked complete on a day that has not come yet. The milestones may add up to less than the PO value but never more, so the schedule cannot bill past the PO; percents that add up to exactly 100 add up to exactly the PO value, the last one taking the odd cent (50% and 50% of 1,000.01 are 500.01 and 500.00). The tab keeps the running view: PO value, invoiced, paid, unpaid, ready to invoice and left to bill (invoiced and left to bill count milestone amounts before tax; paid and unpaid are what the invoices received and are owed, sales tax included), with each milestone's status (Pending, Ready to invoice, Invoiced, Paid) and its invoice. Editing the schedule never changes what was billed: a milestone on an invoice keeps its description, amount and Taxable box and cannot be removed, and a percent milestone not yet invoiced follows a new PO value. A job uses one billing tool: a job on a billing schedule takes no schedule of values and no pay applications, and a job billed by its schedule of values takes no billing schedule; each is refused with a sentence. On a job with a billing schedule a contingency is saved as a contract term and an approved owner change order moves the contract and the budget, and neither writes a schedule of values line; those lines are written if the billing schedule is deleted (and a schedule made after a change order wrote its line takes the line away). The tab lists the job's approved owner change orders that change the contract amount under the milestones, for reference: number, description, date approved and amount, each with an **Open** button that opens the change order (on the Change orders tab; as its PDF for a read-only or accountant sign-in, and outside construction mode, where there is no such tab). They are billed on their own invoices, and the tab says so: they are not in the PO value, invoiced, left to bill, paid or unpaid. A schedule whose milestones are all invoiced reads **Complete** (when the milestones add up to less than the PO value, the rest still shows in Left to bill and Not on a milestone); voiding one of the invoices takes it out of Complete, and it cannot be deleted while those invoices stand. The customer's PO document is attached to the schedule in the tab's **Attachments** panel, with the same roles as any document's files (a read-only sign-in opens it and attaches nothing), and deleting the schedule deletes it. A new dashboard card, **Ready to Invoice**, offered on every company type under **+ Add a card**, lists every milestone ready to invoice and not yet invoiced across all jobs, the longest waiting first, with the customer, job, PO number, milestone, amount and the day it became ready; each opens its job's Billing schedule tab. A job has one billing schedule, and a job with one is not deleted until the schedule is. Every change is in the audit log and in the schedule's Activity, where a milestone's row reads "Milestone: …", "Milestone added: …" and "Milestone removed: …"; a read-only sign-in reads the tab and changes nothing. In the API it is `/api/billing-schedules` (list, read, create, edit, delete; each schedule has a `status` of `open` or `complete`, each milestone its `ready_on`, and `change_orders` lists the approved ones) with `/milestones/{id}/complete`, `/reopen` and `/invoice`, the PO file at `/api/attachments/billing_schedule/{id}` and the card at `/api/dashboard/data?ids=ready_to_invoice`: 8 new operations on 5 new paths. Two new tables, `billing_schedules` and `billing_milestones` (migration `c1090b5d7f9a`); nothing already in the books changes.

**On a nonprofit, a grant's billing schedule holds its grant agreement and names the award.** The Billing schedule tab of a nonprofit's grant reads **Award number**, **Award date** and **Award amount** where a business reads PO number, PO date and PO value ("Billing schedule · Award 4410"), and its tiles, Complete badge, captions, footer and placeholders ("Year 1 payment", "Interim report accepted") follow; the empty tab says a billing schedule holds a grant agreement, and the Attachments panel asks for the grant agreement. The server's refusals say "more than the award amount" and "The award amount is more than zero", and a milestone's typed description and event are quoted exactly as typed in every sentence about it. Milestones keep their invoice words, since each is billed on an invoice that prints as INVOICE; that invoice prints the award number as **Award #:** where every other invoice, a nonprofit's program fee included, prints **PO #:**, and the invoice form and view label the field **PO / Award #** on a nonprofit. The schedule's Activity reads Award number and Award date. The grant's Overview reads **Award**, **Award remaining** (the award amount less the grant's actual cost to date, whatever Period is chosen, red when the cost passes it, in place of Margin) and **Billed vs award**, and the grant's edit window **Award amount**, with grant examples as its placeholders. **Bill grant costs (N)** opens the form with **This is a pledge** clear, so billed costs go to the donor on an invoice, and its tooltip says so. A cost's "billed on" badge names the pledge or invoice it is on, the grant page's remaining "job" sentences say grant, and the Ready to Invoice card's PO column reads **Award #**. No API, database or export name changes, and a business or construction company sees the same words as before.

**A job's Budget tab lists the cost codes the job uses (#1413).** The Budget tab listed every active cost code in the company, so a company that changed how it codes jobs saw the whole list, old and new, on every job. It now lists only the codes that carry a budget figure on this job (an inactive one marked "(inactive code)"), with **Add a code** under them: pick an active code and press **Add**, and its line appears in code order with the keyboard in its Budget cost box. **Add all active codes** puts every active code on the tab at once, as before. A job with no budget by code yet says so and offers the same picker; a company with no active codes is pointed to Settings → Cost Codes. A code added and left blank saves nothing. Estimate, locked and change-order lines, the cost-type lines and the whole-job line work as before. The Budget cost and Est. revenue boxes of each code's line now name the code for a screen reader.

**Bill job costs (#1206).** A bill line or an expense line marked **Billable** on a job can now be put on that customer's invoice, and the books know which costs have been billed. On the invoice form, **Add job costs (N)** shows while the customer (or the job chosen on the invoice) has billable costs waiting; it opens **Job costs to bill** inside the form: each cost with its date, vendor, document, account, memo, cost and what is already billed, a tick, and a **Bill now** amount that starts at what is left, so a cost can be billed in part and the rest left for a later invoice. **Markup %** is added into each line's rate; tick **Markup on its own line** and the costs go on at cost with one markup line per job. **Add selected costs** (in every company type) makes one line per cost on the cost's job, on the bill line's own item or the item picked under **Bill on item**. Saving the invoice records each cost as billed for that amount: it is offered again only for what is left, removing the line or voiding the invoice lets it go, and a duplicate of the invoice bills no cost. Nothing extra is posted: the line posts to its item's account as any invoice line does. While a cost is billed, its bill or expense cannot be voided (or the expense changed), and editing the bill keeps the billed line billable, on its job and at no less than what is billed; each is refused in a sentence naming the invoice. The job page marks a cost **billed** or **part billed** and has **Bill job costs (N)**, which opens a new invoice for the job with the costs ready; the new **Unbilled Job Costs** report (Reports → Jobs, every company type; Print, PDF and CSV) lists what is waiting per customer and job as of a date, and **Job Profitability** gains an **Unbilled** column with a total (on screen, Print, PDF and CSV): each job's figure from Unbilled Job Costs as of the report's end date, counting costs dated before the start date that are still waiting, so a job with nothing else in the period can show for that alone, and reading voids as they stand today (a bill or invoice voided since counts as if it never existed); an invoice's Activity says which costs it billed and which it let go. Settings → Sales documents → **Bill job costs** holds the item for billed costs, the item for markup and the default markup percent, all empty until you set them. A nonprofit reads all of it in its own words: **Bill grant costs**, **Add grant costs (N)**, the **Grant costs to bill** panel, **Unbilled Grant Costs** (saved as `unbilled-grant-costs_…` with Donor and Grant columns), the Activity lines "Grant cost billed" and "Grant cost no longer billed", and the refusals. Through the API an invoice line carries `billed_costs` (`bill_line_id` or `transaction_line_id`, `amount`, `markup_pct`); `GET /api/jobs/{id}/unbilled-costs` and `GET /api/reports/unbilled-job-costs` list the costs; an edit that resends an invoice's lines without them is refused (409 `billed_costs_missing`) unless it sends `release_billed_costs: true`, so an older client cannot let costs go by accident. Not in this release: costs in another currency, plain card charges, journal and job cost entries, and billable time. Migration `c1206a3f5d7b` adds the `invoice_line_costs` table; no existing row changes.

**Save buttons read the same on every form, and Ctrl+Enter saves (#1316).** The main button on a form now reads **Save** and the thing being saved, whether the record is new or being changed: **Save Customer**, **Save Vendor**, **Save Item**, **Save Invoice**, **Save Bill**, **Save Payment**, **Save Estimate**, **Save Purchase Order**, **Save Journal Entry**, **Save Account**, **Save Bank Account**, **Save Bank Rule**, **Save Employee**, **Save Contact** and the rest; the Create/Update, Add/Update, Record/Register and Post wordings are gone (a new SimpleFIN token's button is **Save Token**; Transfer Funds reads **Save Transfer**, an inventory adjustment **Save Adjustment**, an in-kind gift **Save Gift**, a job cost **Save Job Cost**, a fund allocation **Save Allocation**, a release from restriction **Save Release**, a fixed asset's purchase **Save Purchase**, and the Opening Balances page **Save Opening Balances**), and a button that read only "Save" names its record (**Save Deposit**, **Save Statement**, **Save Fund**). The construction screens read in title case like the rest: **Save Ticket**, **Save Change Order**, **Save Pay Application**, **Save Contract Terms**, **Save Schedule of Values**, and a job cost's accrual **Save Date**, and so do three that read in sentence case elsewhere: an employee's **Save Opening Balance**, Set your password's **Save Password** and Mercury's **Save Webhook Secret**. **Save & New** is on the forms people enter in runs: New Customer, New Vendor, New Item, New Invoice and Enter Bill now have it beside the main button, as Record Payment and Enter Credit Card Charge already did. It saves the record and opens a fresh form of the same kind; on New Invoice and Enter Bill the fresh form starts on the date just used, as Record Payment and Enter Credit Card Charge already did, and nothing else carries over; a form opened to change a record has no Save & New. **Ctrl+Enter (⌘Return on a Mac) saves on every form**, from any field, a notes box included, through the form's main button. **This key changed on Record Payment and Enter Credit Card Charge**: there Ctrl+Enter pressed Save & New (since #1006 and #1011); it now presses Save Payment and Save Charge, as on every other form, and Save & New is a button with no key. On a Mac, ⌘Return and ⌘S do what Ctrl+Enter and Ctrl+S do, everywhere those work, the two Quick Entry screens included (their Save & Next now answers ⌘Return), and Ctrl still works there too; the tooltips and the Quick Entry screens name the key your system uses (⌘Return on a Mac, Ctrl+Enter elsewhere). It saves from a type-ahead picker (customer, vendor, item, account) too: with the list closed it saves as from any other field; with the list open it takes the highlighted name first, waits for what that name fills in (an invoice's terms and due date, a payment's open invoices), then saves; with words typed that match no name it saves nothing and leaves the picker open with the words in it, so a form is never sent with a choice the box no longer shows. **Plain Enter no longer saves a record**: Enter belongs to the line in a form with line items and breaks the line in a notes box, and a save there could post a half-finished document. On a form whose main button reads **Save** and its thing (or **Void and Replace**, on an edit opened from a report line), Enter in a field now stays where it is, or moves to the next field when *Enter key moves between fields* is on, and from the last field it moves to the main Save button instead of saving (a second Enter presses that button, as Enter on any button does; a notes box that is the last field keeps its new line, and New Invoice, Enter Bill, Enter Credit Card Charge and New Customer end in a notes or memo box, so there Enter stops in that box and Tab goes on to Save); Enter on a button still presses that button, so Tab to Save and Enter works as before. **A form whose main button says something else is sent by plain Enter, as before**: which kind a form is, is read off its main button. These keep Enter: Pay Bills (Pay Selected Bills), Pay Sales Tax, a customer statement's Generate PDF, Begin Reconciliation, Import Bank File (Preview Import), Import Chart of Accounts (Preview), CSV import (Import), Import Assets from CSV, Import opening balances (Preview), Run Depreciation, Dispose Asset, Write Off Balance and Write Off Balances Under an amount, Apply Credit (on an invoice and on Record Payment), Apply Batch Payment, Take a discount (on a bill and on an invoice), Email Invoice and Email Estimate (Send Email), Void Estimate, Allocate a Cost Across Jobs, Approve change order, Return unspent allowance (Make change order), Enter a memorized transaction (Enter), New PTO Request (Submit Request), Enroll Employee in PTO Policy, Calculate Payroll, Run Analysis, a bank line's Receive payment or Pay bills, the bank connection forms (Connect Mercury, Sync Mercury, Mercury's webhook signing secret, SimpleFIN's Connect and Update SimpleFIN token, Use this account, Fetch older history, Move this mapping), Send to accountant (Make the copy), Open accountant's copy, Apply accountant's changes (Preview), a sign-in's end date (Set the end date), New Company (Create Company), a payout from a payment provider's clearing account (Record payout, in the bank review queue and in Settings), Record deposit on a job's payment applications (Record), Invite your accountant (Create the invitation), a sub order (Create sub order), Restore a backup, the encryption dialogs (Encrypt the company file, Remove the encryption, Make a new recovery key), the closing-date password (Make this change), and the three whose button reads Save but which ask one thing rather than save a record, so they are marked as prompts: Set your password, Update SimpleFIN token (Save Token) and Mercury's Save Webhook Secret. Ctrl+Enter sends those forms too. Not changed: the two Quick Entry screens keep their own Save & Next key (Ctrl+Enter, or ⌘Return on a Mac as above, which no longer also fires from a dialog open over them), the register's new-entry row (Enter posts it), sign-in, Ctrl+S (which now also answers ⌘S on a Mac), and the buttons that do something other than save a record, which keep their verb: Pay, Apply, Write Off, Take Discount, Send Email, Import, Preview, Allocate, Approve, Enroll, Submit Request, Make change order, Record payout, Record, Create Company, Create the invitation, Create sub order, and Void and Replace on an edit opened from a report line, which says what that save does.

**Profit & Loss by week (#1341, PR #1342).** The P&L's Columns choice has **Week (Sunday–Saturday)** beside Month and Quarter (`columns=week`): a column per week, the first and last clipped to the dates asked and each named by its own dates ("Mar 29–Apr 4, 2026"; a week across New Year names both years, "Dec 28, 2025–Jan 3, 2026"), with the Total column, drill-down, saved reports, the PDF and the CSV as for months.

**The notes under the Features boxes agree with their count.** The sentence under a box in Settings → Company → Features says "1 estimate stays as entered and shows again" and "2 estimates stay as entered and show again" (it said "shows" for several), "1 purchase order (1 still open) stays as entered and shows again" (it said "stay" and "show" for one), and a list of budget years reads "2026 and 2027" (it read "2026, 2027").

**Companies are listed by name (#1384).** The company picker, the Companies page, the sign-in screen's and the topbar's company choice on a server serving several companies, and `GET /api/companies` list companies A to Z by name, case ignored, where they were in the order they were made. The company open now is marked as before, and the company that opens at start is the same one as before (the last one opened).

**Apply rules on an account's To Review, and Apply Rules Now says what changed in each account (#1577).** An account's To Review has an **Apply rules** button that runs the bank rules on that account's lines only, and saving a rule from **Rule…** on a statement line now runs the rules on that line's account only, where both ran on every bank and card account. **Apply Rules Now** on Bank Rules still runs on every account, and its message says how many lines changed in each ("Categories changed on 7 lines: 4 in Checking, 3 in Visa.") or that no categories changed. Rules still name no account. Apply rules is not offered to a read-only or accountant sign-in. `POST /api/bank-rules/apply` takes `bank_account_id` and answers with `accounts`, the lines changed in each.

**A bank rule run never replaces a category you picked, and deleting or changing a rule takes back what it set (#1578).** A statement line in To Review now remembers whether its category came from a bank rule. **Apply Rules Now**, the run after a rule is saved from **Rule…** and the run after every import and sync fill a line that has no category and keep a category a rule set in step with the rules, but no longer replace a category picked in the line's list. Deleting a rule takes the category it set off the lines still waiting in To Review (another rule that matches fills them again); editing a rule runs it again, so the lines it no longer matches lose its category and the ones it now matches get it; turning a rule off does the same as deleting it. Lines already added to the books keep their category. Apply Rules Now says on how many lines the category changed, where it said "Matched N of M unmatched transactions" and counted replaced picks too. Lines categorized before this version are treated as picked by hand, so no rule run replaces them. The API's statement lines carry `category_rule_id`, and deleting a rule answers with `lines_changed`. Migration `e7b3c1d9a5f2` adds the column.

**An OFX or QBO file sent with no line breaks imports (#1579, @mseanbonner).** A bank download that arrives as one long line, header included, was refused with "That file isn't a bank statement this can read". The header's line breaks are put back before the file is read, and every transaction comes in. A file that already has its lines, an OFX 2 file and anything else are left as they were.

**Direct deposit splits: the amount or percent can be entered and changed (#1572, @wbumgardner-max).** An employee's direct deposit could already be split across accounts, but the employee portal and the employee's Bank Accounts had no box for the fixed amount or the percent, so a split saved as $0.00, and neither had a way to change one. Both now take the amount and the order, and a split can be changed later without typing the account numbers again. Refused with a sentence: a fixed amount or percent of zero, percents adding past 100%, a second Balance Remaining account, and, in the portal, removing the Balance Remaining account while a split still needs it. The employee window also shows each account's last four digits again.

**The audit log names the employee for a change made in the employee portal.** An employee's own changes in the self-service portal were written to the audit log as "system". They now read "employee: <first and last name> (portal)", words no SlowBooks Pro sign-in can have, so they are never mistaken for a staff user: adding, changing and removing a direct deposit account, saving the W-4 and address, and asking for or withdrawing time off, by the portal's own pages and by an emailed link. The name comes from the employee the portal sign-in belongs to, never from what the page sends, and it replaces a staff sign-in the same browser may also carry. Who may read these rows is unchanged: the employee and payroll rows are an administrator's.

**Bank rules: a description pattern as well as a payee (#1576, @mseanbonner).** A bank rule can also read a statement line's description, the text the bank prints beside the payee. The Bank Rule form's Description box under Look for offers **AND description** (both must match) or **OR description** (either may), where any is the payee alone, with a description pattern and its own match type; joined to the description, the payee pattern may be left blank. A city that bills several meters under one payee prints the meter only in the description, and a rule for each meter now tells them apart, each with its own category and class. An amount still has to match whichever patterns do. The form is grouped into Look for and Change to, the Bank Rules list shows each rule's patterns under Look For, and Rule… on a statement line names the new rule by the line's whole description. The vendor form's bank-feed rule leaves a rule that reads the description as it is. The API takes `description_pattern`, `description_rule_type` (contains, starts_with or exact) and `description_join` (none, and, or).

**Bank rules and To Review: four small fixes (#1575).** A rule whose Description is **any** keeps no description pattern: text left in the hidden box (a `*` refused under AND, say) was saved with the rule and came back when AND or OR was chosen again; the form and the API now drop it, and a rule stored that way before shows none and loses it on its next save. Choosing AND or OR in the Description box no longer moves the keyboard to the pattern box, so arrowing through the box (which changes it at once on Windows) stays on it; a refused Save still goes to the box it is about. Apply rules on an account's To Review and Apply Rules Now name an account the same way, by its name in the chart as Banking shows it (Apply Rules Now used the bank feed's own name). In To Review, emptying a category box and leaving it with Tab clears the category, as leaving it with a click did, where Tab brought the old category back; any type-ahead box with a blank choice does the same. Placeholders in the light theme ("blank = any payee", "Pick a category…") use the app's light text color, 5.2:1 on the field, in place of the browser's grey.

**Bank rules: an amount as well as a payee.** The Bank Rule form has **Amount from**, **Amount to** and **Direction** (Money out, Money in, or either). A rule with an amount matches only lines whose payee and amount both fit, the amount compared without its sign to the cent: the same figure in both boxes is that amount exactly, and one box alone is no limit the other way. One merchant's monthly plan and its one-off purchases can now go to different accounts. A negative amount, a figure finer than a cent, or an Amount from above the Amount to is refused when the rule is saved; a line with no amount comes in uncategorized rather than misfiled, and rules without an amount work as before. The Bank Rules list shows an Amount column once a rule has one.

### v2.32.4 — The audit log's employee and payroll rows are an administrator's to read

**The audit log's employee and payroll rows are an administrator's to read.** The audit log keeps a copy of every record it sees change, an employee's and a pay run's among them, and a bookkeeper's or an accountant's sign-in or token could read those copies in the Audit Log, though the records themselves are kept from it. For anyone but an administrator, the Audit Log, its table list, the Accountant's Package's audit file and the Closing Date Exceptions report now leave out the rows of the employee, payroll, benefit, garnishment, onboarding and tax-form tables, and the rows of an employee's documents (a W-4, an I-9). An administrator reads them as before.

### v2.32.3 — A document with an empty tax rate opens, a job's page keeps up with its tabs, a phone-width window fits, and every AI assistant tool states its types

**A document with an empty tax rate opens (#1366).** An invoice, estimate, credit memo, bill, vendor credit, purchase order or recurring invoice whose tax rate, total or balance was stored empty (books written to by something other than SlowBooks Pro, or an old import) could not be listed or opened: the list answered with an error. An empty rate, total or balance now reads as 0, the document opens and lists, and a copy made from it is stored at 0. On the Credit Memo form such an invoice is listed under For Invoice again, and picking it sets the tax rate to 0; a credit memo made through the API for it, with no tax rate given, takes the company's default rate.

**A job's page shows what was just done on another tab.** After a change order was approved or a pay app was billed on a job's page, its Overview tab kept the revenue, cost and contract sum from before until the page was opened again. A tab opened from another now reads the job's figures again.

**Connect to AI assistant: every tool says what kind of value each of its settings takes.** Two of the general tools, the ones that create and update through the API, described their request body without saying it is an object or a list, which an assistant's directory checks for. They now say so, and a body of another kind is refused with a sentence before anything is sent.

**On a phone-width window the sidebar starts hidden and can be opened, and the top bar fits.** On a window 700px wide or less the Hide sidebar button was not offered and `[` did nothing, so the 200px sidebar took half a phone's screen for good; the button and `[` now work at every width, the choice kept per computer as before. On a phone-width window the sidebar now starts hidden, from the first paint, and once someone opens it there it stays open; a wider window starts with it shown, as before. And at about 393px the top bar was some 30px wider than the window, because the company's name and the search box would not shrink below 110px and 84px: Sign Out sat partly off the right edge and a phone's browser zoomed the page out. At 700px and under the name shrinks to 40px and the search box to 64px, and the bar fits down to 360px.

### v2.32.2 — A nonprofit's documents are named by what they are, and a report window scrolls to its last row

**A nonprofit's grant page and invoice form name each document by what it is.** On a grant's page, the header button "New Pledge" opened the form with no grant chosen. It now reads **New Pledge or Invoice**, since the form makes either, and opens with this grant chosen. On a nonprofit the form was titled "New Pledge" or "Edit Pledge", its Save button read "Create Pledge" or "Update Pledge", and its toast said "Pledge created" or "Pledge updated", whether or not **This is a pledge** was ticked. The title, the Save button and the toast now follow the box, and so do the form's sentences that name the document: the note under the form ("Creating this invoice posts it to the books now"), the question asked before saving a document that adds up to $0.00, and the question asked when the document would put a customer over their credit limit. The title, the Save button and the note change as soon as the box is ticked or cleared: an unticked document is an Invoice everywhere the form names it. The window that opens a saved document was titled "Pledge #1042" with **Email Pledge** and **Void Pledge** buttons, even for a document that prints INVOICE; its title and those two buttons now name the document as its printed page does, Invoice or Pledge. On a grant's Cost Detail and Transactions tabs every invoice was listed as "Pledge", even one that prints INVOICE; each now shows its own name, Invoice, Pledge or Donation Receipt, as its printed page does, and a sales receipt entry reads Donation. The job picker's empty choice reads "— No grant —" on a nonprofit. The rows of `GET /api/jobs/{id}/transactions` and of the cost tree carry a new `doc_label` field with that name for an invoice, and none for any other row. These name one document the same way too: the questions, titles and messages of Void, Mark Sent, Duplicate, Email, Apply Credit, Take a discount and Write Off, and Receive Payments' line and refusal when an Apply amount is more than its balance (a Donation Receipt is no longer emailed as a "Pledge"); the refusals when it is voided twice, edited after a void, emailed with no address, reminded once it is closed, linked to a purchase order after a void, paid online after it is paid or void, or given a payment, batch payment or credit that is not its donor's or is more than it owes; its Activity; and the Source and Type of its lines on the General Ledger, an account's drill-down and register, the Journal view, Reclassify Transactions and P&L Detail (screen, PDF and CSV), whose rows carry the same `doc_label`. The Donations window titles a receipt "Donation Receipt #1021", as it prints and as the same receipt reads at its own address, where it said "Donation #1021"; its Void button reads **Void Donation Receipt** and the toast when one is recorded names the Donation Receipt. The document's own name is also on the printed credit memo's "For Invoice #:" line, the online payment page's title, heading and paid-in-full line, the Sales by Item drill-down's rows, the $0.00 question of Quick Entry and of Enter Donations, the credit-limit question when an estimate is converted, a credit memo's Edit form, and the refusals that name it when its date is in a closed period (an estimate's conversion too), its discounts come to more than its other lines, another donor's grant is on it, a grant it carries is moved to another donor ("1 invoice and 1 pledge"), a credit applied is more than it owes, or a purchase order already fills it, does not fill it, or is linked to a donation receipt. Every sentence that said "an pledge" now reads "a pledge": the note over a donor's credits in Receive Payments, the keep-as-credit box, the refusal when a payment is not applied, the credit note on a pledge's window and a payment's line on the donor statement among them. A business or construction company sees the same words as before.

**A credit memo's Edit form shows its original document by number.** When the invoice or receipt a credit memo was made from was no longer open (paid, or a receipt), the form's "original" box showed it by an internal number ("Invoice #20" for 1020). It now shows the document's own number, on every company type.

**A nonprofit's grant screens and its register say grant, not job.** Several places a nonprofit reaches from its own menus still said "job". On Banking → To review, the grant picker on each line had "— No job —" as its empty choice; it now reads "— No grant —". A grant's Cost Detail tab with nothing budgeted or posted said "Nothing budgeted or posted to this job yet." and "Tag a bill, expense, time entry or job cost entry to it"; it now says "this grant" and "grant cost entry". The grant's empty Transactions and Time tabs now say "Nothing posted to this grant in the period." and "No time entries tagged to this grant. Pick the grant on a time entry to bring labor cost here." An empty Grant Cost Entries list says "No grant cost entries yet.", a donor with no grants says "No grants. A grant is a project for this donor — pledges, bills, expenses and time can be tagged to it.", and Grant Budget vs Actual says "No grants" when there are none. A grant that will not open (a link to one that was deleted, for example) links "Back to grants". A Grant Cost Entry now posts its entry as "Grant cost JC-000001 - …" (a line with no description of its own reads "Grant cost"), and the reversal of an accrued one as "Reversal of accrued grant cost JC-000001 - …", so the register reads the nonprofit's word. The rest of the grant screens say grant too: a donor's list is headed "Grants (2)"; on Grant Cost Entries an allocation's row reads "2 grants (allocation)" and its window "allocation across grants", the form's grant box starts at "Select a grant…", Allocate with no grants says "No active grants", and Void asks "Void this grant cost entry?". A grant's Time tab has "Post to grant" and "Post 2 approved entries to this grant", and a refusal there names the grant; its Budget tab marks an estimate "(this grant)" and has a "Whole grant" row; its Cost Detail's whole-grant row and hover text, the list's Actual column hover, the grant form's Sales tax hover and the exemption badge say grant. An estimate's Accept question and message say "grant budget". Grant Budget vs Actual says what is "grant-to-date", Past customers' date boxes and columns read "Last grant" and "First grant", and the Banking bar's message reads "Choose a category, fund, grant or name". The Bill? column's hover on bills, expenses and memorized transactions, an employee's grant cost rate, a benefit's burden routing, a pay run's grant cost entry link, the Cost Types notes and message in Settings, the dashboard's Grants: Budget vs Actual total row, the seeded-accounts note on the chart of accounts and the QuickBooks import's Customer:Job note say grant as well. So do the warning under a donor when an exempt grant's certificate is missing or expired ("…for the grant Literacy…"), the note on a reconciled entry in Banking and Journal Entries ("…fund and grant can still be corrected"), Reclassify Transactions' reasons a line stays, the QuickBooks time report import's notes about the Grants list, the invoice CSV import's refusal of a grant the donor does not have, and a refusal to void a grant cost entry twice. Saved as PDF or CSV, Grant Income & Costs, Grant Budget vs Actual, a grant's Cost Detail and Past customers carry the same words in their titles, columns and file names; Export Grants saves grants.csv with Donor and Grant columns, and the Bills and Donations exports name their Fund and Grant columns. Grant Cost Entries and their refusals name the 2010 account as the chart names it. When a nonprofit's chart has no 2010 account and its first accrued grant cost makes one, it is made as 2010 Accrued Grant Costs, the name the form offers, and a 2010 added back by hand or by a chart import may take that name too; a 2010 account already in the chart keeps its name. Entries posted before keep the words they were posted with. A business or construction company sees, posts and saves the same words as before.

**A report window scrolls to its last row.** Profit & Loss by month or by quarter, P&L by Class and P&L by Job show a grid in the report window, under the report's filters. On a short screen (a laptop, a tablet, a phone) the filters and the grid are taller than the window, so the window scrolls as well as the grid. A mouse wheel or a swipe over the grid scrolled the grid to its end and stopped there: the window never moved, and Net Income, the last row, stayed below its bottom edge. In a report window the grid now hands the scroll on to the window at its last row, so the same wheel or swipe brings Net Income into view. Sideways the grid keeps its scroll, as before.

**The window stays put when you post on a long register (#1293).** On a bank register long enough to scroll, posting an entry from the row at the bottom could move the whole window up, leaving the status bar in the middle of the screen and a blank space under it; the sidebar, the page and the status bar now stay where they belong.

**Reclassify Transactions keeps its preview.** In Reports → Reclassify Transactions the plan that **Preview the move** draws now stays on screen with its **Move** button, instead of vanishing a moment later when the list drew itself again, since a preview (like an invoice email or email template preview, or an AI Insights request) changes nothing in the books and no longer makes an open report run again.

### v2.32.1 — A backup opens on another computer, a restore signs everyone out, and API tokens say which company they belong to

**A backup opens on another computer (#1312).** A backup could only be restored on the computer that made it: the first screen offered only the company list and + Create New Company, and Settings → Backups listed only the files already in this computer's backups folder. The first screen now has **Open a backup…**: pick a backup file and SlowBooks Pro checks that it is a SlowBooks Pro company backup, adds it to the list as a company of its own under the company name stored in it, brings it up to this version and opens it at its sign-in screen, where the users in the backup sign in; from the moment the file is chosen, the first screen says what it is doing. When a company on the list already has that name or file name, the new one is added as "Name (2)", and no company on the list is ever replaced. An encrypted backup asks for the recovery key it was made under and stays encrypted under that key (Cancel in that box clears its sentence); each administrator's sign-in unlocks it at the first screen after their first sign-in there, and Settings → Users and security → Company File Encryption names the key as the one the backup was opened with, since the date it was made does not travel in the backup. Settings → Backups → Backup / Restore has **Restore from a file…** for an administrator, on the desktop and on Server Edition, for a company kept in a SlowBooks Pro company file (a company on PostgreSQL is restored with the database's own tools, and the button is not shown there): the chosen file, up to 1 GB, is checked and added to this company's list of backups, keeping the time stamp in its name, and the restore then runs as for any listed backup, with its safety copy, its confirmation and its second question when the backup holds another company's books. A file whose name a download gave " (1)" is taken too. A file that is not a company backup, a backup from a newer version, and books from before 2.29.0 are refused with a sentence, and nothing is changed. A restore gives every backup the same checks before anything reads it, so it also refuses a file in the backups folder that is not a company file. A backup encrypted under another key cannot be read until its recovery key is given, so it joins the list unchecked, with a note saying so, and the restore gives it every check a chosen file gets, and asks the second question when it holds another company's books, once the key is entered; on the first screen, the question for the key says the file may not be a backup at all. **Open a backup…** is offered on the first screen only, never while a company is open, and neither it nor Restore from a file ever replaces a file already there, one made a moment before included. A company opened from a backup takes the company name stored in it without control characters and at most 100 characters long, and gets a sign-in id of its own, so a sign-in to the company the backup came from never opens it. `docs/features.md` said a restore "asks twice for another company's backup"; it now says what the app does. The install guide has a section on moving your books to another computer, for Windows and the Mac, and the proxy guide says to raise its upload limit to restore a large backup from a file. A backup with no record in these books, such as one brought in from another computer, is not dated by when its file arrived: Settings → Backups shows the time stamp in its name as written, by the clock of the computer that made it, and the restore confirmation asks you to confirm that everything since the backup was made will be replaced, without naming a time it cannot be sure of. A restore keeps the record of every backup still in the folder, so this company's own backups, the one restored and those made after it included, keep the moment they were made in the list and in the confirmation.

**A restore signs everyone out.** A restore replaces a company's users, and it did not end the sign-ins made before it. Restoring a backup now ends every sign-in to that company, the administrator's who ran it included, so everyone signs in again; another company on the same server keeps its sign-ins, and a restore that fails and puts the books back leaves them as they were. While the books are being replaced, every server worker asks that company's signed-in requests to wait and keeps their sign-ins, and signing in, first-run setup and switching to that company wait too. When the desktop app stopped part-way through a restore, the next start ends the sign-ins at once instead of asking people to wait. A company restored since a sign-in to another company asks for its password at the switch instead of opening with a click. The restore steps for a database dump loaded by hand now end with `scripts/end_sign_ins.py`, which ends the sign-ins made before. On a server that keeps several companies, a person signed out because their company was restored lands on that company's sign-in screen, which says once that the books were restored; a person signed out because their account was turned off also returns to their own company's sign-in screen.

**API tokens say they belong to one company (#1296).** On a server that keeps more than one company, a token sent without the `X-SlowBooks-Company` header, or with another company's file in it, was answered "Not authenticated", the words a mistyped token gets, so a correct token looked like a bad one. Settings → Users and security → API Tokens now says a token works in this company only and on a server that keeps several companies shows the exact header to send for the company in use (`X-SlowBooks-Company: <file>.db`), and the refusal says that a token works only in the company it was made in and to name the company with that header. The answer is the same for a mistyped token and for another company's token, so it never says whether a token exists elsewhere or which companies there are. A server with one company still answers "Not authenticated".

**An inventory adjustment posts to the item's own cost of goods account.** In a chart without account 5900 Inventory Adjustments, an adjustment (Adjust on one item, or Adjust Inventory on the Items page for several) offset the chart's first Cost of Goods Sold account whatever the item's Expense or COGS Account said, so shrinkage on an item set to a cost of goods sub-account landed on another account. It now offsets the account the item names when that is an active Cost of Goods Sold account, as a sale does, and the chart's first one otherwise. A chart that has 5900 keeps posting adjustments there.

**The email send log opens when an old failure row holds unusual text.** A failed send recorded by a release before 2.32 is read back from the text that was stored. Text shaped like `{{}}` made that reading fail, so the log could not show the row. It is now read like any other row whose stored text cannot be understood.

**The update check is always on.** The `SLOWBOOKS_UPDATE_CHECK` setting is gone: a desktop install, Server Edition included, always asks dl.slowbookspro.com for the latest version, and a `.env` that still sets `SLOWBOOKS_UPDATE_CHECK=0` no longer turns the check off. `.env.example` and the Server Edition guide no longer describe the setting.

**Pickers on the setup and sign-in screen open their list.** On the first-run setup screen, Legal entity showed an arrow and took typing, but a click showed no list on Windows, macOS or Linux: its list opened behind the screen. Legal entity, a short list of kinds, is the system's own dropdown again, as Entity type in Settings is. A type-ahead list now opens above whatever screen its box is on, so the sign-in screen's Who is signing in?, Company and the administrator picker under Forgot your password? open their list on top when they hold 15 or more names, and a click on a name chooses it.

### v2.32.0 — Connect to AI assistant for every company, the Fast Rack, Books Check, Activity on every document, tax-exempt jobs, and deposits that hold every line

**AI assistants: Connect to AI assistant, and SlowBooks Switchboard (#1087, #829, #1140, #1141, #1142, #1197).** Settings → Connections → **AI assistants** has one button, **Connect to AI assistant**, for an administrator. It connects Claude (on the web, the desktop or a phone), Grok, or another assistant that adds a custom connector, with no second program to install and no account, email or password: add the address `https://relay.sbplive.com/mcp` in the assistant and, when it asks, type the one-time sign-in code that **Show a sign-in code** gives, so only someone at the books can approve the connection. SlowBooks Pro links itself to the free SlowBooks relay, dialing out with no port opened, and the assistant works through a bookkeeper API token in each company it reaches, labeled `AI assistant (relay)` (`AI assistant (relay) 2`, ` 3` and so on once that name has been used in the company), so its changes are in that company's audit log under that name. The assistant is told to ask before it creates a customer, vendor, item, account or document with little on it, never to invent values, and to say what it left blank, and a document it makes takes the company's tax rate. While connected the panel shows the **Relay name**, with Copy; **Disconnect** revokes the connection's tokens and has the relay delete its record of these books. Connect, Show a sign-in code and Disconnect wait ten seconds at most, in all, however many addresses the relay's name has (#1161); when the relay cannot be reached the panel says "The relay could not be reached. SlowBooks Pro is working normally; try again in a few minutes.", and when the relay was just updated or is busy it says so and to try again in a couple of minutes, with Connect offered again and nothing half-made (#1141). A Disconnect that cannot reach the relay keeps the relay name on the panel, through a restart too, in case support@slowbookspro.com is ever needed, says SlowBooks Pro will keep trying to remove the record itself, and retries the deletion quietly until the relay has it; the launcher log says when the retry removed it (#1142, #1156). A relay that misbehaves, or a connection file that is damaged, no longer holds a press, answers with an error page or leaves anything behind (#1197). The ten seconds cover the whole press, from the first connection to the last byte of the answer. Whatever comes back is said in one of four plain sentences (the relay is out of reach, is busy, did not accept the request, or gave an answer that could not be read), never SlowBooks Pro's own record of an address, a status code or the system's error text; when the relay did not accept the request and gave a sentence of its own, that follows as "The relay said: …", one line, cut at 200 characters, with anything shaped like a credential taken out. A Connect that fails at any step leaves nothing half-made, no token in API Tokens and no file, and has the relay delete a record it had already made. Disconnect revokes the connection's tokens, one renamed in beta.1 included, and clears the connection file, a damaged one included, with two exceptions: while the relay answers that it is busy or was just updated nothing is undone, so Disconnect can simply be pressed again; and when the connection file can no longer be read the tokens are found by the label Connect gave them ("AI assistant (relay)", then " 2", " 3" and so on); it says "the relay deleted its record of these books" only when the relay's answer says so, does not keep retrying a refusal (the notice says to send the relay name to support@slowbookspro.com), and when a step cannot be done says what was done and what was not. Only one Connect or Disconnect is worked on at a time, a second press meanwhile being told to try again in a moment. The panel's timed refresh replaces only what changed, so keyboard focus and a selected relay name stay where they are, and every button on the panel has a name of its own. The panel's two Dismiss buttons say which they dismiss, the relay message or the removal notice. On a Mac, Connect to AI assistant and the currency rate lookup could not verify any server's certificate, so neither worked; they now use the certificate list the app carries, and verification is never loosened (#1140). On the desktop the connection is up only while SlowBooks Pro is open, and on Server Edition while the server runs; a relay that is down never slows the app or touches the books. The relay is free and comes with no guarantee ([terms](https://www.slowbookspro.com/terms/), [privacy](https://www.slowbookspro.com/privacy/)). For Claude Desktop and Claude Code with no relay, the section's note, under "Without the relay", links **SlowBooks Switchboard** (`sbplive`), the separate, free program that works the books through a bookkeeper API token that never leaves the computer, with its download, its guide and its self-hosted door; the API Tokens list says which token `sbplive setup` asks for.

**One AI assistant connection reaches every company you add to it (#1208, #1210).** Connect to AI assistant was tied to the company it was made in, so an accountant with many client companies needed one connection per client. Now the connection is made in one company, and an administrator of each other company adds it there with **Add** (the button names the company, and asks first, since every assistant already signed in can then work those books too). Each company gets a bookkeeper token of its own, made in its own books, and every change the assistant makes is in that company's audit log as `token:AI assistant (relay)`. The assistant names which company's books it works in on every call; with more than one company on the connection, a call that names none is refused and nothing is done. On a server serving several companies, showing a sign-in code (only while every company on the connection can answer now), adding a company and Disconnect belong only to someone who is an administrator of every company on the connection (Disconnect skips a company that cannot be opened now only for the person who added it; for a connection made in beta.1, the person who made its token); that person's panel lists every company, with a note when one cannot answer now. Anyone else sees only their own company: its administrator can take it off the connection (its token is turned off at once, and the others stay connected) and never sees the other companies' names or how many there are. On the desktop, an administrator of the open company may add it while it is not on the connection (or when that company turns its token away), and once it is on, sees every company on it and may show a sign-in code and Disconnect. Disconnect turns off every company's token; one that is not open then has its token turned off the next time it opens. A company's access ends at once when the administrator who added it is deactivated or demoted there, or that person's sign-in reaches its end date, for a connection made before this change too; the same holds for any token whose name starts with "AI assistant" (SlowBooks Switchboard's, for example), which must keep that start, and API Tokens says on its row why it stopped working. The connection's own tokens work only for the connection itself, on this computer (any other program that sends one is refused, through a tunnel or a port forward into this computer too), cannot be renamed, and no other token may take their name. When a company turns its token away, the connection deletes that token's secret from this computer at once, or a moment later when another change to the connection is under way (#1210). An API token now reads only its own company from the company list and the sign-in status, a company header the server cannot honor is refused instead of answered from another company, and `GET /api/whoami` says which company, role and label a token works under. On the desktop only the open company answers; on PostgreSQL the connection reaches only the one company the server serves. A connection made in beta.1 keeps working as a one-company connection, with nothing to redo.

**The Fast Rack (#912).** The top bar's seven buttons (Home, New Customer, Create Invoice, Receive Payment, Quick Entry, Bill Quick Entry, Reports) were the same for everyone. They are now the **Fast Rack**, each sign-in's own: up to eight buttons, chosen from every page the sidebar offers and every new-document form, in the order the person sets, under Settings → My Preferences → **Fast Rack** (Move up, Move down, Remove, Add, Reset to the shipped set) or from **More → Customize Fast Rack…**; Save redraws the bar at once. The rack is kept with the sign-in on the server, so it follows the person to another computer, and the shipped set is the old seven, so no screen changes on upgrade. Every button is the same size, a two-word name on two lines, and in a narrow window the rack's buttons move into More one at a time, the last first, before anything else in the bar. A sign-in is offered only the pages and forms its role can use (a read-only or accountant sign-in no new-document forms, the accountant keeping New Journal Entry; a business company none of the nonprofit pages), and the Alt keys work whether or not their button is on the rack. `GET` and `PUT /api/preferences/fast_rack` read and save it.

**One logo, in the sidebar, and the name reads SlowBooks Pro (#978).** The top of the sidebar carries the logo, the turtle and "SlowBooks Pro", above the version line, sharp at every Text size, and the top bar's wordmark is gone, its room given to the Fast Rack. The name is spelled with a capital B everywhere a person reads it: the screens, the window title, the splash and About, sign-in and setup, printed and PDF documents ("Generated by SlowBooks Pro 2026"), the employee portal and the pay page, the test email and the guides. File and folder names, the data folder, the installers' names, environment variables and the desktop request header are as they were.

**The company's own logo in SlowBooks Pro.** Settings → Company → Company Logo → **Show the company logo in SlowBooks Pro** (an administrator's, offered once a logo is uploaded, and off by default, so nothing changes until it is turned on) shows the company's uploaded logo at the left end of the top bar, on a white plate in both themes (it folds away before the theme switch when the window is narrow); on the sign-in screen, above the company's name; on Company Files, for the company in use and, on a server serving several companies, each other company whose file the server already has open; and beside the company in the desktop app's company picker (a logo up to 512 KB), each company with its own. Removing the logo turns the setting off. Before anyone signs in, a logo is shown only for a company that turned the setting on and whose file is already open: nothing is opened or unlocked to find one, so an encrypted company shows none in the picker.

**Find on this screen in the desktop app: Ctrl+F (⌘F) (#1092, @GrogHills).** The desktop window has no find bar of its own, so Ctrl+F there went to Search, and over a dialog it did nothing. It now opens a find bar for the words on the screen: the whole window (the top bar, the sidebar, the page, the status bar, an open menu or list) with no dialog open, the dialog alone with one. The value in a text box, a notes area or a drop-down counts too, the field outlined; what is hidden or folded does not. Case and accents are ignored, a line break is a space, and an amount is found however it is written: `1234.5` finds `$1,234.50` and `-200` finds `(200.00)`. Enter and Shift+Enter, Ctrl+G and F3 step through the matches ("3 of 17"), each marked with a tinted box over its text; Escape closes the bar and leaves the dialog under it open. The bar follows the screen as it changes (a page redrawn, a report refreshed, a field typed in) and keeps its place, and with no matches it offers Search with the same words. Search keeps Ctrl+K (⌘K) and `/`, and in a browser Ctrl+F stays the browser's own find.

**The desktop window: the company in its title, and text you can select (#1145, #1146).** The window's title names the open company, "<company> — SlowBooks Pro 2026", follows a rename or a switch of company, and reads "SlowBooks Pro 2026" on the company picker, so a window in the taskbar or the Dock says whose books it holds. Text in the desktop window could not be selected at all; figures, names, numbers, report cells, notes, sentences and the sign-in code now select and copy as in a browser, in the main window and in document windows, while the sidebar, the top bar, the status line, buttons, tabs and column headings do not, and a box drawn on a scanned receipt still selects no text.

**Books Check (#893).** A company file can balance to the cent while a subledger disagrees with its control account, and each such difference was found by hand. Reports → **Books Check** asks the question directly, as of a date (today by default): a row per subledger and its control account, the A/R Aging and the customers' balances against Accounts Receivable, the A/P Aging and the vendors' balances against Accounts Payable, the payments waiting to be deposited against Undeposited Funds, the inventory valuation against Inventory, what processed pay runs still owe against the payroll liability accounts, sales tax charged less paid against Sales Tax Payable, and in construction mode the retainage on pay applications and the retainage held from subcontractors against their accounts. Each row shows both figures, PASS or the difference, a sentence saying what was compared and what to look at, and the documents behind a difference, each a link to its page. The journal's own checks follow: every transaction balances, no line sits on an account no longer in the chart, a voided document leaves nothing posted, and no posted document lacks its entry. The figures are the reports' own, so the check and the report opened next agree. A payment dated after today is on the Make Deposits list but not yet in Undeposited Funds, so the deposits row leaves it out of both figures and, when that leaves the row's figure below the Make Deposits total, says by how much: "The payments waiting to be deposited add up to 1200 Undeposited Funds, not counting $100.00 dated after today." The row's figure and that amount add up to the total the Make Deposits page shows. It prints and saves as PDF and CSV, and a **Books Check** card in every company type's default dashboard says "Your books agree with themselves as of today" or how many differences there are. It reads the accrual basis for now.

**Activity on every document (#894).** A document's history was only on the administrator's Audit Log page, so a bookkeeper or accountant looking at a document could not see what had happened to it. Every document's view now has an **Activity** panel under its Attachments: invoices, sales receipts, estimates, credit memos, bills, vendor credits, bill payments, expenses, credit card charges, register entries, deposits, journal entries, payments received, purchase orders, pay applications and change orders, and the page of each job, customer and vendor. It opens closed as "Activity (N)". Newest first, each event is a sentence with who and when, on the company's clock: made, and by whom (a sign-in by its name, an API token by its name, the system, or an import and who ran it); edited, one line per field changed in words, old → new, a percentage field read as a percent and an empty number saved as zero not counted as a change, a value by its name and never an id ("Trade package set to Framing"), a stored choice in the form's own words ("Cost type set to Labor"), and a rate with as many decimals as it has, up to four ("Rate $0.126 → $0.127") (#1203). An edit's lines are read by one rule on every kind of document, entries recorded before included (#1165, #1177, #1178, #1184, #1185, #1192, #1193): a line the same in every field is that line wherever it sits, so a reorder alone says nothing (and a save that changed only the title lists no lines); a line that keeps its description, or, having none, its item or account, or else its amount, is that line edited, each changed field named old → new ("Line Haul off, $60.00: Description Haul away → Haul off; Quantity 1 → 2; Rate $60.00 → $30.00"), ahead of the document's Subtotal and Total; and only what is left reads as "Line removed" or "Line added", once, with its amount, so one of two identical lines removed reads once, and a line that changes both its description and its amount reads as one removed and one added. A purchase order keeps each line's identity, so a line replaced there reads as removed and added. A journal entry's line is known by its account, so lines with no descriptions saved in a new order are not paired across accounts, and a line that moves to the other side is that line edited. A line is named by its description, else its item, else its account, else its place ("Line 2 ($200.00)"), never an id. A change the save copies onto every line (a journal entry's or a deposit's Class or Job) is said once, a deposit's other lines are said once, as typed, and a register entry reads in its form's words ("Payee Ridge → Ridge Supply"); on a nonprofit the changed wording applies to SlowBooks Pro's own words only, never to a name or a file name someone typed. An entry, once shown, does not change: each save's entry says what that save did, whatever is saved later (#1203). The other events: voided, as one sentence with who and why ("Voided by Pat: Entered twice.") and no field-by-field edit beside it, an estimate, a pay application or a change order included (#1144); an approval, a conversion or a promotion, as one sentence in words ("Approved by Pat on 2026-11-02"; a pay application's "Approved by Pat; invoice 1042 made"; "Converted to invoice 1042 by Pat"; a pending change order's "Promoted to change order 7 by Pat"), with no field-by-field edit beside it (#1154); a status change; corrected by replacement (an expense, a credit card charge, a credit memo, a vendor credit, a payment and a bill payment are changed by voiding them and posting a corrected copy), said once on each, "Replaced by a corrected copy (<the copy's number>) by <who>" on the original and "Corrected copy of <the original's number> by <who>" on the copy, which says what it changed, its lines read by the same rule (#1194); emailed, to whom and by whom, or a send that failed; printed to PDF; an attachment added or removed; a payment or credit applied or unapplied, and a deposit taking a payment. Every role reads it, read-only and accountant sign-ins and API tokens included, and `GET /api/activity?type=…&id=…` serves it; the Audit Log page is unchanged. A payment's, credit memo's or deposit's view opens at its top, not on the Activity toggle, which is still a Tab stop.

**Job cost and journal entries stay off A/P and A/R, and accrued job costs reverse themselves (#897).** A job cost or journal line on Accounts Payable or Accounts Receivable moved the control account while the agings, the vendor and customer balances and Pay Bills missed it. A job cost entry, an allocation, a manual journal entry and a memorized journal entry now refuse such a line with a sentence saying where the money belongs: a bill coded to the job, or an invoice or credit memo. An entry already saved on one of those accounts keeps its line through an edit, and a memorized entry saved before 2.32.0 enters as it was memorized. A cost whose bill has not come yet is an accrual: a job cost entry offset to **2010 Accrued Job Costs** (in a new chart; made on the first accrual in an older one, never over an account of its own on 2010) carries **Reverses on**, the first of the next month unless changed and editable until it reverses, and on that date the start-up posts the reversing entry, once. The WIP schedule and cost to complete read the accrued cost until it reverses, voiding an accrual already reversed voids its reversal too, and Books Check ties the open accruals to 2010. A journal line on A/R or A/P that an IIF or QuickBooks import brings in with its customer or vendor named now ages as that customer's or vendor's.

**Job costs: invoice revenue by cost code, revenue on the Cost Detail's rows, and Hide zero balances (#1055, #1066, #1052).** In construction mode, once the company has cost codes and a job is chosen, each invoice and sales receipt line has a Cost Code and Cost Type, so one item ("Project revenue") can be split across codes and types while the Profit and Loss still shows one income line; an edit or a duplicate keeps them, and a credit memo line coded through the API takes that code's revenue back (#1055). The job's Cost Detail shows revenue on the rows it belongs to, budgeted and posted, with revenue that has no cost code on a row of its own, so every figure in the Total row is the sum of the rows above it; the Revenue by section table names the same row "No cost code" (#1066). The Cost Detail, its PDF and its CSV have the financial reports' **Hide zero balances** choice, which leaves out every cost code with no budget, committed cost, actual cost or revenue, the totals unchanged (#1052). Voiding an invoice, a sales receipt or a pay application reverses each line on its own job, class, cost code and cost type, so a voided sale leaves no revenue on its cost code, and an invoice voided before the upgrade reads the same way (#1105). One migration adds the credit memo line's columns.

**Sales tax exemption on the job (#864, #1201).** A tax-exempt customer was one flag, Taxable: No, so a customer taxable on one job and exempt on another had to untick every line, a public owner's or nonprofit's certificate had nowhere to live, and no document said it was exempt. A job's **Sales tax: Charged / Exempt** now asks, when Exempt, for its exemption certificate: the number, the state or jurisdiction, the kind (public entity, nonprofit, resale or other) and an optional expiry date; every exempt job takes its own, and switching it back to Charged clears it. Estimates, invoices and sales receipts have a **Sales tax exempt** switch that holds every line's Tax box off; it starts as the job is, else as the customer is, and is always on for a non-taxable customer. A document keeps its own copy of the job's certificate, so renewing or clearing it later never changes a document already made, and its PDF says "Sales tax exempt — certificate <number> (<state>)", with "(expired)" when the certificate had lapsed by the document's date. On an exempt job a new pay application starts untaxed, as do new schedule-of-values lines, recurring runs, a field ticket's **Bill it** and an invoice the API makes for the job with no `tax_rate` (#1139). The Sales Tax report gains an **Exempt sales** section, on screen, in the PDF and the CSV, on both bases: Resale, Public entity, Nonprofit, Other exemption, exempt with no certificate on file, and untaxed lines on taxed sales, adding up to Non-taxable sales. An IIF customer row with `TAXABLE` N now comes in non-taxable. A tax-exempt customer whose exemption certificate is missing or expired gets a warning, and is never blocked (#1201): the sale is still exempt and no figure changes, and the invoice, estimate, sales receipt, credit memo and recurring invoice forms say so under the customer, "No exemption certificate is on file for <customer>." or "<customer>'s exemption certificate expired on <date>.", following the customer, the date and the job. A taxable customer's document that is exempt because its job is gets the warning for the job's own certificate, "No exemption certificate is on file for the job <job>." (a job marked exempt before this version has none until it is entered) or "The exemption certificate for the job <job> expired on <date>.", on the invoice, estimate and sales receipt forms, and it goes away when the document is switched back to taxed. A certificate on file is one of the customer's active reseller permits or the certificate of the document's own job, and one with no expiry date never expires. The customer's page says the same beside **Tax exempt**, and the API's answer to a create or an update of such a document, to an estimate converted to an invoice and to a duplicated invoice, carries the sentence in `tax_note` (null when there is nothing to say). It is on no printed, emailed or exported document.

**The API starts a sales document at the company's tax rate (#1129).** This changes what the API does. An invoice, sales receipt, estimate, credit memo or recurring invoice created through the API without `tax_rate` (or with `null`) now starts at the company's Default Tax Rate, as the forms do, where it started at 0%, so the same sale no longer gets different tax by the way it was entered. A client that counted on 0% must send `"tax_rate": 0`; a rate that is sent, 0 included, is always kept. A credit memo for an invoice still takes that invoice's rate, a non-taxable customer or an exempt document is still charged no tax, and an update without `tax_rate` keeps the rate it has. A field ticket's **Bill it** now starts its invoice at the company's rate too, where it started at 0%; each line's Tax box and an exempt job or customer still apply.

**For API users: the journal list now comes in pages.** `GET /api/journal` no longer returns a bare list of entries. It returns a page: `{entries, total, skip, limit, start_date, end_date, default_range}`. It holds 100 entries by default; `limit` goes up to 500, and `skip` gets the next page. When a request sends no `start_date` or `end_date`, the list covers the current fiscal year only, and `default_range` is true. A client written for 2.31.14 should read `entries` and send the date range it wants (#817). Opening a single entry (`GET /api/journal/{id}`) is unchanged.

**Outgoing email verifies the mail server's certificate, and a failed send reads as one plain sentence (#1150, #1190, #1202).** This changes what email does. With Use TLS on, SlowBooks Pro now checks the mail server's security certificate (the name it is for, who issued it, its dates) before it gives the server the SMTP password or any mail, where it used to send both over a connection it had not verified. **A mail server with a self-signed, expired or mismatched certificate will stop accepting mail from SlowBooks Pro until its certificate is fixed** (or until the server name under Settings → Email (SMTP) is the name on the certificate); there is no setting that turns the check off. When the certificate cannot be verified, or the server offers no secure connection, nothing is sent and the password is not given to it, and the test email, a document's Email button, statement and collection runs, Recent sends and Activity all say so in the same sentence, naming the server and the reason ("certificate is self-signed", "for another name", "expired"); a reminder or automatic statement run records that sentence too, and a batch send (statements, reminders, the Reports page's batch, collection letters, giving statements) reports each failed send in the sentence a single send gives (#1155); a failed collection letter reads "<customer>: the letter could not be sent." and then that sentence, as the other batch sends do (#1168). Use TLS = No sends mail as it did, and Settings → Email (SMTP) now shows a warning beside it, in the open: "With Use TLS off, your mail password and your mail are sent without encryption." It appears as soon as No is chosen, or when the page opens with No saved, goes away when Yes is chosen, and is read to a screen reader with the setting (#1200). A mail server that wants a sign-in when none is set says "The mail server wants a sign-in, and none is set", and one that takes mail only over a secure connection says to turn on Use TLS (#1163); a server that accepts the sign-in and then asks for one again reads "The mail server accepted the sign-in and then asked for one again, so the email was not sent. Ask your mail provider why." With Use TLS off and a username set, a server that offers sign-in only over a secure connection is given neither the password nor any mail: the send stops with "The mail server offers sign-in only over a secure connection, so nothing was sent and your password was not given to it. Turn on Use TLS…" (#1167). **Every failed send reads as one plain sentence, the same for everyone, wherever it shows:** Recent sends, the answer to the send, each batch result and a document's Activity. The sentence is SlowBooks Pro's own, chosen from where the send failed and the mail server's reply code, with none of the server's own text in it (#1190); in a nonprofit's or a contractor's vocabulary an address and the mail server's reply are shown as written, never reworded. The mail server's own reply is shown to an administrator only, in two places: under the sentence in Recent sends, each refused address on its own line, and after the sentence in Test Email's answer ("Test email failed to send. The mail server refused the message. The mail server's reply: 554 5.7.1 Message rejected as spam. The full list is under Settings → Email (SMTP) → Recent sends."). It is shown as the server sent it: SlowBooks Pro does not alter it, so an administrator sees whatever a mail server sends back, sign-in details included if a server repeats them, as in earlier versions. No other sign-in and no API token reads the reply, so an assistant connected to the books never does. Where a sentence cannot say why ("The mail server refused the message.", "The mail server refused the connection.", "The mail server did not accept the sign-in."), it ends by saying where the reason can be read: "The reason is under Settings → Email (SMTP) → Recent sends." for an administrator, "An administrator can see why under Settings → Recent sends." for anyone else. A document's Activity gives every reader the second ending, an administrator included, and the answer to a document's Email button ends that way after every sentence, whether or not it says why, except the one for an email that may or may not have gone out, which has nothing more to point to. In Recent sends, a send that timed out reads "timed out", and a reset or refused connection reads in plain words, without the system's error number (#1187). Sentences that were not true now are (#1202): a temporary refusal at sign-in reads "The mail server asked to try again later.", no longer as a wrong username or password, which only the server's wrong-sign-in reply (535) now means, and a server that asks for encryption at sign-in gets the Use TLS sentence; a message over the server's size limit reads "The mail server refused the message because it is too large. Send a smaller attachment, or ask your mail provider about its size limit." and is not blamed on the From address; a To address the server refuses is a failed send even when a Cc or Bcc was accepted, where it was logged as sent, and its sentence ends "A copy still went to: <addresses>."; a reminder that fails this way is not sent again by the automatic run or by Send due reminders, which would only send the copy again: the Collections list shows it as "held: use Remind now" where it would say "ready", and Remind now sends it once the address is right; when one address is refused outright and another only put off, both are said; when the To address is accepted and a copy is refused, the send is Sent with the note "The mail server refused a copy to: <addresses>.", in Recent sends, in the answer to the send and in the document's Activity; a message the server accepted is logged as sent even if the server hangs up afterwards, where it was logged as failed; when the connection is lost after the whole message was handed over and before the server answered, or its answer cannot be read, the send is no longer worded as one that did not go: the answer to the send, its line in a batch and the document's Activity read "may or may not have been sent", the sentence ends "so the email may or may not have gone out. Check with the recipient before sending it again.", and a batch heads the sends that did not go through "Not sent, or not confirmed (N):" where it said "N could not be sent:"; a mail server that answers and then hangs up before the message is handed over reads "The mail server ended the connection before the email was sent. Try again; if it keeps happening, ask your mail provider.", or as the refusal it gave before it hung up, and a connection closed before the server's greeting reads "The server could not be reached", as one that failed or timed out does; and a server that offers no sign-in by username and password, and a username or password with a character that cannot be sent (a letter with an accent), each say so, and an address with such a character is found before anything is sent and named, while a port that is not a mail server reads as a server that could not be reached, with the host, the port and the Use TLS setting to check, where all three read "The email could not be sent."

**Payment terms: days after the end of the month (#1091).** Settings → Payment Terms has a third kind, **End of month**: due a number of days after the last day of the document's month, whatever day of it the document is dated, so Net 75 EOM on any November 2026 date is due February 13, 2027, and 0 days is the month's last day. An early-payment discount counts from the month's end too ("2% 10, Net 30 EOM" is 2% if paid by the 10th of the next month; a discount day past the due date is refused with "The discount must be taken by the due date: 0 to 30 days after the end of the month."), terms typed as `Net 30 EOM`, `30 days EOM` or `EOM` get the same rule, the list's Rule column says it in words, and the form shows a sample due date as you type. Every term already in use keeps its dates.

**Make Deposits: money that was never invoiced, the bank's own slips, and only customer money (#792, #798, #883, #821).** A reimbursement, a vendor's refund or a rebate could not go on the same deposit as the day's customer checks. Make Deposits now takes **other lines** beside the payments, as QuickBooks' deposit grid does: received from (a customer, a vendor or a typed name, optional), the account the money goes to, memo, check number, payment method, class, a job in construction mode, and the amount; the deposit posts one debit to the bank and credits each line's account, and its view, edit, void, the register's link and the drill-downs carry the lines. A bank or card account, Undeposited Funds, Accounts Receivable or Accounts Payable on a line is refused with a sentence (money between bank accounts is a transfer). A deposit also prints onto the bank's **pre-printed deposit slips**: Settings → Check Printing → Deposit slips chooses plain paper (SlowBooks' own slip, unchanged) or pre-printed stock, with a nudge for the whole slip, a layout table placing each figure (date, account, cash, the check lines, the checks subtotal, the total), the number of check lines and their spacing, and **Print a test slip**; on pre-printed stock the slip prints the figures only, no labels, logo, MICR line or account digits, and it counts the other lines with the payments, so the printed total is the deposit's total. Make Deposits lists only what customer money puts in Undeposited Funds (payments, sales receipts, journal entries): a bill, expense or card-charge line saved on 1200 before 2.31.14 is never offered for deposit, and the start-up says how many purchase lines sit on Undeposited Funds or Inventory and to move them. The Inventory Valuation says when the ledger's Inventory balance differs from the items' valuation, and by how much.

**Customer deposits and retainers in Record Payment (#1237).** Settings → Connections → Deposits → **Customer deposits and retainers** ticks the liability accounts that hold money customers paid ahead, such as Retainer Payable; none is ticked by default, and then nothing changes. A ticked account appears in Deposit To on Record Payment only, in a group of its own ("Apply a customer deposit or retainer (no money moves)"): the payment takes the money out of that account and applies it to the customer's invoices (DR the liability, CR A/R), and never reaches Undeposited Funds or Make Deposits. Such a payment must be applied to invoices in full ("Deposit To is Retainer Payable, a customer deposit or retainer account, so the whole payment must be applied to invoices; $300.00 is not applied. Apply it, or lower the amount. Nothing was recorded."), and the form asks before applying more than the account holds; the server refuses both itself. Bank, credit card, control and payroll accounts cannot be ticked, nor the construction accounts the app posts to on its own (Retainage Payable, the WIP liabilities, Use Tax Payable, and Customer Deposits, whose job deposits are applied on the pay application), and one save cannot put an account both here and on a payroll posting setting. Sales receipts post as before. **An edit keeps its own Deposit To:** editing a payment whose Deposit To was not in the form's list (a liability account, as an imported retainer application or a construction deposit applied has) moved it to Undeposited Funds and dropped its method without saying so; the edit now keeps the payment's own account and method, whether or not any account is ticked. `customer_deposit_account_ids` on `PUT /api/settings`.

**Attachments before the first save (#796, #881).** A receipt could be attached only after the document was saved: save, open it again, attach. The Attachments strip is now on every new-document form that takes attachments: Enter Bill, Bill Quick Entry, Enter Expense, Enter Credit Card Charge, New Invoice, invoice Quick Entry, New Estimate, Enter Sales Receipt, New Purchase Order, New Vendor Credit, New Journal Entry and New Register Entry. A file dropped there is held and attached when the form saves, in the same step; Cancel, × or Escape discards it, a refused save keeps it for the retry, the files belong to the sign-in that added them, and anything left behind is deleted after 24 hours. Through the API a client uploads to `POST /api/attachments/pending` and names the files on the create call, so a document and its paper trail arrive together.

**Inventory: one adjustment with several items (#801, #880).** A count that moved twenty items was twenty adjustments. Items → **Adjust Inventory** now opens a window with a row per item (Add, Remove or Set to count, the quantity, the unit cost where stock comes in, a line memo, and the count each row leaves) and posts one journal entry for the lot; each item's History names the adjustment it was part of. `POST /api/inventory/adjustments` takes `lines`, a line that fails refuses the whole adjustment with a sentence naming the item, and a one-item adjustment is still accepted as before. Voiding an adjustment's journal entry from the journal, which reversed the ledger while the count stayed, is refused for one-item and several-item adjustments alike, with a sentence saying to post a reversing adjustment instead.

**Items: a liability, asset or equity account (#1038).** An item's Income account and Expense or COGS account lists now have a third group, **Other accounts**, the balance-sheet accounts a bill line offers, so an item for a security deposit can credit a liability: an invoice or sales receipt credits it, a credit memo debits it, and Sales by Item and the Profit and Loss leave it out of income. An item cannot post to Accounts Receivable, Accounts Payable, Undeposited Funds, Inventory, Sales Tax Payable, Accrued Job Costs or any other account Books Check ties to a subledger, or to a bank or card account: the form does not offer one, and `POST` and `PUT /api/items` refuse one in a sentence (#1108). A stock item's **Inventory asset account** is checked the same way, on the form and through the API: it must be an Other Current Asset account that is not a bank, Accounts Receivable, Undeposited Funds or another account Books Check ties to a subledger (1300 Inventory, or an account another stock item keeps its stock in, is allowed), and that no item sells or buys through (#1134). An item an import already gave such an account keeps it.

**Construction estimates: markup per line, or the commercial bid (#774, @ContractorKeith).** The construction estimate was a commercial general contractor's bid sheet, which fits a contractor who bids packages and not a remodeler or trade contractor who prices each line as cost plus a markup. Settings → Company Information → **Estimate style** now offers **Markup per line**: each line is item, description, cost code, cost type, quantity, unit, cost, markup % and price, with a **Default markup (%)** for new lines. **Commercial bid** stays the default, so no construction company's screen changes until it picks the other, and an estimate that uses packages, alternates or the four markups opens in the commercial layout whatever the setting. The totals panel leaves out its $0.00 rows in both styles; Markup per line shows the contractor's cost, profit and margin under the Total, and its owner's PDF prints description, quantity and amount only. An estimate priced at its cost says so under the totals. **The cost side is the contractor's own** (#824): a read-only or accountant sign-in or API token reads an estimate, its list and its print preview without the unit costs, markups, cost of work, budget cost, profit or margin, and its estimate form shows none of them; a bookkeeper and an administrator see everything as before.

**Estimate Closing Rate (#795, @ContractorKeith).** A new report shows how the bids are doing: the estimates dated in the period, sent, won (accepted or converted), lost and still open, by count and by dollars; the closing rate as won ÷ (won + lost), so an open bid counts neither way; the average days from sent (the first email, else the estimate's date) to decision; and the split by customer and by job type, with the open bids past their expiration date. It filters by period, customer and job type, prints, saves as PDF and CSV, can be added to Saved Reports, and a **Before sales tax** box counts each bid without its tax. Each estimate now records when it was won or lost (`decided_at`); the upgrade dates the ones decided before from their accepted date or their "Lost" note, on the local calendar day, and the report counts any it cannot date.

**Estimates can be voided (#1128).** An estimate made in error (a duplicate, the wrong customer, a test) could only be edited or marked lost, and a lost estimate counts against the Estimate Closing Rate. The view now has **Void Estimate**, which asks for an optional reason (at most 500 characters; a longer one is refused in a sentence that gives its length, #1143): the estimate keeps its number, the list shows it as Void with View only (the construction list's status filter has Void), the view says when it was voided, by whom and why, and its PDF and print preview print ESTIMATE VOID. A void estimate counts nowhere in the Estimate Closing Rate or the IIF export, and it cannot be edited, accepted, marked lost, converted or emailed; there is no un-void, as for every other document. An estimate that became an invoice, or that a job's contract, schedule of values or budget is built on, is refused in a sentence that says which. A read-only or accountant sign-in is not offered it; over the API it is `POST /api/estimates/{id}/void`, and `GET /api/estimates?status=void` lists them. One migration adds the status and the who, when and why.

**Reports page and the reports (#794, #797, @ContractorKeith; #806, #808, #855).** The Reports page opened on thirty-odd cards at once. It now opens on the **starred** reports, with Saved Reports right under them and every other card under one **All reports**, folded while a starred report is shown; a company that never starred anything starts with Profit and Loss, Balance Sheet (the nonprofit statements for a nonprofit), A/R Aging, A/P Aging and, in construction, Job Profitability, and a company's own stars are kept as they are. **Budget vs Actual** opens in the wide window, so all twelve months and the Total show at a normal window width, and the months scroll under the account column when the window is narrower. The Trial Balance can be saved and takes `as_of_date`, the Sales Tax report prints and saves as PDF and CSV, and the A/R and A/P Agings print and save as PDF with the buckets as on screen. A report filter id too large to exist is refused with a sentence instead of an error.

**Income by Customer and Sales by Item: the cash basis, and deposits from the bank (#1062, #1065).** Both reports ran on the accrual basis whatever the company's basis. They now have the Profit and Loss's Basis switch (Company default, Accrual, Cash) and open on the company's own: on the cash basis a sale counts when it is paid, in the part paid, so the reports tie to the cash Profit and Loss, money received and not yet applied counts as that customer's, and Sales by Item's lines, PDF and CSV follow the basis (#1062). Income by Customer also counts register deposits and bank-feed lines whose income line names a customer, on either basis (#1065), and every other entry straight to an income account, a Make Deposits line, a register or bank-feed entry, a card charge or an expense, as Sales and Paid: under the customer it names, else on a **No customer** row (**No donor** in nonprofit mode), so Sales ties to the Profit and Loss on both bases (#1162). A donor's gift entered that way, such as a Make Deposits line naming the donor, is on the giving statement too, so the giving statement and Income by Customer agree, a voided deposit dropping out of both; income that is not a gift is not counted as one (#1173). On the cash basis Sales by Item has a **Payments received, not yet applied** row, counted in its total and in the lines view, the PDF and the CSV, so the total ties to the cash Profit and Loss (#1106). Income by Customer's Sales counts income-account lines only, so a security deposit billed on an invoice shows in a **Not income** column, shown when the period has one, and no longer as a sale; Past Customers' lifetime sales and the analytics' revenue by customer count the same way (#1107). Each row adds up on its basis, and the screen, the PDF and the CSV say how: on the accrual basis Sales + Not income + Sales Tax − Paid = Balance; on the cash basis Sales + Not income + Sales Tax = **Paid**, the money received in the dates, a payment toward a deposit line counting under Not income, and the last column, headed **Balance owed now**, is what the customer still owes today on the invoices listed, outside the sum (#1135, #1136). On the accrual basis a credit memo dated in the period comes off its customer's sales and tax, its applied part off Paid and its open part off the balance (#1110), and Income by Customer prints and saves as PDF and CSV, following the Basis switch (#1109).

**Giving statements and donation receipts state the money received (#1196).** On a nonprofit a donation receipt counted on the donor's giving statement in full and on its own date, whatever had been received on it. A receipt now counts at what was actually received and when: the payments on it that are not void, in the year the money came in and dated the day it came in. A part-paid receipt counts at what was paid, a receipt whose payment was voided drops off the statement and gets no acknowledgment letter, and a credit applied to a receipt is not money received. The acknowledgment letter and the receipt's printed page give the same amount and the same day, and when the money came in on more than one day the IRS sentence says how much came in when; the receipt's window offers the acknowledgment only once money has been received on it. The fair value of goods or services given back comes off the money in the order it was paid, so a receipt paid across two years has it deducted once, in full, between the two statements. A foreign-currency gift is stated in home-currency dollars at its own exchange rate, as Contributions by Donor and the Profit and Loss state it, and a payment recorded with no reference or check number leaves the Reference column empty. Contributions by Donor heads its count **Pledges, Invoices & Donations** (Income by Customer: **Invoices & Receipts**), and cash-basis Sales by Item works its average price before anything is rounded, so an item sold at one price shows that price.

**Invoices from a CSV, and QuickBooks Online customers under any label (#882).** Invoices came in only from QuickBooks. The CSV Import page now has **Invoices**, in SlowBooks' own layout (`invoice_number, date, due_date, customer, item, description, quantity, rate, taxable, memo, class, job`, one row a line): download the template, move your program's export into its columns, and the dry run shows every invoice, its totals and every refusal (an unknown customer, a number already in the books) before **Post N invoices** posts them through the same path the invoice form uses. The QuickBooks Online import reads customers under every label a company gives them, Customers, Clients, Donors, Guests, Members, Patients or Tenants, on the customer list and the A/R Aging Detail report, and finds the list by its file name too (Members.xlsx, Donors.xlsx); a company that called its customers Members had come through with no customers and a refused aging report. An upload with no customer list now says "No customer list was found", with the files it holds and the names it looks for.

**Imports: a value longer than its column, and the QuickBooks Online export the import reads (#902, #910).** On a PostgreSQL install (Docker), a QuickBooks Online import could pass its dry run and then fail with nothing saved, because a journal line's memo ran past its column's 300 characters. Every import now cuts such a value to its column's length and says so, naming the record and the field ("the line memo was cut to 300 characters"), and the dry run lists the same sentences before anything is written: QuickBooks Online, Xero, MYOB, Sage 50, Wave, Zoho Books and GnuCash through Migrate Data, IIF, and the CSV list, chart, invoice and report imports. A QuickBooks Online upload of reports downloaded one at a time from the Reports page was refused as missing a general ledger file while a General Ledger sat in it; the dry run and the import now say the import reads the Journal inside QuickBooks Online's Export data zip (the gear → Export data → Reports, All dates), with the Account List and A/R Aging Detail reports beside it, and that an uploaded General Ledger is not read. Migrate Data's hint names what each source needs. A bill or bill payment the QuickBooks Online Journal posts to Accounts Payable now carries its vendor (the Journal names it on the first row only), so the A/P Aging, the vendor's balance and Books Check tie on an imported book, and Books Check knows the open invoices and payments the import carries over have their posting in the imported Journal (#914, #915). The A/P and A/R Agings apply a vendor's or customer's named journal payments against its oldest bills or invoices before bucketing, so a paid bill no longer reads as overdue beside an equal credit (#917); the import's note says where the payable shows, and Books Check's A/R rows leave out the import's lines the carried invoices cover (#918, #919). Books Check names what posted a stray entry and each document behind a difference in words, in the window, the PDF and the CSV alike, and gives the distance between two figures without a sign (#922, #926, #928). Books Check's customer and vendor balance rows read as of the check's date and name the party, a pay run is numbered by its date, and a nonprofit's rows read in its own words (#930, #932, #933). The Reports page's All reports is in sections with headings, alphabetical within each, the starred reports on top, with a Payroll & Tax section for the tax reports (#936, #941). The Home page's Total Receivables and Total Payables count overdue invoices and bills and say so, the Overdue Invoices card lists invoices, and the totals stay the agings' (#943); Books Check's balance rows read a payment and the document it pays by their own dates, name an invoice from its own face and keep a chart's account names as the chart has them (#939, #940, #944); a nonprofit's Cash Position footnote reads in its own words (#945). Books Check's window and PDF name a document from its face and keep the chart's account names the same way, and two checks at once stay apart (#950, #951); a nonprofit's Total Receivables counts pledges and invoices apart and says so, and the Overdue card's rows carry each document's own face (#952); the Reports page's headings read in one style (#953). The migration guide's Transaction Detail by Account step says to export the report with Debit and Credit columns in place of QuickBooks Desktop's default Amount column, and the import's refusal of a default export says the same (#965, #971); the refusal of a report with an added Account column and the Import from Report CSV hint say the same (#975), and the unrecognized-layout refusal names the two reports that need Debit and Credit and leaves the others on their default columns (#982); the sales Transaction Detail needs Debit and Credit too, Amount may stay, and the refusal, the hint and the guide say it the same way (#991). The Recent card's rows carry each document's face on a nonprofit too, and only a nonprofit counts pledges, so a business reads every invoice as an invoice (#958, #960). On a nonprofit the three cards are titled for what they hold: Pledges & Invoices Receivable, Overdue Pledges & Invoices and Recent Pledges & Invoices (#969), and the Cash Position row and the Pledge Aging card say the same (#981); a business's Total Receivables description counts overdue invoices again (#983).

**QuickBooks Online import: open bills come across from the A/P Aging Detail report (#713).** After an import, 2000 Accounts Payable held the payables balance while A/P Aging and Pay Bills showed nothing, because the export brings the balance and not the bills behind it. Upload QuickBooks Online's **A/P Aging Detail** report beside the Export data zip, and the import carries what was open: an Open Bill becomes a bill with its vendor, number, date, due date and open balance (one partly paid in QuickBooks comes across at its full amount, with a bill payment for the paid part applied to it), an unapplied vendor credit becomes a vendor credit, and an unapplied bill payment (check or credit card) becomes a bill payment applied to no bill. They post nothing of their own, since the Journal already put the balance on 2000, so A/P Aging equals 2000 and each vendor's balance equals its aging row. The dry run and Migrate Data show the bills, credits and payments that come across, the vendors matched and made, and the report's open total against what the Journal leaves on 2000; a row left out is named by its row number with the reason, and a row that cannot be read (a date that only reads day first, an amount with no date or type) is refused by its row. A vendor the Vendor list lacks is made, with a note. A carried bill's lines and amount cannot be edited (its dates, terms, number, vendor and notes can), and voiding a carried document moves its amount between 2000 and the export's own payable account, so A/P Aging still equals 2000. A second upload carries nothing twice. The receivables side already works this way through the A/R Aging Detail report.

**QuickBooks Online import: account names that start with a street number stay whole (#1220).** A company that does not use account numbers, with accounts named for street addresses ("88 Larkspur Ln", "88 Larkspur Ln:Roof"), was read as a numbered one: "88 Larkspur Ln" became account 88 named "Larkspur Ln", and the dry run refused its deleted sub-accounts with "add it to the chart", which adding the account did not clear. Whether an export is numbered is now read from the Account List's numbers, then the statements' labels, the way the Journal or Trial Balance spells a sub-account, the Account List's names, the chart already in the books (so a second upload reads it as the first did) and the company's Use account numbers setting. An account the books already hold by its full path no longer asks to be added to the chart, and a street-named account is never matched to an existing account named without its number. A numbered company's export reads as before.

**QuickBooks Online import: the refusal over 1100's name says what would go wrong.** When the A/R Aging Detail report holds rows the import does not carry (credit memos, journal entries) and the export's receivable account is named as 1100 is, the dry run's refusal blamed the name and said the open invoices "would count twice". It now names the rows not carried and their total, says that amount would sit in 1100 with no document behind it, and gives the ways out: rename 1100 in the Chart of Accounts, rename the account in QuickBooks Online and export again, or import without the A/R Aging Detail report. The notes no longer suggest entering those rows as credit memos afterward, which would reduce income twice; they say the amount stays on the export's receivable account and by how much the customer's aging will read higher or lower.

**Server Edition: many requests at once (#959).** Twenty-four or more requests in flight at once stopped the server answering anyone, the sign-in page included, for minutes: the sign-in check read the user on the server's own thread while every database connection was held by the requests already working. It runs beside the request handlers now, and the connection pool matches the number of requests the server works on at once (forty); `SLOWBOOKS_DB_POOL_SIZE` in the server's `.env` raises it for a bigger team, and the server guide says how. Every company a server serves gets that pool, not only the one it was started for, and the pool never goes below forty (#966).

**An invoice knows the purchase orders that fill it (#986, from @richard_barrs).** An invoice lists the purchase orders bought to fill it, from any number of vendors, each opening on a click, with Create PO to start one already linked and Link a PO… for one that exists; a purchase order says which invoice it fills and opens it. The links are references only: nothing posts and no total changes, Activity records each link and unlink, and a read-only sign-in sees them without changing them. A sales receipt, paid at the time of sale, takes no link (#1018). One migration adds the column.

**Checks and Enter Expense (#1004, #1005).** A check prints the vendor's company name when one is set (RILEY'S JERKY, not RILEYS), on the payee line, the address block, bill-payment checks and the batch list; a payee typed differently on the entry is kept as typed. Enter Expense's Paid From lists active bank and card accounts only and opens on the default deposit account from Settings when it is set, else the first active checking; an expense being edited keeps its own account.

**Save & New on Receive Payments and Quick Enter CC charges (#1006, #1011).** Both forms have Save & New, which posts and reopens a blank form with the date kept (Ctrl+Enter does the same); Quick Enter CC charges remembers the card picked for the session, so a statement's charges go in without re-picking it.

**A Class on each Quick Entry line (#1051).** Quick Entry and Bill Quick Entry have a Class on each line when the company has classes of its own, as the invoice and bill forms do; it starts as "No class", and a new line and the next invoice or bill start with the class of the line above.

**Line forms: names that follow the line, and a keyboard that stays on the form (#1198).** Every line form names each line's fields for a screen reader by the line they are on ("Rate, line 2"), but a field kept the number it was first drawn with, so after a line was moved, inserted or removed two lines could read the same, or a line by another's number. The names now follow the line on every line form, the deposit's "Line 2 memo" and "Remove line 2" included. After **Remove line** the keyboard used to drop out of the form; it now goes to Remove line on the line that took the removed one's place, else on the line before, else to the form's Add Line button. A construction form's cost code and cost type, and a markup-per-line estimate's Cost, Markup % and Price, are named by column and line as well, and the change order's remove button is named "Remove line". A column whose heading marks it required names its fields without the mark: the expense form's account reads "Account, line 2" and is announced as required, where it read "Account *, line 2". A pay application's lines are named by their place as well ("This period, line 2"), and a nonprofit's Split follows the same rule: the chooser under a line is not counted as a line, moves with its line and goes when the line is removed.

**Remove line on bills, Bill Quick Entry and memorized bills (#1189, @ContractorKeith).** The bill form, Bill Quick Entry and the memorized bill form have the **Remove line** control the purchase order and vendor credit have, and Bill Quick Entry has their move and insert controls too; a line removed from a bill is in its Activity as "Line removed: …". Bill Quick Entry's **Insert line below** gives the new line the class of the line above it, not the last line's. In Settings → Connections → AI assistants, a finished Disconnect for a company that is not open shows as a success, not as an error, and says what is known.

**Line forms ask before saving a document that adds up to $0.00 (#1199).** The invoice form asked "This invoice adds up to $0.00. Save it anyway?"; the estimate and purchase order forms, edited down to no lines, saved at once, the expense form would not let its only line go, and the rest each went their own way. These line forms now ask that question, each with its own kind's name, before saving a document with no lines or whose lines add up to $0.00: invoice, estimate, sales receipt, credit memo, purchase order, vendor credit, bill, journal entry, expense, change order, deposit, recurring invoice, memorized bill and memorized journal entry, Bill Quick Entry, the job cost entry, a field ticket (a T&M ticket or a material slip) and a nonprofit's in-kind gift; a nonprofit's forms say donation and pledge. Invoice Quick Entry asks it for a described line with no price (with no line filled in it says "Add at least one line item"), and asks before it adds a customer typed under + New Customer, so No adds neither; the pay application and a delivery ticket do not ask. A field ticket is asked about when the totals its form shows read $0.00; a rate left blank that the save fills in (the employee's, equipment's or item's cost rate, and the bill rate from the cost rate with the job's markup) reads **Set on save** on the form where it read $0.00, and is not asked about. An in-kind gift's quantity left blank counts as 1 in the form's total, as it always has in the gift that posts, where the form showed Total: $0.00 and posted the fair value. No sends nothing and leaves the form as it stands. Yes goes on to the save: an invoice, a credit memo, an estimate, a purchase order, a change order, a field ticket and an in-kind gift are saved for $0.00 (a change order even when it is new and has no lines), and a kind that is never saved empty (a sales receipt, bill, vendor credit, journal entry, expense, deposit, recurring invoice, memorized entry or job cost entry, and a new invoice, estimate, credit memo or purchase order with no lines at all) answers in a sentence that says what it needs. The last line of a form comes off like any other, the expense form's included. The API is as it was.

**A discount that breaks the sale is refused in a sentence.** Discounts that came to more than an invoice's other lines were first asked about as "This invoice adds up to $0.00", and saving it anyway failed with a server error; a taxable discount more than the taxable lines above it (a taxable discount under untaxed labor, with a tax rate) failed with a server error even on a total above zero (one whose tax rounds to $0.00 needs no tax line and saves as before). Both are now refused before anything is written, with "The discounts on this invoice come to more than its other lines. A refund belongs on a credit memo." and "A taxable discount is more than the taxable lines above it. Untick Tax on the discount line, or discount the taxable lines.", on a new invoice, an edit (an unpaid invoice was told it was "less than the amount already paid"), a duplicate, a sales receipt (one whose subtotal is above zero but whose negative tax takes it to $0.00 or below now gets the taxable-discount sentence, not "Sales receipt total must be positive") and an estimate's conversion, where the sentences speak of its accepted deduct alternates ("The accepted deduct alternates on this estimate come to more than its other lines, so the invoice would be below zero."); a recurring run skips such a schedule with the sentence and keeps its date. The $0.00 question is asked only of a total of exactly $0.00. A negative price on an item not marked Discount or concession now says "A negative price is a discount, and a discount goes on an item marked "Discount or concession"; a refund belongs on a credit memo." instead of only "use a credit memo for refunds", and the API's invoice line fields say how a discount is sent. Credit applied to a voided invoice says "Invoice 1002 is voided, so no credit can be applied to it." instead of "Amount exceeds invoice balance". The estimate, credit memo and recurring forms no longer let a Discount item's price go below zero, since those documents take no discount line.

**Print from the Invoices list (#1007).** Each row has Print, and Print all opens one preview of every invoice the list shows as filtered, each on its own page, up to 200 at a time. Every document, saved as PDF or printed from any window, ends with one footer, drawn in the flow after its last block and never over a line row or alone on a sheet (#1025, #1028, #1030); its totals box never breaks across pages, and the last line row, the totals and the notes stay together, so no page holds the totals or the notes alone (#1032, #1033, #1039). Notes too long for that (over 1,000 characters) follow the line table on their own and run on to the next page with the footer after them, so no page shows the column headings over no rows (#1045); a construction estimate, in either layout, keeps its last row and its Total with the acceptance block, and long terms follow the acceptance, which then reads "accepts this bid at the Total above, on the terms below" (#1046); and the change order, deposit, customer statement, pay application, collection letter and giving statement keep a row above their totals, summary, signature or IRS statement, as do a report's and the A/R aging's Total rows (#1047). A very long last line prints whole with the totals when the two fit on one page and moving it leaves the page before at least half full; otherwise it is cut once, between two of its own printed lines, so that only its last two lines (or what runs past a full page) go onto the totals' page; a line taller than what is left of its page, such as a description typed with many line breaks, carries what the page break leaves, with none of it stranded; on a bid with tables the long scope line is not the last printed row (the allowances, alternates and unit prices follow it), so it breaks where the page ends like any table row and its rest opens the next page above the allowances (#1181); and the totals no longer start a page alone under the column headings; the cut follows the layout that actually prints, whatever the fonts, a blank line in the description counts as a line, and no line is stretched to the margins; every row's Qty, Rate and Amount sit beside its first line, a cut row's included (#1120, #1137, #1138, #1157, #1160); the totals box keeps its width at the right edge and grows to the left when a label or figure needs it, so no totals label wraps (#1158), and the giving statement's, customer statement's and deposit slip's summaries and the pay application's certificate do the same, where a label wrapped or, on the statement, a figure ran past the page (#1172); every totals table keeps one right edge whatever the amounts, on all ten documents that have one (the giving statement and the pay application included, whose gift table and line detail give their figures less room as the amounts grow), and a pay application no longer runs past the margin at seven figures (#1179); in a browser's print, long notes end together with the footer, which never stands alone on the last sheet (#1121); and the giving statement's dates and amounts no longer wrap, so 45 gifts fit on two pages again (#1122). Every page after the first is headed with the document and its page, "Invoice 1001 · Page 2 of 3", so a loose sheet says where it came from (#1035). On the invoice, estimate, credit memo, purchase order and bill the dates and terms sit in a short list beside the title, not in a band across the page, so the line table starts higher and page 1 holds more rows; the same fields print (#1041). On a Mac, Print prints the PDF of a document or a report, at its own size, so the printed pages are the saved ones (#1030, #1040), and a landscape report opens the print panel on Landscape (#1044).

**Line breaks in a description print (#1157).** A line's description typed on several lines printed as one run-on line. The invoice, sales receipt, estimate, credit memo, purchase order and bill, the change order, pay application, statement, check, deposit and giving statement now print each break where it was typed, blank lines included, a deposit memo on a line that was never invoiced too (#1169).

**Long words stay on the page (#1209).** A word longer than its space on a printed document, form or report (a web address, a tracking number, a name typed with no spaces) took the width from what was beside it, and put Qty, Rate, Amount and the totals off the paper. It now breaks inside the word, and a description never takes room from the figures. A deposit slip's Received from, Check # / Ref and Method, a customer statement's Number, a giving statement's Reference and a pay application's Item are on one line while they fit and wrap in their own column when they do not; a check's payee (check on top), a pre-printed deposit slip's check numbers and account name, and a mailing label's lines are cut with an ellipsis. On a report, a reference that is one long number (a wire's trace number) or numbers with commas or points in it wraps in its column instead of printing over the description or pushing the General Ledger's Balance past the margin, while an amount up to thirteen figures and cents prints whole on one line, its minus sign with it. The line at the top of a document's later pages wraps inside the top margin when its number is long, and a deposit's long account name or Slip # wraps beside the date so Items stays inside its box. A long last line written without spaces, or broken after a hyphen, is divided between its page and the totals' page at a line of the text.

**Your own layouts for printed documents (#1235).** A firm that prints on its own invoice or statement layout can put its copy of a template in a **local templates folder** instead of mounting files over the built-in ones: on a server, the folder named by `SLOWBOOKS_LOCAL_TEMPLATES_DIR`; on the desktop, a `local-templates` folder in the app's data folder, then a restart. A template there replaces the built-in one of the same name, and everything else (the shared parts included) stays the built-in template, so an upgrade still brings every change that was not replaced. It is off unless the server's operator turns it on: nothing in the app, a company file, an import, a restore or an upload can name the folder or write into it. A local template with a mistake in it is refused by its name and line on Print, PDF, email and the batch sends, never quietly swapped for the built-in one. Contact support (beside About) lists which built-in templates are replaced. The employee portal, the pay page and email bodies are not affected. [docs/local-templates.md](docs/local-templates.md) says how to turn it on under Docker, on a server install and on the desktop, what each template prints and the data it receives, and that a local template is the installer's own code, not checked on an upgrade.

**A sale ahead of its receipt is costed at a figure of its own (#1008).** Selling an item before its bill is entered used to post cost of goods at $0 when nothing was in stock. Such a sale is now costed at the latest cost the item came in at, else the item's cost, and the books stay tied: Inventory on the ledger equals quantity times average at every step, and the receipt that fills the gap posts only the difference to cost of goods on its own date.

**A show-password eye (#970).** Every password field, the sign-in page, the Unlock page, the encryption dialogs, Users and the Settings secrets included, has a button at its end that shows what was typed while pressed and hides it again, named for a screen reader.

**The hare on the From QuickBooks pages (#979).** The three Interoperability sections and Migrate Data's QuickBooks Online source carry a small hare mark, the counterpart to the tortoise, and the migration guide opens with it; nowhere else.

**Helper text behind the tortoise (#977).** The gray lines that explained a field once and then sat on the page for good now sit behind a small tortoise button beside the field or the section heading, so the forms and pages are cleaner. Click it, or press Enter or Space, to read the note; Escape, a click elsewhere or Tab closes it, one is open at a time, and nothing opens on hover. The text stays in the page, so a screen reader still reads it at the button and at its field, the button is reached by keyboard like any other, and a read-only sign-in can open the notes in a locked form. Settings, Banking and Interoperability have one tortoise per section, listing each field with its description; a report's header line keeps its dates and basis in the open with the explanation behind a tortoise; and **Find a setting** searches the notes too. Warnings, errors and lines that say what state something is in stay in the open. The words are the same as before. A field's note takes focus as it opens, so VoiceOver and other screen readers read it, Escape puts focus back on the tortoise and Tab goes on to the field, and the note is no longer read as part of the field's name (#1123); Tab out of the page's last note closes it (#1124); and the tortoise's "i" is larger and darker, so it no longer reads as a dot (#1125).

**Estimates: an email template (#957, from #956).** Settings → Email Templates has an `estimate_email` template beside the invoice one: the subject and body an estimate's Email sends, with the estimate's number, total and expiration date and the customer's and company's names to hand, created by Seed Default Templates and previewed against a real estimate. The dialog's Message still goes on top, a typed subject still wins, and with no template saved the email reads as it did.

**Bank feeds: transfers in the To review list (#948).** The Category list in a bank or card account's To review list shows your other bank and card accounts under their own "Transfer to another account" heading, so moving money between two of your accounts posts as a transfer with one Add, and the other account's feed line offers Match when it arrives; the bank-feeds guide says how. A SimpleFIN request waits two minutes before giving up (it was thirty seconds, too short for a bridge refreshing several banks), `SLOWBOOKS_SIMPLEFIN_TIMEOUT` in the `.env` sets it, and a sync that still times out says how long it waited (#1002); a bridge that cannot be reached at all says so, with the time measured, instead of naming a wait that never ran (#1017).

**Bank feeds: a memo, Add selected, a wider Match, payments from a feed line, and rules that name a customer (#1049, #1050, #1053, #1056, #1063, #1064, #1075).** Each To review row has a **Memo** box, kept with the row's other picks and posted as the entry's memo by Add and Add all (#1049). Each row has a box to tick it, the header ticks every line shown, a bar above the list sets a category, class, job, vendor or customer on the ticked lines, and **Add selected**, beside Add all, adds just those, naming any line that cannot post and why (#1053). Match looks back 30 days, 90 days, a year or all dates, the range kept for the sitting (#1050). On a money-in line Match offers **Receive payment…**: pick the customer, apply the deposit to their open invoices, oldest first, and it posts one payment in the feed's account, matched to the line, with anything not applied left as the customer's credit; a money-out line offers **Pay bills…** the same way, leaving a prepayment to the vendor; voiding the payment puts the line back in To review, and a read-only or accountant sign-in is refused (#1056). The name picked on a line, or the rule's vendor, is now the entry's payee in the register, with the bank's own text kept as the memo (#1063). The To review row shows the class, job and vendor a rule gives, where nothing was picked, and a `*` in a rule's pattern ("T-MOBILE*") matches anything (#1064). A bank rule can name a **customer** for money in, beside its vendor for money out, and carry a **memo**; the rule's customer becomes the deposit's payee and its income line's customer, so the deposit counts for that customer in Income by Customer, a name picked or memo typed on the line still wins, and Rule… from a line carries the line's customer and memo into the new rule (#1075). A star the bank prints is typed `\*` in a pattern (`SQ \*` for "SQ \*JOES DELI"), and the upgrade writes every existing rule's stars that way, so each rule files exactly the lines it filed before, while `*` stays the wildcard for rules written with it; Rule… from a statement line and a vendor's own bank rule write the payee's or the name's stars as stars, the form's tortoise explains both, and the list and the form say a pattern with a star in words ("Reads: “SQ *”") (#1111). A pattern of only `*` or spaces, which saved and matched nothing, is refused in a sentence on the form and through the API (#1112). Add selected, and **Add all categorised**, name each line they did not add, by its date, the bank's text and its amount, with its own reason, as a warning rather than a success, and those lines stay ticked; the API's `skipped` entries carry each line's `date`, `payee` and `amount` (#1113). A To review memo over 500 characters is refused with "A memo can be at most 500 characters; this one has 501.", and the row counts the characters near the limit (#1114); Pay bills over a bill's balance, from the feed or Pay Bills, says "$150.00 is more than the $80.00 still due on bill FM-1.", as Receive payment does for an invoice (#1115). Three migrations add the columns and rewrite the rules' stars.

**Checks: the memo and the dollar sign (#800, #799).** Paying a bill copied the bill's whole note onto the check's memo line. A **Check memo** choice under Settings → Check Printing now makes it the bill's reference ("Invoice 196132", the default; "Invoices 196132, 196140" for a check paying several), the bill's memo as before, or nothing; a memo typed on the payment wins, and the test check follows the choice. **Leave the dollar sign off the amount**, off by default, prints the figure as "1,234.56" for stock that prints its own "$", on every stock and in the test check.

**The check amount can be filled with asterisks (#1239).** Settings → Payroll and checks → Check Printing → **Fill the amount with asterisks** (off by default) prints two asterisks in front of the amount in figures, `$**1,234.56`, or `**1,234.56` with **Leave the dollar sign off the amount**, so nothing can be written ahead of it. The figures keep their right edge and the asterisks take room to the left; with the check on top, a payee's name long enough to be cut before the amount is cut 0.2 in sooner to leave them that room. It applies to the check at the bottom and on top, to plain, pre-printed and blank stock, to every print path and to **Print a test check**, saved or not. The amount in words, the stubs, the vouchers and the MICR line are unchanged, and with the box off a check prints exactly as before. Setting `check_amount_asterisk_fill`, `"true"` or `"false"` on `PUT /api/settings`.

**A long payee no longer prints over the amount on a check at the bottom.** With the check at the bottom and no address line under the company's name, or one, the payee's line sits beside the amount box, and a name long enough to reach the box printed over the amount. Such a name is now cut with "…" on one line just short of the box, with or without the asterisks or the dollar sign, for any amount; a name with letters the check's typewriter font does not have (circled digits, symbols, East Asian characters) is held short of the box as well. Every other check prints exactly as before: a name that clears the box, a check with both address lines (the payee's line is then below the box, and a long name prints whole), a payee the layout moves up or down clear of the box, a payee set larger than 12 pt, a payee set smaller than 7.5 pt on a check with one address line (a long name that small can still touch the bottom of the box), and the check on top. So does a check on which SlowBooks Pro cannot be sure where the payee's line falls: a company name or address line long enough to wrap or with letters the check's font does not have, or a payee the layout moves only part of the way off the box. Nothing else on the check moves.

**Payroll: each year's tables, the work state, the employer share and salaried L&I (#818, #825, #826).** A pay run dated in 2025 used 2026's federal schedules, state tables, Washington PFML and California SDI; every table is now chosen by the run's pay date, with 2025's and 2026's kept for federal withholding, Washington, California and Oregon (a 2025 run in another state uses 2026's figures and says so), and a pay date in a year with no tables is refused with a sentence. An employee with no work state was counted and charged as Washington; a blank work state now counts toward no state and the run says the state is missing. Settings → Payroll and checks → **Paid Leave Employer Share** sets, for Washington PFML and Paid Leave Oregon, whether the employer share applies as the agency determined it (yes, no, or follow the headcount at each run, the default), and the stub and the run say which applied and why. A salaried Washington employee with no hours entered is charged L&I on the state's 160-hour basis for salaried workers, prorated to the pay period, and the stub says so; hours entered win.

**Form 940: the 2026 credit reduction (#809).** A California employer's 2026 Form 940 now carries the Schedule A credit reduction from the Department of Labor's final 2026 list: line 11 at 1.5% of its FUTA taxable wages, and line 12 with it. No other state or territory has a 2026 reduction; the Virgin Islands repaid its advances, so a Virgin Islands employer's 2026 form is unchanged.

**Online payments: a clearing account per provider, and payouts (#583, #584).** A Stripe, PayPal or Square payment posted its gross to Undeposited Funds, its fee was never booked, and the provider's net, batched payout matched nothing. Each provider now has an opt-in **clearing account** (Stripe, PayPal or Square Clearing, made on demand, or one you choose): with it on, a payment posts to the clearing account and the fee the provider reports posts to Merchant Account Fees in the same entry. A deposit in the bank review queue whose payee names the provider offers **Payout…**, which clears the gross from the clearing account, books any fee not yet booked and leaves the net in the bank; **Record payout** on the provider's settings card does the same without a feed, and the card shows what is waiting for payout. A refund or dispute reverses against the clearing account. With it off, nothing changes.

**The bank register: Sort, Open at, and To review that keeps its picks (#903, #904).** Beside the register's filters, **Sort** reads the list Oldest first, as before, or Newest first, which puts the entry row and the newest entries at the top under To review, each running balance unchanged and the balance brought forward last. **Open at** chooses where a register opens, at its newest entries or at the top of the page; not chosen, a register with lines waiting in To review opens at the top and one with none at its newest entries. Both are kept per sign-in. The To review count is a link to the list, and **Jump to newest** and **Jump to top** move the page, and from the keyboard the focus too. In To review, the Class, Job and Name (a vendor, a customer, or a typed name) picked on a line are kept on that statement line as they are picked, the way its category is: another line's Add, Add all categorised, Match, Exclude or Rule…, and a reload, no longer clear them. Add, Match or Exclude on one line takes only that row out of the list, leaving the rest as typed, and **Rule…** carries the line's vendor, class and job into the new rule. `PATCH /api/banking/transactions/{id}` takes the picks.

**The register's category lists name a sub-account with its parent.** In the bank register a sub-account showed by its own name only, "8127" at the top level where the Chart of Accounts nests it under Telephone Expense. The quick-entry row, the To review lists (each line and the bulk bar), **+ Entry** and its split lines now read "Telephone Expense: 8127", each sub-account under its parent in the chart's order; typing either name finds it, the quick-entry list keeps its width with the full name in its tooltip, and an account made with the register's quick add is named by its path too. A sub-account of an inactive parent still reads with the parent's name, and only active accounts are offered, as before. The other account pickers in the app are unchanged.

**Import Bank File offers .qbo files.** The register's Import Bank File window listed only .ofx, .qfx and .csv files, so a QuickBooks Web Connect (.qbo) file was grayed out or hidden in the file picker, although SlowBooks Pro reads one (it is OFX inside). The picker offers .qbo, and the window's hint, the unreadable-file message and the guides name it. How a file is read did not change.

**Edit entry saves the Job and Customer it shows.** In a bank or credit card register, **Edit entry** said "Entry saved" while dropping two fields: a changed or cleared Job (the entry kept the one it had when the form opened) and a Customer picked on a money-out entry. Both now save, and an edited job is checked against the entry's customer as a new entry's is.

**Match offers the open bills when nothing matches.** On a To review line with nothing to match, the Match dialog said "Nothing in the books has this amount" and kept the open bills behind a folded **Pay bills…** button and a vendor pick, so the open bills looked missing, on bank and credit card accounts alike. With nothing to match, the pay panel now opens by itself and the sentence names Pay bills (money out) or Receive payment (money in). With no vendor known, the dialog picks the vendor the bank's text names, else the one vendor with an open bill for the line's amount, else asks for the vendor in a sentence; money in does the same with customers and their open invoices.

**SimpleFIN: new accounts, replacement cards and a new token (#905).** An account added at SimpleFIN later, or a replacement card (which comes through as a new account), had no clear way in, and the only way to read the list again or bring in a fresh setup token was to disconnect and map every account again. On Banking → Bank Feeds (SimpleFIN), an administrator's **Refresh accounts** reads the provider's account list again, balances only: an account that imports nowhere is marked *New — not mapped*, and a mapped one the provider no longer reports stays in the table as *Gone from SimpleFIN*, its mapping kept. **Move this mapping to…** hands a mapped row's SlowBooks account and its Reverse signs choice to another SimpleFIN account in one step, so a replacement card carries on in the same register. Each feed keeps its own last sync, so a feed mapped later takes the full first sync instead of the others' overlap. **Update token…** claims a fresh setup token and keeps every mapping, Reverse signs choice and sync date, naming any mapped account the new connection does not report, and a refused-credential message points there instead of to Disconnect.

**Company files from before 2.29.0 (#769).** A company file or backup last opened before 2.29.0 is no longer upgraded by this release: it is left as it is, and the app says, in one sentence with the link, to open it once with 2.31.14 and then upgrade; the company picker shows the note under the file's name, a backup from before 2.29.0 is refused before anything is written, and every other file opens as before. Every release since 2.29.0 has been offered on start-up, so only a file nobody has opened since then is affected ([INSTALL.md](INSTALL.md)). A company file last opened by a newer version of SlowBooks Pro, which showed "Can't locate revision identified by '…'" or a generic start-up error, is now read before anything migrates it, and the company list, opening it, Server Edition and the server's start-up say "This company file was last opened by a newer version of SlowBooks Pro, and this version cannot open it. Update SlowBooks Pro to open it; the file was left as it is." The file is not changed (#1117).

**A company whose file is gone (#1054).** A company whose file was deleted from the company folder by hand stayed in the desktop's companies list, and clicking it gave only an error. It now shows grayed as **Missing**, with **Remove from list**, which takes the entry off the list and changes nothing in the company folder; the list never opens a missing company on its own at start.

**A bank rule can add its vendor.** The Vendor box on the bank rule form now has **+ New Vendor**, with a name box, as the Bill and Expense forms do, both on Banking > Bank Rules and from **Rule…** on a To review line. When the line's Name is not one of your vendors yet, **Rule…** opens the form on **+ New Vendor** with that name filled in, so one click on Create Rule adds the vendor and the rule together; a name that is already a vendor picks that vendor, as before. A name close to an active vendor's uses that vendor rather than adding a second one. If the vendor cannot be added, the rule is not saved and the message says why; if the rule is refused after the vendor was added, the message says so and the form keeps the new vendor picked for the next try. The line stays in To review with the new vendor as its Name, and it and the other waiting lines the rule matches show the vendor, the way a rule naming an existing vendor does. A read-only or accountant sign-in is not offered **+ New Vendor**.

**QuickBooks Desktop IIF addresses come in where they belong (#1273, @JohnH-code).** A customer's bill-to and ship-to now come in from QuickBooks' own bill-to and ship-to lines; before, a customer exported by QuickBooks Desktop came in with no address at all. A first line that is the customer's name is left off, and every other line is kept in order. A vendor or customer entered street-first ("1200 Lakeshore Road", then "Springfield, IL 62704") comes in with its street as the street, not as the company; a company named with a number, such as "84 Lumber Company", stays the company. When the city line is not on the fourth address line, as in many QuickBooks files, it gives the city, state and ZIP instead of staying in the street. A two-word postal code ("Ottawa, ON K1A 0B1"), a ZIP+4 and a city line with no comma ("Bayshore CA 94326") are split correctly, and a reference note such as "Store ID 55012" is never taken for a city. A vendor's company comes from the file's company name when the first address line is empty or the same name. Every other address reads exactly as before, and SlowBooks Pro's own customer and vendor export imports back unchanged. The QuickBooks migration guide says how the lines are read.

**The account drill-down shows each line's own memo (#1274, @JohnH-code).** An account's drill-down showed the transaction's description on every line, so a migrated loan or advance account read "Expense: Harbor Supply" row after row and the reason for each entry was hidden until you opened it. The column is now headed Memo and shows the line's own memo ("Fund quarterly tax"), with the description standing in when the line has none; Save PDF and Save CSV show the same column. A memo that only repeats the payee or the description, whatever its case or spacing, is not shown twice. Register entries read as before, and the General Ledger is unchanged. For API users, the account-transactions and bank register entries gain a `memo` field.

**The Amount Due box can be left off invoices (#1275, @JohnH-code).** The Amount Due box beside Bill To repeats what the invoice already shows: the due date under the title and the balance in the totals. Settings → Sales documents → Payment Terms now has **Show the Amount Due box on invoices** (for a nonprofit, "on pledges and invoices"), on by default so nothing changes until it is unticked. Unticked, invoice and pledge PDFs and Print views print without the box, and the due date and the balance still print where they did. The invoice email's Amount Due line is unchanged.

**Search finds a vendor's or customer's documents by the name (#1276, @JohnH-code).** Typing a vendor's name or company in the search box now also lists its bills, checks, bill payments and register entries. A customer's name or company also lists its invoices, sales receipts, estimates, credit memos, payments, and any deposit or register entry with a line naming it. Inactive vendors and customers count too, since their history is still theirs. In every section, a document found by its own number, reference, memo or amount is listed first, newest first, and the name matches follow, so a name that holds what was typed ("84 Lumber" when searching 84) never pushes an exact match out of the section. A customer or vendor in the results now opens its own page instead of the whole list.

**A sign-in that has been ended can no longer set a password.** Setting your own password now checks first that the sign-in is still good, the way every other page does; one that was ended by a password reset, a password change, Sign out, a role change, deactivation, an end date or being left idle past the idle limit is signed out instead, and the password is left as it was. Of two sign-ins with the same one-time password that set a password at the same moment, only one goes through; the other is signed out. The sign-in screen's status check and Switch company do the same, so an ended sign-in is shown the sign-in screen rather than told it is still signed in, and Sign out from a sign-in already ended by a password change or reset, Sign out elsewhere, a role change, deactivation or an end date now signs out only itself, leaving the person's current sign-ins alone. An invitee's first password, a change made with the current password, and every other way of signing in and out work as before.

**A SlowBooks Pro server on the public internet now asks search engines not to list it.** Every page and API response, from the sign-in and unlock screens to the employee portal, the pay page, the API, files and error pages, now carries `X-Robots-Tag: noindex, nofollow, noarchive`, and the app's own pages and the portal and pay pages say the same in a robots meta tag. Before, a server reachable from the internet could be listed like an ordinary website, with the company's name showing on its sign-in screen; nothing behind the sign-in was ever shown. `/robots.txt` now answers without a sign-in, with no company open or a company still locked, and allows crawling on purpose: a search engine reads the noindex only on a page it is allowed to fetch, so an address it already lists drops out the next time it is crawled, where a robots.txt that blocked it would leave the bare address in the results. This is no substitute for the sign-in and a strong password; INSTALL.md and the cloud hosting guide say so, and how to ask a search engine to remove an address sooner.

**The Windows portable .zip starts after a plain Extract All.** Extracting a downloaded `SlowBooksPro-windows-x64.zip` with Explorer's Extract All copies the download's internet mark onto every file, and Windows then would not load the app's own .NET DLLs, so the window never opened and the message wrongly blamed WebView2 (seen in 2.32.0 beta 2). The portable copy now removes that mark from its own .NET DLLs (the ones in `_internal\pythonnet\runtime` and `_internal\webview\lib`, which Windows refuses to load while marked) when it starts, as Properties → Unblock does, and says so in one line in `launcher.log`; the exe, its scripts, its other DLLs and every other file keep the mark, and it does nothing unless its files are in the `_internal` folder beside the exe. The installed app is untouched. If the mark cannot be removed (a read-only folder), the message names the real cause and the steps: right-click the downloaded .zip, Properties, tick Unblock, OK, extract again, or use the installer. INSTALL.md and the README say to unblock the .zip before extracting and to extract each version into its own folder.

**Server Edition starts with debug off (#812).** A Server Edition host set `APP_DEBUG=true` to serve plain HTTP on the local network, which also switched off the start-up checks on the encryption key. It now starts on its own switch, `SLOWBOOKS_SERVER_EDITION=1`, which waives only the plain-HTTP refusal; the launcher writes it, and a host set up before 2.32.0 has `APP_DEBUG=true` turned off at its first start after the update. The launcher keeps an env file `SLOWBOOKS_ENV_FILE` already names.

**Going back to an older version on PostgreSQL (#1219).** The written restore steps failed partway when an older backup was restored over a database a newer version had upgraded, and left most keys dropped while the guide said the old data stayed in place. The operations and cloud hosting guides now drop and recreate the database first and restore in one transaction, with the exact commands for the production compose file and for a native PostgreSQL and a check of the backup before the drop, and say what a failed restore leaves behind. The backup command that failed under the production compose file is corrected, and the setup step no longer writes the database password line into `.env` twice. A Docker build can name its commit in About (`2.32.0+<commit>`) when built with `SLOWBOOKS_COMMIT` set; INSTALL.md shows how.

**A field ticket says why an amount is "Set on save", and a refusal says back what was typed as typed (#1214).** On a field ticket a Cost or Bill whose rate is left blank, to be filled in when the ticket is saved, reads **Set on save**, and why was only a tooltip on a cell that takes no focus. While any amount reads so, a note under the lines now says why, in the open: "Set on save: the rate is blank, so it is filled in when the ticket is saved: the employee's, equipment's or item's cost rate, and the bill rate from the cost rate with the job's markup.", and a screen reader hears it on each blank rate it is about; the note is empty once every amount is known. A refusal that repeats what the request carried (a name, code or account number already taken or not allowed, an unknown cost type, a payment term, an uploaded file's name or type, a filter or parameter the request does not take, an account typed into a setting, a company file name or server database name already in use) now words its own sentence in the company's vocabulary and leaves the typed text as typed: in a nonprofit a second class named Customer Care reads "Fund 'Customer Care' already exists", and an Always CC of "not a customer" is no longer said back as "not a donor". A refusal that names a record already in the books, or that is put together deeper in the app, can still have that name reworded.

**A final pay application closes its job in one document (#1228, @DawnofGenX).** The last application on a job can bill the period's work and release everything the job is holding — the retainage held through the earlier applications *and* what the application itself holds on the work it bills — so the job closes without a release-only application after it. The save guard reads the same held-to-date the preview shows (net of this release, which cannot go below zero) and names the amounts as money: "the release of $10,524.54 is more than…" and "Retainage to date would be -$1,000.00", the release and the hold both with their separators.

**Release retainage is dated the release day, asks in a dialog, and cannot come before the retainage was held (#1227, @DawnofGenX).** Releasing a subcontractor's retainage on a purchase order dated its `RET-` bill on the purchase order's date, so a release made in November on a September order posted into a period already reported and sat in A/P Aging as past due the day it was made. The bill, its due date from the vendor's terms and its journal entry now take the release date. **Release retainage** asks for the amount and the date in the app's own dialog, the date in a date field starting at today, where two typed prompts could send a date the server answered with a raw validation message; an API call that sends its own date keeps it. A release is refused only when the purchase order's bills had held less retainage by the release date, or by any later day a bill or release is dated, net of the releases dated by then, than the amount released, in a sentence with the day that falls short, its figures and the first day enough is held: "A retainage release of $2,400.00 can't be dated Sep 1, 2026: by then PO-0001 held $1,200.00 of retainage not yet released. Enough is held from Oct 15, 2026." A partial release between two holding bills, a release again after a void, and a release dated today with a later holding bill all go through. The contractor guide says what date a release bill takes.

**A change order from a signed field ticket bills the ticket's rates (#1226).** A change order made from signed T&M tickets, directly or through a potential change order, priced each line at cost plus the job's change order markup, not at the bill amount the owner's representative signed. Each line now sells for the ticket line's bill amount (quantity × bill rate) while its cost stays the cost; the markup is the line's own, so the change order's Markup % does not move these lines. When a line cannot be brought to the cent (no cost to mark up, or a bill far above its cost), the message shown right after **Make change order** names the line and says why (it is the response's `warnings`); the change order's form does not repeat it afterward. Change orders typed in by hand and subcontract change orders are unchanged.

**Save Budget no longer doubles a budget seeded from an estimate.** After **Seed from an estimate**, the next **Save Budget**, even with nothing changed, wrote a second, manual copy of every estimate line (since 2.30.0), so every job report counted the budget twice while the budget screen still looked right, and on an accepted contract a plain save got past the budget lock. An untouched save now changes nothing, a locked budget included. An amount edited on an unlocked cost code replaces that code's lines with one manual line; one edited on a locked code is refused, as the lock intends, except setting it back to its contract amount. The screen shows the sum of a code's lines and where they came from (estimate, manual, mixed, locked). **If a job's budget was doubled by an earlier version, open the job's budget and press Save Budget once:** the reports then read the budget once. On a cost code whose estimate had more than one cost type, the screen shows that code as mixed, at more than the estimate; type the estimate's cost and revenue for that code, then Save Budget. Change order lines are left as they are.

**Job Cost Detail files a pay application's revenue by cost type.** A pay application's invoice lines carry a cost code and no cost type, so Job Cost Detail put all of a code's actual revenue under the code's default type ("Other" for the seeded codes) while the estimated revenue was spread by type: the totals were right and the by-type rows were not. The cost tree (on screen, in the drill-down, the PDF and the CSV) now spreads that revenue over the code's budgeted cost types in proportion to their budgeted revenue, to the cent, with the remainder on the last; a code with no budgeted revenue keeps it on its own type. The totals, the section table, the ledger and the invoice do not change, and books already in use read right at once.

**Return unspent on an allowance asks for the amount.** **Return unspent** on a contract allowance had no amount box and always returned the whole remaining figure, and "used" counts only approved allowance-funded change orders, so a contractor who billed the allowance and posted its cost without a change order would credit the owner the whole allowance. The dialog now has an amount box (the remaining figure to start, never more); the allowance summary and the Contract tab show the job cost posted on the allowance's cost code ("Used $0.00 · Cost posted $4,200.00 · $5,000.00 left"); and when more cost has posted than the change orders record, the dialog warns with both figures before the return is made. What counts as used is unchanged, and the warning does not stop the return.

**The WIP warning about a finished job says what the screen does.** The warning on a job billed in full, its retainage collected and every commitment closed that still shows cost to complete said to close it because "a closed job reads 100% complete", while the schedule leaves a closed job off. It now reads: "If the job is finished, enter 0 in the Cost-to-Complete Forecast, or close the job: a job closed on or before the schedule's date is left off the schedule." The contractor guide's WIP section adds a year-end step: before posting the year-end WIP entry, a job that is finished but not yet closed gets 0 as its cost to complete (or is closed on or before the entry's date). The guide also says that the invoice a pay application's Approve posts starts as **Sent**, meaning issued with the application, not emailed.

**The contractor guide matches the app.** [docs/contractor-mode.md](docs/contractor-mode.md) was read against the app and corrected: a purchase order's button in construction mode is **Sub pay app** (not "To Bill"), which is also how a supplier's invoice on a PO is entered; the use tax rate is under Settings → Sales documents → Invoice Defaults; Job Cost by Vendor is open to every company; and the WIP schedule's **Post adjusting entry** is for an administrator or accountant. It now covers **Release retainage** on a pay application, with a worked example and the warning that one Retainage % applies to all work to date, so lowering it releases part of what was already held; voiding an estimate, the Estimate Closing Rate report and a bid job set to Pending; the job's tabs and the change order steps; what a pay application's This period, Approve and PDF are and the Lien waiver choice; a field ticket's rates, its Bill? box and attaching the signed paper; the WIP schedule in plain words with an over-billed and an under-billed example; and three more things the mode does not do (contract time on a change order, billing cost plus a fee, an AIA certification block).

**Fixes to documents and money (#802–#805, #807, #815, #819, #822, #827).** Quick Entry charges sales tax as the invoice form does, at the customer's rate or the company default with each line's Tax box honored. Receive Payment and the invoice's apply never apply a row twice when the server refuses part-way. On the cash basis the payment that settles an invoice carries the rounding cent, so a part-paid invoice's income and tax end equal to the accrual books. The dashboard's Monthly Revenue leaves out the WIP entry and its reversal. A voided invoice's and a voided bill's PDF print VOID, every document PDF follows the A4 setting (the setting says that checks, labels and the IRS forms stay on Letter), and an install without WeasyPrint answers a PDF with a sentence naming what to install; one with WeasyPrint but not the libraries it loads answers every PDF with that sentence, where the second PDF stopped the server (#1088, @GrogHills). A pay-application invoice with no lines names what it bills on its PDF and the pay page, and a hold-and-release pay page shows its retainage rows. A second SimpleFIN feed into one account is refused. Copy Payment Link is a bookkeeper's: a read-only or accountant sign-in or token is told so, and the customer's page stays public. On the due date a collections reminder says the invoice is due today, not 0 days overdue. A class that is no class of this company is refused in a sentence on every write that takes a class (documents and their lines, journal entries, bank-feed adds and picks, rules, transfers and the rest) instead of posting under "Unknown"; an archived class is taken where it was before (#1116). The purchase order and vendor credit forms have **Remove line** beside each line's move and insert buttons, reached by the keyboard and named for a screen reader, and the saved document's Activity reads "Line removed" (#1189).

**The page you choose is the page you get.** The app draws its first page only after several start-up requests return, so a page chosen meanwhile (a sidebar click on a large company while the Dashboard was still loading) could be drawn and then drawn over by the slower Dashboard, with the address and the sidebar still naming the page chosen. The last move now wins: a page change overtaken by a later one draws nothing, and a document link overtaken while its list loads no longer opens its dialog over the page moved to.

**Fixes to the window and the API (#810, #811, #813, #816, #817, #823, #828).** In the desktop app every Print window opens at a short localhost address, so the printed footer no longer carries a long `data:` string. The Journal Entries page opens on the current fiscal year a page at a time, where a large book took minutes; `GET /api/journal` takes `skip` and `limit`. An open window re-reads settings changed through the API, and a change of company type through the API answers with a note that an open window shows the new type once it is started again. An email refused for its recipient no longer reads as an unreachable server, and `last_emailed_at` carries its offset. Every build names its commit, `2.32.0+<sha>`, in About and in Contact support's diagnostics on Windows too. The response shapes were settled for the stable API: invoices and bills carry `payment_term_id`, a new sales receipt answers `customer_name`, and the routes that differed from their siblings answer as they do. And smaller things: All dates' Prev and Next disabled, the budgets grid naming sub-accounts by their path, dark placeholders that no longer read like typed text, the company picker following Text size, the bar's button named Bill Quick Entry as Alt+B is, the recurring form offering all six frequencies, a Window menu on the Mac, and void and closed-period refusals that name the document and the date. On a computer without Tesseract, Enter Bill, Enter Expense and Sales Receipt open with the cursor on their first field, where switching off Scan Receipt left it nowhere (#1094, @GrogHills). Status colors on a table row under the pointer (a failed send's red in Recent sends among them) meet the contrast standard in both themes (#1180).

**Donate, and About (#889, #1147).** The sidebar's bottom link opens the project's Ko-fi page, **Donate →**, in place of the artists' call; the art is in hand, and About keeps the artists' credits, with a short request under them to support the project through the same page (#1147). About now says only that SlowBooks Pro is not affiliated with, endorsed by or sponsored by Intuit Inc., Mercury Technologies, Inc., SimpleFIN or any AI provider.

Migrations `a4c8e2f6b1d3`, `a4c8e2f6b0d3`, `b6e1d4a8c2f5`, `c7e3a9d5f1b4`, `b7d2e4f6a8c1`, `b8640a1c2e3f`, `b8640b2d3f4a`, `b8640c3e4a5b`, `c894a1e7d2b3`, `d897a2c4e6f1`, `e904b7c3a1d5`, `e986b4d2a7c3`, `e1055c0de4a1`, `f1049c2a7e5b`, `a1075c4d8e2f`, `c1064a5e7b2d` and `c1128e5a7d0f` (the head).

**Books Check reads the payroll sub-accounts.** The "Unpaid payroll liabilities" row now reads every account under 2300 Payroll Liabilities, including the sub-accounts a QuickBooks conversion brings over. Converted books could show a pass at $0.00 while the payroll taxes owed sat in those sub-accounts. Balances that came in with the import count as opening balances, so the row shows the real amount on both sides.

**Backups are readable only by the account that runs the app.** A new backup file is written for its owner alone on Linux and macOS; before, it took the system default, which on most machines let any account on the computer read it. Backups already on disk keep the access they have.

**A native install migrates the database the app opens.** With the database line in `.env` left commented out, as the example file ships it, `alembic upgrade head` tried a placeholder and stopped at a failed sign-in. It now uses the same default the app does. INSTALL.md creates the database user with `--createdb`, which Companies → New Company needs, and `docs/operations.md` gives the one line that fixes an existing install; the steps also set `.env` to owner-only, and the guide has the right count of starting accounts and names the fields the first-run form asks for.

**A bill saved from a form someone else changed says so.** The refusal named a line id and nothing else. It now says the bill was probably changed after it was opened, and to close it, open it again and make the change.

**An emailed PDF is sent as a PDF.** The attachment went out as a generic file type, which some phones and mail gateways show as an unknown attachment.

**The QuickBooks migration guide says which Desktop reports not to combine.** Transaction Detail by Account already brings every deposit, check, invoice and sales receipt, so also importing Deposit Detail, Check Detail or a Transaction Detail report filtered to invoices or sales receipts for the same dates posts those transactions a second time. The guide now says so in each place those reports are offered, says to make a backup before importing, and says how to spot a double import and undo it. It also says that receivables brought in that way have no invoices and age from the transaction date, that employees are not read from the lists file, and that an open invoice carried from QuickBooks Online has one summary line and no terms.

**Payroll and inventory docs say what the program does.** State unemployment is figured at the `SUTA_RATE` in the `.env` file (1.2% unless changed), one rate for every company and state on that install. New Pay Run takes total hours at the regular rate; overtime comes from time entries. Average cost is kept in the order documents are entered, a bill edited after its stock was sold posts the cost correction on the bill's date, and on the cash basis Inventory can read negative while a supplier's bill is unpaid.

### v2.31.14 — Cash basis after the retainage change, and sentences where there were errors

**Cash basis: a retainage payment recorded before 2.31.11 (#778, @ContractorKeith).** 2.31.11 changed what a payment recognizes on the cash basis when retainage is involved, but a payment recorded before that upgrade kept the cash lines the old rule wrote: held owner retainage counted as income and sat in Retainage Receivable on the cash Balance Sheet, and a paid retainage-release bill sat on 6990 Unapplied Cash Bill Payment Expense with no job, so a book already in use read wrong on the cash basis for as long as it was kept. The upgrade now rewrites, once, the cash lines of every payment applied to a document that holds or releases retainage, with the same recompute an edit runs, so each reads as a fresh posting does: income less the retainage held, the held part when the release is paid, the released cost on the held bills' own account, job and cost code. A payment dated on or before the closing date is left as it was and counted; the start-up log says how many payments and bill payments were rewritten and how many were kept. The pass also runs after a QuickBooks or IIF import and after a backup restore, so a restored older book reads right without a restart. The accrual books do not move.

**Purchase lines: the server refuses the control accounts (#785).** 2.31.13's picker left Undeposited Funds and Inventory out of Other accounts, but the server still took them from the API or an older record, so a bill line on Undeposited Funds reached Make Deposits as a payment waiting to be deposited, and a line on Inventory raised the Balance Sheet's Inventory with no item behind it. A bill, quick entry, a memorized bill, an expense, a card charge and a bill made from a purchase order now refuse a line on Accounts Receivable, Accounts Payable, Undeposited Funds or Inventory, on create and on edit, in one sentence naming the account and where such a posting belongs ("Line 2 (Deposit) can't post to 1200 Undeposited Funds, which holds customer payments until they are deposited; choose another account."). A line already saved on one of them keeps it until it is moved; purchase orders and vendor credits are as they were.

**A quantity or rate past its column is a sentence (#782, @ContractorKeith).** A line with a huge quantity at a rate of 0 was a 500: the line-size check passed because quantity × 0 is 0, and the quantity then failed in the rounding. A quantity, rate or unit cost too large for its column (99,999,999.9999 for a quantity or an estimate's unit cost; 9,999,999,999,999.9999 for a rate) is now refused before anything rounds it, whatever the other figure is, on estimates, invoices, bills, credit memos, vendor credits, purchase orders, recurring and memorized lines; a figure that is not a number was already refused and stays so.

**The forms' cents agree with the server (#783, @ContractorKeith).** The construction estimate form rounded a negative half cent toward zero, in floating point, so a deduct alternate landing on a half cent put the form's total a cent off the saved estimate and its PDF. The helper the invoice, sales receipt, credit memo and recurring forms share, and the purchase forms' twin, also rounded some quantity × rate products a cent under what the server stores (0.3 × 2.15 read 0.64 against 0.65). Every form now rounds half away from zero on the value's own digits, as the server does, and builds its totals from the rounded lines, so the form, the API and the PDF show the same figures.

**Recurring invoices: a frequency the generator does not know is refused (#779).** `POST /api/recurring` saved any word as the frequency and set `next_due` as if it were valid, so a schedule with a word the generator does not know would step monthly without saying so. Create and update take `daily`, `weekly`, `semimonthly`, `monthly`, `quarterly` or `yearly`, refuse anything else with a sentence naming them, and the OpenAPI schema lists the six.

**An invoice records its last email, and every role reads the send log (#780, #781).** An emailed draft looked the same as one nobody had sent, so a client could not tell whether the customer had it and a retry could email twice. `GET /api/invoices/{id}` and the list now carry `last_emailed_at` and `last_emailed_to`, from the newest successful send in the email log; the invoice's status is unchanged, and a failed send leaves them as they were. `GET /api/email-log` was an administrator's, and a token cannot be one, so no integration could confirm a send: a bookkeeper, accountant or read-only sign-in or token now reads it, with the failure's sentence in place of the raw SMTP error, every row names the document it was sent for (`entity_type`, `entity_id`), and the administrator's view is as it was. The Recent sends page in Settings stays an administrator's.

### v2.31.13 — QuickBooks Online account numbers, and bills that pay a loan

**QuickBooks Online export: account numbers, the deleted accounts the reports leave off, and the Account List (#767).** A company with QuickBooks Online's account numbers switched on exports its statements with the number on each account's row ("4000 Memberships", then "Student Memberships" under it) while its Journal, Trial Balance and General Ledger write the account's own number in front of the whole path and leave the parents' off ("Memberships:Student Memberships", "1010 Operating:Operating Checking"). The import built the chart from the statements' labels, so every sub-account under a numbered parent came back "not present in the chart" and its balance was refused. The number now comes across as the account's number and the rest as its name, the Journal's spelling finds every account, and a second upload of the same export finds the accounts the first one made. A number the books already use on another account, or one SlowBooks keeps for a control account (2000 Accounts Payable, 2200 Sales Tax Payable …), is left off and the dry run names it. A zero-balance account QuickBooks marked "(deleted)" is off the statements and the Trial Balance; the General Ledger in the same zip lists it in chart order, so it is typed from its neighbours there with a note instead of stopping the import, and deleted accounts come across inactive with their history posted. The **Account List** report (Reports → Account List → Export to Excel), uploaded beside the zip, is read as the chart: every account's number, type and description in one place. A Balance Sheet or Profit and Loss exported from the Reports page, which has no indentation, is named once with where to get the right one instead of one error per account, and the dry run reports nothing else against the chart until it is exported again.

**Bills, expenses and card charges: a line can post to a balance-sheet account (#766).** The Account picker on a bill line, an expense's lines, a card charge, quick entry and a memorized bill offered the cost-of-goods and expense accounts only, so a loan payment entered as a bill could not be split between interest and principal the way QuickBooks' Enter Bills allows. The picker now adds, under **Other accounts**, the balance-sheet accounts a purchase can post to: a loan's principal, an escrow or prepaid asset, equity; bank and card accounts stay out, as do Accounts Receivable, Accounts Payable, Undeposited Funds and Inventory, the controls their own documents post to; a purchase order and the vendor's default expense account keep the cost accounts.

### v2.31.12 — Checks laid out field by field, report PDFs that keep every column, and payroll for API tokens

**Checks: move, size and bold each field on its own (#749).** Pre-printed check stock is not universal: one company's payee line sits right while its date sits too far left and its amount box wants a larger figure, and the nudges move the whole face together. Settings → Check Printing now has a **Field layout** table with a row for each field of the check — payee, payee address, date, amount in figures, amount in words and memo — and columns for a left/right and an up/down offset in inches from where the field prints today (−1 to +1, on top of the nudges), a text size in points (6 to 18; empty is today's size) and Bold. Each change moves or restyles that field alone: a field keeps its baseline as its size changes and nothing after it moves. **Reset field layout to defaults** empties the table, and **Print a test check** shows the layout as it stands in the form, saved or not. It applies to the check at the bottom and on top and to plain, pre-printed and blank stock. With nothing set, every check prints exactly as before. The API keeps it in one setting, `check_field_layout` (JSON keyed by field, each with only what differs from today: `x`, `y`, `size`, `bold`); a value out of bounds is refused with a sentence naming the field, and nothing is saved. The Amount in figures row's Size hint shows the size it prints at for the chosen check position, 14 at the bottom and 12 on top. On Ubuntu 22.04's Pango 1.50 the bottom layout's date box, which has no width of its own, was measured a hair narrow and printed its date on two lines; it no longer wraps on any Pango.

**Settings no longer reports unsaved changes from API token boxes.** A token with a ticked box in the API Tokens list (Can make backups, and in this release Can run payroll and Can import) made Settings, opened and left untouched, ask "You have unsaved changes in Settings. Leave without saving them?" and list Users and security among the groups with unsaved changes, and a box ticked on the new-token form before Create Token did the same; those boxes save through the token's own controls, so they are no longer part of the Settings form and Save Settings no longer sends them.

**A retainage-release invoice reads as one** (#751, @ContractorKeith). A pay application that only releases retainage (the last one on a job, with no new work billed) approves into an invoice with no lines, so the printed invoice showed an empty line table under a bold Total $0.00 with the amount owed further down, and the customer's pay page read Invoice Total $0.00. The invoice PDF, the invoice view and the pay page now carry one line, "Retainage release, PA-8-03", for the released amount; the $0.00 Subtotal, Tax and Total rows and the Retainage released row are dropped, and the totals read Current payment due, Paid, Balance Due (a voided release keeps its line and shows nothing due). `GET /api/invoices/{id}` adds `pay_application_number` and `release_only`. Nothing stored changes: no line is added, so the journal (DR A/R, CR 1150) and the reports are as they were.

**Report PDFs keep every column** (#753, #760, @ContractorKeith). The report PDF theme kept every amount column's heading on one line, so in a grid with a column per job or class a long job name set its column's width, eight of them were wider than a landscape page, and the columns past the edge and the Total never printed (on a twelve-job demo the year's P&L by Job lost about $183,000 of its income and both Total columns; the CSV was complete). Headings now wrap between words inside their column, amounts still never wrap, and the P&L by Job goes from four pages to two with nothing off the page. The **WIP Schedule** PDF's nineteen figures used to run off the right edge with a few jobs, Loss provision first (#760); the grid now goes over three pages of columns, each with the Customer and Job columns, the revised contract and the totals row, and the period line says which columns and which page you are reading ("columns 1–7 of 19 (page 1 of 3)"); every column prints on letter and A4, and the CSV and the screen are unchanged.

**API tokens can run payroll and the imports** (#755, #762, @ContractorKeith). An agent keeping the books through an API token could not run payroll: payroll, HR and the migration imports were an administrator's, and a token cannot be an administrator (#434, #659). Two opt-in permissions on a bookkeeper token, built the way "Can make backups" is: **Can run payroll** (`allow_payroll`) opens pay runs, tax forms and their audit history, benefits, deductions and employee records (read with pay fields shown, add and edit, year-to-date figures), and never a DELETE under employees, the self-service portal, direct-deposit bank accounts, documents, E-Verify, onboarding or the NACHA file; **Can import** (`allow_imports`) opens the migration imports, and a QuickBooks Online export's Employee Contact List comes in by a person's choice (the next paragraph). Both are off by default on every existing token, shown in the token list, and bookkeeper tokens only; a token still cannot be an administrator, manage users or tokens, change settings or restore a backup, and every write is audited as `token:<label>`. Migration `f3b9d2e6a1c7`. Two tax-form routes misbehaved for anyone (#762): a year out of range (`?year=99999`) was a 500 and is now a 422 (years 1900–9999), and a W-2 for an employee not on file produced a $0 form and is now a 404. The quarterly liability's last quarter of 9999 is due on the calendar's last day instead of raising, and the official forms under `/api/payroll/forms` take the same 1900–9999 bound (the 2.31.12 gate).

**Adding employees on an import is your choice.** Two imports could add people to the Employees list, which is an administrator's (or a payroll token's): the QuickBooks Online export's Employee Contact List, whose dry run said the list would come in for an import token that may not run payroll while the import then left it out, and QuickBooks Desktop's Time by Name by Job report, which added every person it did not know even for a bookkeeper with no permissions. Both now take an explicit choice. On Migrate Data the dry run names the Employee Contact List and how many people it would add (`employee_list`: `employees`, `included`, `may_add`, `note`), its `employees` count is what the import will add, and a tick **Bring in the people on the Employee Contact List** decides it (`include_employees` on `/api/migration/{source}/dry-run` and `/import`); under Interoperability → Import from Report CSV a tick **Add people who are not on the Employees list** does the same for a time report (`add_employees` on `/api/csv/import/qb-report`). Left out of the request, the people come in for an administrator or a token that may run payroll; for anyone else the list is left out, or the time report's entries for people not on the list are left out and named (`people_left_out`, `entries_left_out`) while everyone else's time comes in, and the page shows the tick off and locked with the reason. `false` leaves them out for anyone; `true` from a caller who may not add employees is refused (403) and nothing is imported.

**The customer payment page prints in the invoice's currency** (#761). The page an emailed Copy Payment Link opens hard-coded $ on Invoice Total, Amount Paid, Balance Due and the Pay button, so a EUR invoice read EUR 3,000.00 on its PDF and $3000.00 on the page the customer pays from. It now formats the way the PDF does: the invoice's code when it is not the home currency, plain dollars with thousands separators when it is.

**Apply Credit's sentence** (#757). When a credit memo's or vendor credit's Apply Credit is refused part-way, the toast ran the server's sentence into the next one ("Amount exceeds credit balance $0.10 to invoice 1164 was applied before it"), which read as a $0.10 balance; it now ends the server's sentence first.

**macOS: quitting the app** (#763). Quitting no longer shows "Could not open the native window" when the window had opened at its saved position. An error from the native window code after the window has opened is logged as one line in `launcher.log`, the window position is still saved, and the app closes normally; the startup message is kept for a window that really could not open, and no longer points at a missing packaged dependency. The window's position on a Mac is now measured the way it is restored, so a window on a second display of a different size, or one above or below the main display, opens where it was closed.

**macOS release build** (#758). The release script retries `hdiutil verify`, as it already did `hdiutil create`, on the runner's transient "Resource busy" and "Resource temporarily unavailable", keeping every try in the evidence; packaging only, no product change.

### v2.31.11 — Construction, gone through; checks on blank stock

**Construction, gone through** (#731, @ContractorKeith). Account mapping, the schedule of values through pay applications and retainage, change orders with effective dates, field tickets, WIP as of a date, use tax per bill line, the reports and their filters, and the upgrade of a company that already keeps construction books. In detail:

**Upgrading an existing construction company.** The upgrade posts nothing and leaves the books reading as they did: existing schedule-of-values lines keep crediting the default income account (4000), and a line added to such a job afterwards (a change order's, a new schedule row, the contingency line, a rebuilt schedule) credits the account the job's lines share, so the job keeps billing to one account; only a new job's lines default to 4050 Contract Revenue; a job closed before the upgrade has no close date, so a back-dated WIP reads it as before; a change order already approved keeps the day it was approved as the date it takes effect, except one whose line is billed on a draft or submitted pay application, which takes the earliest of that day, its own date and that application's date, so the open application stays saveable; voiding an allowance change order approved before the upgrade takes back exactly the cost it added.

**Also, in every company mode.** A misspelled or unsupported query parameter is now refused with a 422 naming the filters the request accepts, where it used to be dropped and the whole list returned. It applies to these routes only, in Business and Nonprofit companies too: A/R Aging and A/P Aging and their CSVs, P&L by Job, Job Profitability, Job Budget vs Actual, Job Cost by Vendor and a job's cost tree (each with its PDF and CSV), and the estimate, change-order, pay-application and field-ticket lists and a field ticket's purchase-order picker (the purchase-order list itself still ignores one). In a construction company every construction report (WIP Schedule and its post and void, Retainage, Buyout, Commitment Status, Change Order Log, Cost to Complete, Sub Compliance, Field Ticket Log and the rest, with their PDFs and CSVs) refuses them as well. Other lists and reports, such as the invoice list and the Profit and Loss, still ignore a parameter they do not read. `customer_id` on the aging CSV used to be ignored and is now refused, since the aging is always the whole company. **Job Cost by Vendor** puts vendor credits under their vendor with the bills they reduce. A delivery ticket that runs past what a PO line ordered is a 409 `over_receipt` until it is saved with `over_receipt: true`. Accept on an estimate warns when lines have no cost code (their budget lands on no code). A bill edit sends each existing line's `id`, and a line keeps its booked use-tax rate wherever it moves; a line sent without an `id` is a new line, and an `id` from another bill is refused. A bill edit sent through the API without each line's `id` treats those lines as new and re-posts their use tax at today's rate, so API clients should send every line's `id`. An amount that would not fit (a bill, purchase order, estimate or invoice line, a document's total after markups and tax, a change order's approval) is refused with a 422 instead of an error. Read-only and accountant sign-ins no longer see field-ticket Delete, Void and attachment buttons, the estimate Mark lost and Email buttons or a pay application's Delete they cannot use. A file can be attached only to a record that exists (a photo sent for a field ticket not yet made used to show up on the next ticket). A job is deleted only when nothing was made for it: one with change orders, pay applications, field tickets, estimates, purchase orders or other records says how many of each it has and asks for them to be deleted first, or the job marked inactive (a deleted job's change orders, pay applications and draft field tickets could appear on the next new job); deleting a job takes its budget and cost-to-complete figures with it, and a deleted field ticket takes its attached files.

**Construction maps to the books.** A schedule-of-values line carries its section, a revenue account (new **4050 Contract Revenue** unless changed) and a taxable flag, and each pay-application line credits that account with the job and section, so revenue by section now sits beside cost by section in the job cost tree, Job Budget vs Actual and P&L by Job (it all used to land in one income account with no code). Construction setup points the five starting cost types at Materials, Labor, Subcontractor Costs, 5400 and 5500, so a costed bill line with no account posts to the cost type's account. `docs/contractor-mode.md` has a new table of every construction document's entry, account by account.

**The WIP schedule.** Cost to complete nets cost types within a section, so a trade bid as subcontract and bought as material no longer reads its whole bid as still to spend and a finished, profitable job no longer shows a projected loss. Budget nothing has burned (general conditions, an untouched allowance) on a nearly billed job is listed as a warning; a closed job reads 100% complete; a job whose only budget came from change orders earns nothing; gross profit to date and backlog are on the grid, which opens full width. **Post** books the adjusting entry on the as-of date with a reversal the next day, to five new accounts (1360, 2060, 2070, 4060, 5600); **Void posted entry** takes both back.

**Pay applications.** The invoice is due by the customer's terms (it was due the day it was issued, "Net 30" hard-coded); the form has an application date; the PDF prints the sales tax and retainage this period and foots, with totals once at the end; an open draft can be deleted and picks up new schedule lines; the list's columns add up and Void shows only on the one application that can be voided, and not while a later application is still open as a draft or submitted (the refusal names it; delete that one first); tax is charged only on taxable lines, and the application that completes a taxable line trues the tax up, so tax billed over several applications equals the bid's to the cent; a draft dated before a change order leaves its line off unless an earlier application already billed it or left materials stored on it, and then its contract sum to date counts that change order, so its G702 foots against its G703. A new application starts each line at the stored balance the earlier applications left (an untouched line used to drop its stored materials), and an application's JSON carries its G702 rows as `contract_sums`. On a job with many earlier applications, each one opens, saves and approves as quickly as the first, and the Pay apps list loads in time proportional to what it shows.

**Change orders.** Approve takes the date the change takes effect (default the change order's own date), and every as-of report reads it; approving or voiding in a closed period is refused; an allowance-funded change order draws down the allowance's budget instead of adding to it; **Return unspent** on an allowance makes the deduct change order that closes it out.

**Estimates and buyout.** Convert to invoice is refused on a job that bills by pay application (it posted the whole contract a second time); Accept leads the list and awards the job, Mark lost and a Status filter are added; general conditions, insurance and bond are budgeted as cost, so budgeted margin is the fee; tax covers only taxable lines and their share of the markups; packages sort in division order; a commitment can be **Issued** from the screen (drafts counted as $0 bought everywhere); Buyout reads an allowance's amount as its bid, adds a Changes and a Spent, no commitment column, and reads change orders as of its date. Three common sections (02 41 19, 09 21 16, 23 00 00) join the standard list, and so do Fences and Gates (32 31 00) and a Fences and Gates trade package; an existing company gets the sections, and the trade package mapped to them, from **Load standard divisions and common sections**, and a construction company with no trade packages gets the standard set from it.

**The bid the owner receives.** The totals stay together; the contractor license number, a Project block, default terms, inclusions and exclusions, and an acceptance block print; **Show markup rows** off spreads the markups into each package's price; "Markup on allowances" and the status stay off the owner's copy; an accepted alternate is marked; **Email** sends the PDF.

**Cash basis and retainage.** Paying a sub's retainage release recognises the held cost on the job's own lines (it fell to 6990 with no job); held owner retainage is income only when the release is paid (it was counted when the invoice was paid, and 1150 showed as an asset).

**Reports.** Job Cost by Vendor reads each bill's vendor (every dollar sat under "No vendor"); A/R and A/P Aging read as of their date, so a past date ties to 1100 / 2000 with the invoices and bills paid since; a customer statement shows retainage held as its own line, not as due; a late fee stays in the aging. Commitment Status, Buyout, Job Cost by Vendor and the Field Ticket Log keep a job closed after their as-of date, and their `status` filter, like the Retainage report's, reads the job's status on that date. Job Profitability's PDF, print page and CSV say "(cash basis)" when run on cash basis.

**Sales tax and use tax on a job.** A contract can say the contractor pays tax on materials (the lump-sum rule in Florida and many states): its pay applications charge no tax and its material bills accrue use tax to 2220 at the company's use-tax rate (Settings → Sales tax → **Use tax rate**, setting `use_tax_rate`; blank follows the sales tax rate), shown on the Sales Tax report; a bill line's **Use tax** box overrides the rule either way (`use_tax` true or false on the line), and a memorized bill keeps each line's box into every bill entered from it. A pay application with taxable lines at a tax rate of 0 says where to set the rate while it is open; once approved, its tax stands and it says nothing, so a job upgraded with approved applications billed at no tax is not flagged on each of them. The Use tax column takes only its box's width, so Enter Bill and a memorized bill show every line column in a 1264-pixel window and scroll only in a narrower one; the wide dialog is 1300 pixels at most (it was 1280), and a line's move handle and buttons are one size on every font, so the move controls keep one row at that width.

**The contractor's dashboard.** Tiles for retainage owed to and by the company, over and under billing, backlog and committed not yet billed; receivables and payables say they exclude retainage. A **Retainage** report ties to 1150 and 2050; **Sub Compliance** lists subs with an expired or expiring certificate, no W-9, or a paid bill with no lien waiver, and the vendor list flags subs and colors the certificate date. The job Overview shows retainage, and Projected counts the budget not yet bought.

**Field tickets.** A job's Field tickets tab holds **T&M tickets** (signed by the owner's rep, then made into a change order at cost with the job's markup, or billed on a job with no schedule of values), **material slips** (stock onto the job as a Job Cost Entry at average cost, a return the reverse, a void at the booked cost) and **delivery tickets** (received quantity on a PO's lines, so a bill that runs past what was received warns). The **Field Ticket Log** lists T&M not yet billed.

A retainage-release bill can't be re-lined (it re-posted to an expense account).

**Checks on blank stock** (#739). Settings → Check Printing has **Print on blank check stock**: off, checks print as they did; on, the face carries the company's logo (when it has one), name and address, the bank's name and city, the fractional routing number under the check number, and a MICR line in the clear band at the foot of the check with the check number, routing number and account number in their standard positions, drawn by SlowBooks Pro, so no MICR font is needed. **Encode the amount in the MICR line** (off by default) adds the amount field. Each bank account keeps its own bank name, city and state, routing number (checked against the ABA check digit), account number (stored encrypted, read back as its last four) and fractional routing number, entered under the same heading by an administrator; with blank stock on, a check on an account without them is refused, naming where to enter them, before it is numbered. Every field already on the face keeps its place, in both layouts and in a batch, and the test print uses sample bank details whose routing number no bank is assigned. Blank stock and MICR toner are the printer's side of it: have the bank run a few checks first. Settings `check_blank_stock` and `check_micr_amount`; `GET`/`PUT /api/settings/check-bank-details/{account_id}`; migration `b4d2e7a9c6f1`.

**Checks: every page of a batch at the same height** (#740). In a batch (Print unprinted checks), the second and later checks printed 0.08 in higher than the first; every page now starts where the first does, so each check tears cleanly on stock perforated in thirds, check on top or at the bottom. A single check, and a batch's first page, print exactly where they did.

**Expenses.** Edit on an expense keeps every saved line's account in the Account picker, a liability, bank or equity split or an account since made inactive included, so a memo-only edit leaves the postings as they were (#745); a card charge's and a vendor credit's Edit keep theirs the same way. The Expenses list and the expense's View dialog have Edit beside View and Void, which opens the same Void and Replace form as the drill-down's Edit; a void expense has none (#746).

**Make Deposits: inactive bank accounts** (#741). Make Deposits, and Deposit To on Receive Payment, Enter Sales Receipt and Batch Payments, no longer offer a bank account made inactive in the chart of accounts, and a new deposit, payment, batch payment or sales receipt posted to one is refused, naming the account, with nothing saved. A deposit or payment already on an account deactivated since keeps it: the deposit opens, prints and edits, and the payment's edit still offers its own account.

**The API names its encoding** (#742). Every JSON answer now carries `Content-Type: application/json; charset=utf-8`, so a client that assumes Windows-1252 when no charset is given (Windows PowerShell 5.1's `Invoke-RestMethod` among them) reads a dash, a middle dot or an accented name as stored, not as "â€”" or "Â·". The stored text was never wrong, and CSV downloads already carry a UTF-8 byte-order mark; the Server Edition guide now says what encoding the API and the CSV downloads use.

**A nonprofit's QuickBooks Online export.** The Export data zip of a company set up as a nonprofit groups its statement under Revenue and Expenditures (Other Revenue, Other Expenditures; Net Revenue), and its balance sheet under Net Assets, where a business file says Income, Expenses and Equity. And an upload carrying both Trial Balance files, cash and accrual, reads the accrual one and says, in one sentence however many came, which were set aside, where joining the two made the second report's title rows, "Trial Balance" and "All Dates", into two expense accounts. The migration's dry run read only the business words and stopped with every income and expense account "sitting under no section that names its type"; it reads both vocabularies now.

**Bills and memorized bills, in every company mode.** Memorize Bill, and Save Changes on a memorized bill, save again (they were refused with "'id' is not a field this accepts" after the bill form began sending each line's id); the memorized bill form shows the Use tax column header in construction mode. Editing a bill whose total with tax would not fit a money column is refused with the same sentence as Enter Bill, and the bill keeps what it had. Splitting a saved bill line by an allocation rule (nonprofit) no longer makes Save Changes fail with "Line id N is sent twice." A credit memo or vendor credit whose line, lines or total with tax would come to more than 9,999,999,999,999.99 is refused with a sentence, as an invoice or bill is (it used to fail with an error). An estimate's markups (general conditions, insurance, fee and bond) are each 0 to 999.9999 percent, refused with a sentence naming the markup otherwise (a huge one failed with an error; a negative one priced the bid below its cost); a change order's markup and a job's default change-order markup top out at 999.9999 percent, the most the column holds, where 1000 was accepted. Migration `e2b6c4d8f0a3` (a memorized bill line's use-tax box).

**Payments in whole cents.** A payment, bill payment or batch payment amount, and each of its allocations, must be in whole cents, and a finer amount is refused with a sentence naming it (#747); it used to be rounded allocation by allocation, so two allocations of 0.005 applied two cents from a one-cent payment, and voiding it left the invoice a cent off. Applying a credit memo to an invoice, or a vendor credit to a bill, takes whole cents the same way: two half-cent applications of a one-cent credit each stored as a cent, and voiding the credit left the invoice or bill two cents further from where it started. A credit memo's and a vendor credit's **Apply Credit** dialog checks every row before it sends anything (whole cents, no more than the document's balance, no more than the credit remaining), names the row that is not right, and when the server refuses a row part-way, says what was applied before it and opens the dialog again on what remains; it used to stop at the first refusal with the rows above it applied and the dialog unchanged, so a second Apply applied them again.

**Turning on company file encryption says what it asks.** The Turn on dialog names the company exactly as Settings shows it under the box, says when what was typed is not it yet, and asks for *your sign-in password*, saying it is not a new one (SlowBooks Pro makes the recovery key and shows it once). On a server, where the button is gray until an operator sets the secret, the page says which `.env` file it goes in and that the server is stopped and started. The guide leads with the two setups and says the picker's recovery key belongs to a file that is already encrypted.

**Migrations:** eleven, revising 2.31.10's head `c8e1a4d7f305` in one chain: nine for construction (`e2a6c8f4b1d9`, `e1b7c4a92d68`, `a4d8e2f6b9c3`, `e4b7c2a9f1d3`, `c7e3a1f5d9b2`, `a3d8f1c6b9e4`, `b5d2e8f4a6c3`, `c7e4a9b2d1f5`, `d8f1b3c5e7a9`), then `b4d2e7a9c6f1` (bank check details for blank stock) and `e2b6c4d8f0a3` (memorized line use tax). Each is idempotent and walks back; a downgrade past the construction migrations loses the revenue accounts, the allowance-draw flags and the effective dates, as `docs/contractor-mode.md` says.

### v2.31.10 — Collections reminders and statements, where deposits go, and the SBP icon

**Collections: reminder rules that send once, a monthly statement per customer, and a Collections view** (#653, @ContractorKeith). Reminder rules (days from the due date, subject and body; four starters, 3 days before and 3, 7 and 15 days after, seeded once by the migration, so a company that deletes them keeps an empty list) send each open invoice its reminder once, recorded in `invoice_reminders`, and catch up after a missed day. Every send is dated today: the Collections page's As of date changes what the list shows, never what goes out, so looking a month ahead cannot send the final reminder early. A send is claimed before it goes (the audit row is written as "sending" under a unique index that allows one live row per invoice and rule), so two windows, or the automatic run beside Send due reminders, send each reminder once; a claim the app closed on is marked failed after ten minutes and tried again. A tenant billed with its property is reminded wherever Settings, Collections says: the property (whose account the invoice is billed to, the default), the tenant, or both, each one's own email and opt-out counting. Switching the automatic run on shows who the first run will email before the setting is saved. A customer can be flagged for a monthly statement, sent once a calendar month by its own batch: the month is the local date's (`customer_statements`, one row per customer and month, claimed the same way), so a statement sent on the evening of the 31st is that month's whatever the clock reads in UTC, and a property's statement counts what the tenants billed with it owe. The Collections page lists open invoices with days overdue and the last and next reminder; filtering it by a property takes in its tenants. API: `/api/collections/rules`, `/invoices`, `/reminders/due`, `/reminders/run`, `/reminders/run-if-due`, `/invoices/{id}/remind`, `/statements/due`, `/statements/run`; setting `invoice_reminders_billed_sub_to`.

**Default deposit account** (#734). Settings → Connections → Deposits has a **Default deposit account**: the bank account Make Deposits opens on, chosen from the chart's active bank accounts; blank opens on the first, as before. On Receive Payment and Enter Sales Receipt, Deposit To still opens on Undeposited Funds, with the default listed first among the bank accounts under it, and opens on the default when the company has no Undeposited Funds account. A non-bank or inactive account is refused and nothing is saved; a deposit or payment already saved keeps its own account on edit. Setting `default_deposit_account_id`.

**Deposit into these accounts** (#735). Under the same heading, **Deposit into these accounts** ticks the bank accounts Make Deposits and Deposit To offer; empty means every bank account, as before. An account left off the list is not hidden anywhere else (the chart, registers, reports), and a deposit or payment already on an off-list account keeps it on edit. The default deposit account must be one of the ticked accounts, or the list empty; otherwise the save is refused and nothing changes. Setting `deposit_account_ids`.

**Checks: the bottom layout's panels end at the sheet's thirds** (#732). With *Check at the bottom*, the two stubs now end at 3.67 and 7.33 inches from the top of the sheet, where stock perforated in thirds tears, and the check face runs to the foot of the page; 2.31.9 had done this for *Check on top* only. The face's fields keep their places on the face, so the pre-printed (values only) choice and the alignment nudges line up as before; the batch print and the test print follow.

**Checks: a vendor with no payee text** (#733). A register entry or expense saved through the API with a vendor and no payee text printed a check with a blank Pay to the order of line under a filled-in address block. The Pay to line, the stubs and the vouchers now name the vendor; a payee typed by hand still wins, and an entry with neither prints as before.

**The SBP icon** (#736). The app's icon on the Dock, the taskbar and the Start menu, the Linux launcher and the browser tab is the SBP monogram, navy with a gold S and P and a white B, in place of the ledger-page mark. The macOS icon is built from a 1024-pixel source. On a Mac updated from an earlier version, the Dock and the ⌘-Tab switcher can keep showing the old icon from their cache: quit SlowBooks Pro, drag it off the Dock, and open it again from Applications.

### v2.31.9 — Checks on top, the payee's address on a check, and a register that opens at today

**Check on top** (#727). Settings → Payroll and checks → Check Printing has a **Check position**: *Check at the bottom*, the stub / stub / check sheet as before, or *Check on top*, the check face in the top third of the page with two vouchers below it, which is the layout of QuickBooks Desktop's voucher check stock. On the top face the date, payee, amount, amount in words and address sit where that stock prints them, so pre-printed checks brought over from QuickBooks work with at most the alignment nudge; the pre-printed (values only) choice and the nudges apply to the face in either position; and bill payments, Pay Bills, checks from the register or an expense, the batch print and the test print all follow it. Each voucher lists the payee and date, the lines, and the bank account with the check total.

**The payee's address on the check** (#726). A check prints the vendor's postal address under the amount in words (the name, the street lines, then city, state and ZIP), so it can go out in a window envelope and fills the address area of pre-printed stock. A vendor with no address prints as before, with nothing moved; the test print carries a sample address.

**The register opens at its newest entries** (#728). A bank or card register opens scrolled to its last lines and the entry row, with the order and the running balance as they were. Changing a filter or saving an entry leaves the page where it is, and a saved entry's row still comes into view.

**A Category column in the register** (#729). Beside Type, each line shows the account it was posted against; an entry spread over several accounts says "3 accounts", with each account and its amount in the cell's tooltip and read out to a screen reader. The entry row's Category box sits under the column. The register's rows carry `category`, `category_account_id` and `category_lines`.

**macOS: the Settings panel in the accessibility tree** (#725). After switching between Company Settings' groups, a client that reads the Mac app's accessibility tree could find the panel empty while its fields were on screen (VoiceOver was not affected). One path now shows and hides the page's sections, and on the Mac the app asks WebKit to rebuild the panel's tree whenever that set changes, without moving focus, losing a typed value or the scroll position. Other platforms are unchanged.

### v2.31.8 — Settings in groups, a Text size setting, and a way back in when the password is forgotten

**Company Settings in nine groups** (#720). The page was thirty-two sections in one scroll. It is now nine groups chosen from a list down the left (Company, Sales documents, Email, Payroll and checks, Lists, Connections, Preferences, Users and security, Backups), one shown at a time, with **Find a setting** above the list to search every group by heading or field name. Save Settings stays at the bottom of the window and says which groups hold unsaved changes; a group with a change shows a dot; a field that stops the save in a group that is not showing is opened and focused; the links other pages make into Settings open the right group; and the group you last opened is remembered on this computer. Nothing was renamed or moved between screens, and a sign-in sees only the groups it has something in.

**A Text size setting** (#717). Settings → Preferences → My Preferences → Text size makes the app's text 100%, 115%, 125% or 150%, in a browser and in the desktop app, kept on this computer and applied from the first moment a page shows, the sign-in screen included. Unlike zoom, the frame holds: the sidebar scrolls inside itself, the bottom bar stays in the window, a dialog keeps its title and its buttons in view while the form scrolls between them, and wide tables scroll sideways in their own box. The top bar folds to fit, down to the desktop app's smallest window: as room runs out it puts away the clock and the quick-entry buttons, then moves the signed-in name, About, Contact support, Home, Reports and the theme switch into a **More** button that lists them, with Sign Out, Back and Search always in view; a long signed-in name ends in "…" with the whole name in its tooltip; and Company Settings puts its list of groups above the form when the page is narrow. In the desktop app Ctrl + / Ctrl − / Ctrl 0 and Ctrl + wheel step through the same four sizes, and a zoom level set before the update carries over to the nearest one, the larger when it sat between two. Printing and PDFs are not enlarged.

**Forgot your password?** (#719). The sign-in page says how to get back in to this company. In the desktop app an administrator's password can be set again at the computer: for a company file that is not encrypted, being at the computer that holds the file is the proof; for an encrypted file, opening it with its recovery key is, and the key goes on working afterwards. The reset is offered only in the desktop app's own window: a browser on the network or on the same computer, an API token and a server install are told where it can be done and offered nothing, and the sign-in page names no administrator to any of them. It ends that administrator's other sessions, and it is in the audit log. Where another administrator can reset the password, the page says to ask them.

**Mark a line cleared in the register** (#715). A bank or card register's ✓ column is a control: click a line's cell, or Tab to it and press Space or Enter, to mark it cleared as it posts at the bank, and again to take the mark off. It is the mark a bank-feed match sets, so the next reconciliation opens with those lines ticked; a line a finished reconciliation holds shows R and cannot be changed, and a voided line cannot be marked. `POST /api/banking/registers/{account_id}/lines/{line_id}/cleared`.

**Sort the reconcile list** (#716, from discussion #692). The reconciliation screen's Date, Payee / Description, Ref # and Amount headings sort the list, a second click reverses it, and Ref # sorts check numbers as numbers so a run of checks sits together. The order holds while lines are ticked, through Mark all, the date filter and a change of statement, and is remembered for each account on this computer. A read-only sign-in sees the ticks locked rather than offered and refused.

**A bank feed with no account to import into says so** (#718, from discussion #588). On Banking → Bank Feeds, when no account in the chart is marked as a bank account the row says so in place of a list with nothing in it, and offers **+ New bank account** and **Use an account I already have…**, which turns an account already in the chart into a bank or credit-card account and maps the feed to it. A sign-in that may not change the mapping sees where each feed imports as text.

**QuickBooks Desktop: Transaction Detail by Account keeps each line's Class** (#722). The report's Class column was never read, so a file that keeps entities or properties apart by class imported with every line unclassified and P&L by Class was empty, although the guide said the class travelled. Each row's class now lands on its line; a class the books lack is created and named in the result; a file with no Class column imports as before. Lines imported before this release do not gain a class from a second import: import into a fresh company, or restore the backup taken before the import.

**The pay application's original contract sum** (#723). A job whose contract sum was typed on the job form, with no contract type saved, billed with no original recorded, and its pay application PDF printed Original contract sum $0.00 with the whole contract as Net change by change orders. The original is now the contract sum less the approved change orders, on the PDF, the Contract tab, the WIP schedule and the change-order log alike, applications already approved included; and saving a schedule of values or making an application settles the contract type as lump sum where none was saved.

**A pay application with no lines has a way out** (#723). One made before the job had a schedule of values could not be given amounts, approved, voided or removed, and stopped any new one. It can be deleted from the Pay apps tab, and New pay application says why it is refused. `DELETE /api/pay-applications/{id}`.

**A new job opens on Overview** (#723). The job page remembered one tab for every job, so a newly created job opened on whatever tab the last job was left on. Each job keeps its own tab now, and one opened for the first time starts on Overview.

**A pay application needs a schedule of values, and says so** (#714). New pay application on a job with no schedule of values opened an empty grid with nothing to type into. It now says to set the contract on the job's Contract tab first, with a link, and creates nothing.

**Skip to main content is a button in the top bar.** The link keyboard and screen-reader users take past the menus showed, on focus, as a large box over the menu button, the wordmark and Back. It is now a small arrow button at the start of the top bar, named and titled "Skip to main content", still the first Tab stop on every page with the bar's own focus ring, covering nothing.

Also: the Save Settings bar no longer shows a strip of the page under it, and the Taken out box on a register entry's split lines is a plain checkbox.

### v2.31.7 — Install without an administrator, statement lines that import once, and Retained Earnings on the Balance Sheet

**The Windows installer no longer needs an administrator** (#699). Its first page asks who the app is for: "Install for me only" puts SlowBooks Pro in your own account with no password, "Install for all users" installs into Program Files as before, and `/CURRENTUSER` and `/ALLUSERS` do the same from a command line. Your books are in the same place either way. An upgrade keeps the kind of install already there; a standard user facing an all-users copy is told that only an administrator can update it, and nothing is changed. A per-user install says when the WebView2 runtime needs an administrator to update.

**A statement line imports once, whatever the file** (#705). A month imported as a CSV and then as the bank's OFX (or the other way round) put every line into To review a second time: each format knew only its own ids. A line is now a duplicate by its id or by its content (the same date, the same amount to the cent and a matching description), skipped and counted; a line that differs in wording but shares its date and amount with one already matched to the books is set aside as already in the books and counted, never listed as "not in the books". The review list has **Exclude all shown**, and **Show excluded** lists the lines set aside, by you or as already in the books, each with Restore. The bank feeds use the same rule. `POST /api/banking/accounts/{id}/feed/exclude-all`, `GET /api/banking/accounts/{id}/feed/excluded`.

**QuickBooks Online: payables on the control, invoices at their total, the Employee list** (#704, #711). QuickBooks' "Accounts Payable (A/P)" lands on 2000 Accounts Payable rather than on a second payable account beside it, so the first bill entered does not split A/P; when the A/R Aging Detail report carries everything the Journal leaves on receivables, they land on 1100 with no empty account left beside it. An open invoice the Journal holds at its full total comes across at that total with the part already paid applied as a customer payment (invoice 1132: 1,240.00, 500.00 paid, 740.00 open), the Employee list is imported (name, email, address), and the "QuickBooks Online open balance" item is hidden from the item pickers after the import. Voiding a carried invoice or payment moves its amount between 1100 and QuickBooks' own receivable account (made at the first such void) and says so, so the A/R aging always equals 1100; a carried invoice's lines are not edited (void it and enter it again, or post a credit memo), its dates, terms and notes are. The payables themselves come across as a balance: the dry run and the result say how much sits on Accounts Payable with no bills behind it, since A/P Aging lists only bills entered here.

**Migrate Data says it is working, and names the file it cannot read** (#706). Import reads "Importing…" with a line saying what is being written and for how long, a second click does nothing, and the result takes the place of the dry-run text. A file it cannot recognise, loose or inside a zip, is named in a sentence, and a dry run that fails because the files are another source's export says which ("These look like a QuickBooks Online export…").

**An All dates period** (#707). The reports' period list starts with All dates, from the first transaction in the books to today, kept in the address like the others; it is what matches a QuickBooks "All Dates" report. `GET /api/reports/first-date`.

**Retained Earnings and Net Income on the Balance Sheet** (#708). One line, "Net Income (current period)", carried every earlier year's earnings with this year's. The Balance Sheet now shows Retained Earnings (net income before the fiscal year the as-of date falls in) and Net Income (that fiscal year to date) as two lines, the totals unchanged, on the page, the PDF, the CSV and the print page; a nonprofit reads Net Assets from Prior Years and Change in Net Assets. When a posted Retained Earnings account holds a balance of its own, the computed line beside it reads Net Income, prior years.

**Deposit To names Undeposited Funds** (#709). Receive Payment, Sales Receipts and Batch Payments call their first, default choice "Undeposited Funds (deposit later)", with the bank accounts after it; what posts is unchanged.

**The list CSV imports say what they read** (#710). The CSV Import page lists the columns each import reads for customers, vendors and items and links a template for each; headings match in any case and spacing with the obvious other names ("Item Name", "Customer", "Price", "Unit Cost"); an item row can name its income account by number, name or QuickBooks path (an unknown or non-income account refuses the row and says why); a Rate or Cost of "varies" reads as 0, a price set on each sale; a file with no name column gets one error naming its headings, and a row's error names the column it wanted. The chart import nests a Name written the QuickBooks way, "Parent:Child", under its parent and names the account by its last part.

**The Budgets account column stays put** (#702). On the Budgets page and in Budget vs Actual the account column stays in place and the month headers stay at the top while the grid scrolls, also when Tab moves to a late month; and the page prints whole, landscape, every account and all twelve months with the month row on each page. **Print** on the Budgets page and in Budget vs Actual opens the sheet with the print dialog, as the reports' Print does (the desktop app has no print menu): `GET /api/budgets/print` and `GET /api/budgets/variance/print`. Every report PDF and print page now repeats its header row on each page and keeps a row whole.

**Print opens its dialog in the Mac app** (found at the gate; older than this release). Every print page, the reports', the documents' and the Budgets sheets', printed at load, before the Mac app's window had its print hook, so Print opened the sheet and no dialog. The pages now print once the window is ready (at load in a browser), each carries a Print button of its own that is not printed, and a report's print page is titled for its sheet rather than "Report". On a Mac the print panel now offers Orientation, Paper Size and Scale, and a sheet laid out landscape (the Budgets sheets) starts landscape there: WebKit ignores a page's own landscape setting, and the app's panel had offered no way to turn it.

### v2.31.6 — Ctrl+F, arithmetic in the amount box, and the big file that would not open

**A large company file opens after the upgrade** (#693). The ledger-lines table had no index on its transaction or its account in any company file built by the migrations (the model declared both; the first migration made neither), and the once-only catch-up that 2.30 added at start-up, writing cash-basis lines for every payment that had none, read the whole table once per payment: a 959 MB file with 617,000 lines never finished, and the desktop launcher gave up after two minutes with "Server did not become healthy". One migration adds the two indexes (a file that already has them, by whatever name, is left alone); the start-up work writes what it is doing to `startup-progress.json` in the data folder ("Catching up cash-basis lines (payments), 1,200 of 8,580"), the company picker's status line shows it, and the launcher keeps waiting as long as that note keeps moving, giving up only when it has stood still for five minutes; the error, when it comes, names the last step.

**A QuickBooks Online export whose files spell an account two ways** (#690). The trial balance writes a sub-account as a path with its code, `Payroll Liabilities:Federal Unemployment (940)`, and the balance sheet indents it under its parent as `Federal Unemployment (940)`; the import keyed one side with the code and the other without, never matched the two, dropped their opening balances without a word, and the opening entry it then wrote was out of balance and answered HTTP 500. One name key now serves every side of the import (chart files, journal, trial balance), the dry run checks every opening balance against the planned chart and plans a missing sub-account under its parent (saying so) or refuses with the names, the apply creates the planned accounts before the opening entry and refuses before writing anything if one is still missing, and a problem found in the books by any migration source comes back as a 422 with its sentence, never a 500. A sub-account the import places under a parent is named by its leaf ("Federal Unemployment (940)" under Payroll Liabilities) rather than the whole QuickBooks path, so the statements print the parent once (found at the gate; older imports keep the names they were given).

**Save PDF and CSV of a job's Cost Detail** (#691). The tab's cost type › cost code tree (Original, Changes, Budget, Committed, Actual, Projected, Variance, % used, with the period or job to date) exports: the PDF, landscape, as the tab shows it, the rows open on screen; the CSV every row, with Level, Est. Rev and Act. Rev beside the figures. Both carry the job reports' header. `GET /api/jobs/{job_id}/cost-tree/pdf` and `/csv` take the tree's `start_date` and `end_date` (the PDF also `expanded`).

**Hide voided in the register** (#694). A **Hide voided** box beside the register's filters leaves out voided entries and the entries that reversed them, says how many rows it hid, and stays as you set it per sign-in; the running balance of the rows shown still adds up, the ledger, reconciliation and reports are untouched.

**Ctrl+F finds, and Search finds transactions** (#695, from discussion #692). In the desktop app Ctrl+F (⌘F on a Mac) opens Search as Ctrl+K does (in a browser it stays the browser's find in page), and Search has a **Transactions** section: a check by its number, a journal or register entry by its memo, an expense by its reference, a bill payment by its check number, or any posted transaction by its amount to the cent, newest first, each opening its own document (a bank entry opens its register), a voided one marked. `GET /api/search` returns them as `transactions`.

**Arithmetic in every amount box** (#696, from discussion #692). Type `+`, `-`, `*` or `/` after a figure in any amount box and a small calculator tape opens under it holding the sum so far; `=` or Enter puts the result in the box and the form's totals follow, Tab puts it in and moves on, Escape leaves the box as it was. Division by zero or an unfinished sum says so and waits. The tape's input is named for its box, the running result is announced, and the arithmetic is exact decimal (0.1 + 0.2 is 0.30), no `eval`.

**Found on the way:** the register's + Entry dialog kept its Category box in view while a split was open, where it was ignored (a user asked which one counted); the box now goes away while the split lines show, its pick carried to the first line, and comes back with the first line's account when the split is undone.

### v2.31.5 — Real payment terms, a sample company to try, and the window where you left it

**Payment terms beyond Net N** (#664). Terms were free text with one rule:
"Net N", else 30 days, said to no one, so "2% 10 Net 30", "Net 10th" and
"15th of following month" were all quietly due 30 days out. Settings now
keeps a terms list, the QuickBooks shape: a standard term is due a number of
days after the date, a date-driven term on its next day of the month
(the one after, when the document is dated fewer than a set number of days
before that day), and either can offer an early-payment discount. Every form that takes
terms offers the list, and every document's due date (invoices, bills,
recurring invoices, memorized bills, an estimate's or a PO's conversion, a
duplicate) comes from one parser. An invoice, a bill and a recurring or
memorized schedule are tied to the term their terms named when the person
picked them, and keep that term's rule; a term added to the list later
never reaches what was saved before it, even when it is saved again with
exactly the same terms (any other text picked, even one differing only
in case or spacing, ties it anew to the entry it names), and a term an
invoice or bill was saved under keeps its rule and name. A duplicate and a
schedule's next document keep their source's tie; an import ties nothing.
Existing books don't change: Due on Receipt, Net 15, 30, 45 and 60 are on
the list with the rules they always had, an entry is added for any other
number of days the old parser read from text in use, and only the text the
old parser read as exactly those days is tied to them ("net<TAB>45" was 30
days and stays untied). Anything untied is read as the old parser read it,
everywhere (A/P aging included); a document says what its due date is. Term
names are stored with whitespace collapsed and invisible characters taken
out, so a name reads, matches and parses alike. A name the app already
reads ("Net 30", "COD") keeps its meaning. A recurring invoice whose terms
are any of the receipt words (Due on Receipt, due upon receipt, COD, Net 0,
in any case) is now due the day it is made; its generator had its own
parser, which read all of them as 30 days. The discount shows on the invoice and bill and on
their PDFs (a foreign-currency one offers none), and Receive Payments and
Pay Bills suggest it until its date, on what the payment applies to: the
customer's is a credit memo, ours a vendor credit, applied to the document,
posted to the account you pick and voided with the payment. A discount the
terms don't offer (none, after its date, more than the percent, or a second
one) is refused unless the payment says `allow_discount_override`, which is
an administrator's; the forms ask first, and the payment, the memo or
credit and the audit log record who took it and why. A discount the
customer took after a short payment is taken with that payment later
(`POST /api/payments/{id}/discount`, and `/api/bill-payments/{id}/discount`).
A discount is a percent of the document's total, never on a payment dated
before the document, and never on money a payment's remainder paid later.
**The CSV list import changes on purpose:** Terms are no longer limited to
the five the forms offered. A row takes any term on the list (matched as
the list matches, so "net<TAB>45" is the listed Net 45) or any terms the old
parser reads ("Net 99", "COD", "Net 0", "Net 1_0"), kept as typed, so rows
main refused now come in; terms nothing reads, and terms that would be due
before their date ("Net -5"), are still refused, each naming its row. On the cash basis a discount settles its share of the
document as a payment does, and is recomputed with the payments when the
document is edited, so the cash Sales Tax report agrees with its ledger. An invoice or bill
with a discount taken keeps its terms and date. On a new document, text the
old parser did not understand now reads through the list: `net<TAB>45` and
`net` with a no-break space before `45` are the listed Net 45, due in 45
days where main gave 30, while a document stored with that text keeps main's
reading until it is tied. A date-driven term's discount day that falls past
its due day is in the month before the due month. A nonprofit's screens
and the memo text stored with a discount it takes use its own words
(a pledge, a donor). Migration `e5c1a7d3f9b2` (the list, seeded; nullable
`payment_term_id` tying an invoice, bill, recurring or memorized schedule to
its term, and nullable `discount_payment_id` / `discount_bill_payment_id`
tying a discount to its payment; the NOT NULL flag columns
`payments.discount_override`, `bill_payments.discount_override`,
`credit_memos.discount_override`, `vendor_credits.discount_override` and
`payment_allocations.from_remainder`, each default false; the indexes
`ix_payment_terms_name_lower` on `lower(name)` and one on each of
`invoices.payment_term_id`, `bills.payment_term_id`,
`credit_memos.discount_payment_id` and
`vendor_credits.discount_bill_payment_id`; its downgrade refuses while any
discount taken against the terms still exists).

**The February corner of a date-driven term, and a term that could never discount** (#664, follow-up). "By the 28th, net the 30th" clamped both days to February 28 and offered no discount on a February invoice, "by the 29th, net the 31st" the same; the order is now decided from the days as set, before the month shortens them, so the discount runs to the clamped due day. A term whose discount day is its due day is refused when saved, with the sentence. Each row of the terms list in Settings names its own Edit and Make Inactive buttons. A new document cannot be saved under an inactive term's name over the API either (the forms never offered it); a document saved under it before keeps its tie.

**A display name on customer documents, the legal name on the forms** (#679). A company doing business under a trade name sets a **Display name** beside the company name (Settings → Company); invoices, sales receipts, estimates, statements, credit memos, the emails that carry them and the public pay page read it, and the W-2, W-3, 941, 940, 1099 and pay stubs keep the company name. Empty by default. A saved email template written as `{{ company.company_name }}` says the display name on a customer's email too, with the legal name under `{{ company.legal_name }}`; and a template's subject is now rendered as the text it is, not HTML, so "Pike's Plumbing" no longer reaches the Subject line as "Pike&#39;s Plumbing"; the built-in subject, used until the default templates are loaded, names the company too. The collection letter, the donor acknowledgment and giving statement, the change order, the pay application and the lien waiver read the display name as well; the sentence that carries the EIN, and the lien waiver's Claimant and signature, keep the legal name.

**The logo alone, and Amount Due up top** (#682, #680). **Logo only** (Settings → Company, beside Show company logo on invoices) prints the customer documents with the logo and no company-name heading, the address block kept; with no logo the heading prints as before. A logo image that is cut short or damaged is refused at upload rather than breaking every PDF that prints it. The invoice PDF carries an **Amount Due** box beside Bill To, with the balance due and its due date (a pledge reads Balance; a paid invoice reads $0.00; a sales receipt or donation receipt, paid at the time of sale, has none).

**The desktop window opens where you closed it** (#681). Size, position and maximized are kept in `window-geometry.json` in the data folder, written when the window closes; a saved position counts only when its title bar lands on a screen that is connected (a window saved on a monitor since unplugged comes back at the default), the window is shrunk to the screen when larger, never below 900×600, and the default is used when nothing was saved.

**Form history's Check after a rename** (#678). A form whose company name or EIN changed after it was generated is no longer said to have had its pay runs change: Check walks the settings' audit log back and says which of the two changed, "the figures are as they were"; a pay run that did change still says so.

**Print on reports** (#683). Every report with Save PDF has **Print** beside it, the reconciliation report included: `GET /api/reports/{report}/print` (and `/api/banking/reconciliations/{id}/print`) answers the page the PDF is made from with the print dialog opening on load, the same query string and the same role check as the PDF, as the documents' Print has done.

**A sample company to try the app with** (#684). **Try a sample company** on the Companies page (`POST /api/companies/sample`, administrators) builds Henry Brown's Auto Body Shop, the example business of IRS Publication 583 (8 customers, 13 vendors, 8 items, 10 invoices, 5 payments, 3 estimates, every one with its journal entries, dated this year), in its own company file marked Sample in the picker; a second one is numbered; the company you are in is never touched. The `scripts/seed_irs_mock_data.py` script now calls the same code.

**A class on customer payments and bill payments** (#686). Receive Payments and Pay Bills take a Class under the same rule as everywhere else (shown once the company has a class of its own, preselected to the documents' class when every one applied shares it, else the default class); it is carried on the payment's own lines, the bank and the receivable or payable, and on the early-payment discount's memo or credit taken with it, so Balance Sheet by Class and the register's class filter see the payment. Cash-basis class reporting keeps reading the documents' lines. `POST /api/payments` and `/api/bill-payments` take `class_id` (404 unknown, 400 archived); the IIF export and import carry it. One migration adds the two columns.

**The Journal Entries list sorts and narrows** (#687). Sort by entry date (as before) or by date entered, newest entered first, the choice kept per computer; a From / To range above the list, either bound alone; `GET /api/journal` takes `sort=date|entered`, `start_date` and `end_date`. A count line says how many entries the filter left.

**Sidebar sections fold, and the sidebar hides** (#688). Each section heading folds or opens its items, kept per computer, with the current page's section always open; a Hide sidebar control in the top bar (and `[`) puts the whole sidebar away and brings it back, kept per computer. Phone-width windows behave as before.

**Edit from any report drill-down** (#689). Every line in the drill-down lists (a P&L, Balance Sheet, Trial Balance or P&L Detail line, a total's transactions) and on the General Ledger has Edit beside Open, and the General Ledger's Source links to the transaction. A kind that edits in place (invoice, bill, deposit, hand-entered journal entry, register entry) opens its own form. A kind with no edit of its own (expense, card charge, transfer, credit memo, vendor credit, customer payment, bill payment) opens its form filled in and **Void and Replace** voids the original and posts the new one in one transaction, under the same refusals and sentences as a void (a reconciled line, a closed period, a payment whose applications would be orphaned); each names the other ("Replaced by…", "Replaces…"), the audit log records the pair, and a record already replaced is refused. `POST /api/<kind>/{id}/replace` takes the kind's create payload. The accountant and read-only sign-ins see Open only. Found on the way: the journal view did not show a voided card charge or transfer as voided.

### v2.31.4 — Class and job wherever money moves, and payments that cannot double up

**Simultaneous payments on one invoice no longer over-apply it** (#666). On SQLite the row lock the payment route takes was a no-op, and the driver began no transaction until the first write, so two payments sent at the same moment both read the same balance and both posted: four $98 payments on a $100 invoice all succeeded. Every row-lock site now takes the database's write lock first on SQLite; the second request waits for the first to finish, reads the balance it left and is refused, as it always was on PostgreSQL. Bill payments, batch payments, credit memos, vendor credits, deposits and the rest of the locked paths get the same.

**The journal void's refusal reads a reference as a reference** (#668). Voiding a payment's or a register entry's posting through `POST /api/journal/{id}/void` named it "payment 771" as if 771 were its number; only an invoice's number is its own, and any other reference now reads "(Ref # 771)".

**A job on each journal line, and Edit on the Journal Entries page** (#672, #673). A journal line takes its own job beside its class (the column shows once the company has a job; blank means the header's), the View modal and the memorized-entry form show it, and `GET /api/journal` says `job_name` per line. An entry entered by hand can be edited from the Journal Entries list and from its View, not only from a bank register row; the same entries qualify (not voided, not a reversal, not an import or a document's posting, not for the accountant sign-in), and a closed period or a finished reconciliation refuses with its sentence as before. Two things found on the way: an edit that left a line's job or class blank stored null where a new entry takes the header's, and the View modal drew a Cost Code heading with no cells.

**Class, job and name on a bank feed line before it is added, and a class on a transfer** (#671, #676). The To review row has Class, Job and Name (a vendor for money out, a customer for money in) beside the category, under the same rules as everywhere else (a Class box once the company has a class of its own, a Job box once it has a job); Add and Add all categorised keep each row's picks, and the register's entry row has the same Class box as + Entry, which now has a Job box too. A transfer takes a class, carried on both lines and shown in the Transfers list; the register's + Entry to a bank or card account used to show a Class picker and drop the class on posting, and keeps it now. A class or job named on a feed add, a register entry or a transfer must exist (an archived class is refused by name).

**Reclassify moves a job, and a bank rule carries a class and a job** (#674, #675). Reclassify Transactions takes a Job beside Class ("Leave as it is", "No job", or a job): the dry run says each line's job before and after, the move sets the line's job (and a bill line's, which the vendor-by-job report reads), and taking the job off a line whose entry is itself on that job is refused with the sentence to take it off the entry. A bank rule takes a class and a job beside its category and vendor; a matched line comes in classed and on its job, through Add and Add all categorised, unless the row names its own. A rule's archived class or inactive job is left off the line. One migration adds the two columns.

### v2.31.3 — Payroll at the 2026 figures, and a Server Edition that comes back after an update

**Federal withholding uses the 2026 Publication 15-T schedules.** The percentage-method schedules in the app were last year's shape, so a paycheck withheld more federal income tax than Pub 15-T says for 2026: between $196 and $805 a year for a single filer, $220 to $1,166 married filing jointly and $225 to $1,102 head of household, at $30,000 to $150,000 of wages. The STANDARD and Step 2 checkbox schedules for all three statuses are now the published 2026 ones, each constant naming the page it came from. The Social Security wage base for 2027 ($192,300, announced in October) is in place for January's first run; 2026's $184,500 is confirmed against Publication 15.

**Every state's withholding table was set from the state's own 2026 publication.** The tables said "2026 published values" but most rows were older figures or compilations. Each of the 47 table-driven states and DC was re-read against its withholding formula or percentage-method publication: standard deductions and exemptions (Alabama, Colorado, Iowa, Minnesota, Maine, Massachusetts, Maryland, Missouri, New Jersey, Nebraska, Oklahoma, Vermont, Wisconsin and others), brackets (Arkansas' rate cut retroactive to January, Connecticut's codes as published, Maryland's new top brackets, Maine's surcharge, Massachusetts' 9% rate), the per-exemption credits states give instead of an exemption amount (modelled as the equivalent exemption, said so in the row), paid-leave and disability lines (Maine's new program, Delaware, Colorado, Connecticut, Massachusetts, Minnesota at the Social Security cap) and SUTA wage bases. The four dedicated engines were rebuilt from their publications: California's Method B with the low-income exemption, the exemption credit and the 14.63% rate over $1,000,000, SDI at 1.3% with no cap; New York's Method II schedules, exemptions and the 2026 Paid Family Leave rate; Oregon's formula with the federal tax subtraction, the exemption credit and Paid Leave Oregon (which was missing); Washington's PFML at 1.13% to the cap and the 2026 L&I class rates. Each engine reproduces the worked example in its publication to the cent. The WA PFML and Paid Leave Oregon employer shares are charged by headcount, as the programs size an employer (Oregon from 25 active employees, Washington from 50 working in Washington); a smaller employer used to be charged them. A pay run dated in another year says, wherever it is read, that it was figured with this build's 2026 schedules and tables (only the Social Security wage base is that year's). [state-withholding.md](docs/state-withholding.md) is now written from the tables by `scripts/gen_state_withholding_doc.py`, with the simplifications stated in each row, and a test keeps the two together. Verify against the publication before filing, as before.

**Form 940 applies the FUTA credit reduction.** An employer in a credit-reduction state (for 2025 returns, California at 1.2% and the U.S. Virgin Islands at 4.5%, from Schedule A) sees lines 11 and 12 on the form and in the JSON; every employee's wages are treated as paid in the company's state. Other employers' forms, and every Form history hash, are unchanged. Schedule A for 2026 is published in November and will be added then.

**The 1099-NEC threshold is the year's own.** Payments made in 2026 and after are reportable from $2,000 (the 2025 tax law); 2025 and earlier stay at $600. The 1099 report, the vendor list's reportable mark, the 1096 count, the Tax Forms page's sentence and picker, and the 1099-NEC and 1096 PDFs all use the year's threshold.

**Server Edition installs and updates without losing the server** (from a support report and the docs check). The install script copied the desktop books from a folder the app does not use, so a new server started empty; the scheduled task used Task Scheduler's defaults, which stop a task after three days and on battery; the installer left the server stopped until the next reboot after an update; and the books sat beside the program files. Now the books live under the data folder (`C:\ProgramData\SlowBooksPro\data`, with `.env` beside it), an install made with 2.31.2 is moved there, the desktop books are copied from where the app keeps them, the task runs without a time limit, on battery, and restarts itself three times on failure, the installer starts the server task after an update when one exists (and does not open the desktop app on a server), and the uninstall script stops the task first; the folder's permissions go on the folder with the files reset to inherit them (books already in place stay readable), the script waits for the server to answer and shows its log when it does not, and it says when the host's network is marked Public and how to mark it Private. [server-edition.md](docs/server-edition.md) is rewritten around the install, updating, backups, reaching it from outside the office, and what to do when it does not answer.

**A payroll encryption secret that cannot protect anything is refused at startup.** Beside the dev-default check, a `PAYROLL_ENCRYPTION_SECRET` that is empty is refused on a real database or in production, and one typed shorter than 16 characters is refused on every install, the desktop included, with the sentence saying how to make one (or to clear the line and let the app make one).

**The backup script finishes every database.** A failed `pg_dump` used to stop the script before the next database; now a failed dump removes its own file, the script goes on, and the exit code says something failed. The Docker entrypoint's pipelines fail when any step fails.

**QuickBooks Desktop ledger exports are read whatever the Windows region.** The Excel-to-CSV route writes dates as year-month-day and the importer reads that form, so a machine set to a day-first region no longer has to be switched; the help text says to export one year per file, and the Settings and Imports pages say what each importer wants (Time by Job Detail for timesheets, how a corrected transaction replaces one posted with a difference on 3950).

**Also.** The Cloudflare Worker gateway answers `GET /v1/models` so Settings → AI Insights can list its models, and the retired Llama 3.1 model is gone from its allowlist; `.env.example` no longer forces HTTPS in a file copied onto a LAN server, with the reason written beside it; the receivables and payables aging headers read 1–30 / 31–60 / 61–90+ as the columns do; voiding a pay run whose bank line is in a finished reconciliation says the reconciliation is not reopened; the Settings → Receipt Scanning note names the three forms a receipt can come in. Twenty-one guides under `docs/` were re-read against the build (setup for every bank feed and payment provider, migration from QuickBooks and MYOB, banking, working with your accountant, accessibility, HIPAA, encryption, support, the data model, development, features, the contractor, nonprofit and payroll guides) and now describe the screens and routes as they are.

### v2.31.2 — A QuickBooks import with no dead ends, and a register that keeps your place

**A QuickBooks Desktop ledger file with problems is listed, never refused whole** (#663). Transaction Detail by Account used to be refused whole when one transaction did not balance, an account was missing from the chart or a section did not add up to QuickBooks' printed total. Now a file with problems posts nothing on its first upload and lists them by kind, with a box to tick each. A transaction that does not balance posts with its difference on 3950 Import Differences, an equity account, for you or your accountant to clear. A missing account is created with the type you choose (a sub-account offers the types its parent takes). A file that looks cut off imports what is there only when ticked, and transactions dated in a closed period are left out and said so. Anything left unticked is left out and counted. A corrected file later lists the transactions that replace one posted with a difference: ticked, the earlier entry is voided and the complete one posts. A file with a date that is not month/day/year is still refused, every such row listed, and one written day first says how to export it again. Uploading the same file again posts nothing twice, and neither does an older cut copy of a transaction already in the books.

**Imported QuickBooks entries read like register entries** (#663). The ledger import used to put QuickBooks' Type and Num in front of the payee ("Check EFT — Acme Supply: memo"). New imports put the name in Payee, the number in Ref # and the memo in Memo, and the register's Type column says what QuickBooks called it ("Check (imported)", "Paycheck (imported)"); the General Ledger, drill-downs, P&L Detail and the journal page say the same. Opening a company upgrades the entries already imported to the same shape; one the upgrade cannot read exactly is left as it was. Imported numbers no longer set the next check number (QuickBooks' Num column can hold long reference numbers); the duplicate check-number warning still knows the imported checks, and only the checks. Possible Duplicates no longer pairs two imported entries with each other, unless one was posted with an import difference.

**The register keeps your dates and your place** (#663). The entry row at the foot of the register shows with a From or To date set; a class filter still hides it and says why. Saving, editing or voiding an entry, the bank feed's review actions, a transfer, a file import and the reconcile screen's Later, Finish and Abandon keep the dates and the class, keep the page where it was and bring a saved entry into view, and an entry dated outside the dates says so. The From date is remembered for each account in each company file. A typed date applies on Enter or when you leave the date boxes, not on the first keystroke, and a year that cannot be right is refused.

**The journal's Void sends you to the document** (#661). `POST /api/journal/{id}/void` on an invoice's, bill's, payment's or register entry's own posting reversed it, and after the document's own void it took it off the books a second time. It is refused now, with a sentence naming the document to void instead. Imported checks and late fees, which have no document of their own, still void there. The Journal page never offered it; this was the API.

**A read never changes the books** (#662). Some reads saved a default the first time they ran: the Uncategorized class (the class list, P&L by Class, every class filter, the nonprofit statements), the nonprofit net-asset accounts, the job-cost types, the default fixed-asset type and an employee's onboarding checklist. Each read now answers the same default without saving it, and the default is saved when something is first written. Books with no fixed-asset type get the Equipment type on upgrade. The onboarding checklist's read answers its tasks with no ids until the checklist is saved; the page saves it on View Checklist.

**Reading a portal or payment link never makes one, and an administrator's API token from before 2.29.0 stops working** (#659, @ContractorKeith). Two GETs used to write when the thing was not there yet: `GET /api/employees/{id}/portal-token` minted the employee's portal link and `GET /api/payments/payment-link/{invoice_id}` made the invoice's payment link. Each is a read now, answering what exists (and a sentence saying how to make one when nothing does); the link is made with `POST` on the same path, which a read-only sign-in or an agent's read tool cannot reach. API tokens have not been made as administrators since 2.29.0, but one made earlier kept working until revoked; it is refused now with a sentence saying to revoke it and make a bookkeeper, accountant or read-only token (with Can make backups ticked for one that makes backups; settings, payroll and HR need an administrator signed in), and Settings, API Tokens flags it. An accountant's sign-in can no longer make a payment link over the API; the page already hid Copy Payment Link from it.

**Also.** Import file on an account with no bank feed offers the feed on that account (it opened on 1000 Checking). A sign-in that cannot see an employee's portal link is told who can, with no button it cannot use. The problem list's arrow keys draw the keyboard's ring after a click into the list on the Mac too.

### v2.31.1 — Sub-customers, memorized transactions, and stock that comes back out at its own cost

**Each sign-in is offered only what it may do.** The Memorized Transactions
page's box for entering due schedules when the app opens is a company setting,
so only an administrator can change it; a bill payment's Print Check no longer
saves the check memo first for a read-only sign-in (it prints the check as it
stands); and a bookkeeper sees Settings' payroll posting accounts locked, as the
rest of the administrator's settings are.

**A bank feed imports into any bank account in the chart** (from a support
email). The "Imports into" list beside a SimpleFIN or Mercury feed offered only
the bank accounts added with + New Bank Account, so a company whose bank
accounts were already in its chart saw an empty list, and SimpleFIN's section
did not say why. Both lists now offer every bank account in the chart (and,
for SimpleFIN, every credit-card account), and choosing one that has never been
set up on the Banking page sets it up when the mapping is saved. A chart with no
bank account at all gets a sentence saying how to add one. API: the map routes
take `ledger_mapping`, a feed's account to a chart account.

**A WebView2 runtime too old to run SlowBooks says so** (from a support
email). On Windows the app's window is drawn by Microsoft's Edge WebView2
runtime, and the app only checked that one was installed. A runtime older
than 101.0.1210.39 opened a window that stayed white, with nothing to click
and no message, and reinstalling did not help, because the installer set the
runtime up only when there was none. Now the app checks the version before
it opens the window: on an older runtime it says which version the computer
has and which SlowBooks needs, gives Microsoft's download page, and offers to
open SlowBooks in your web browser meanwhile. The installer installs the
runtime when it is missing and updates it when it is older than that. And if
the app's scripts ever cannot start in the window, the page says so, with
the error and how to reach support, in place of a blank screen.

**The Invoices list sorts by any column** (#650, from the gate). Press a
heading (number, customer, date, due date, status, total, balance) to sort by
it, and again to reverse; numbers sort as numbers. A sortable heading on any
list is now a button the keyboard reaches, and it tells a screen reader how
the column is sorted. The order chosen is kept when you come back to the list.
Dates sort by the day: the Invoices list's Date and Due Date, and the date
columns of Bills and Fixed Assets, which share the list helper, had sorted by
the year alone.

**The server's cron script runs again.** Since 2.30.0, `scripts/run_recurring.py`
stopped at the first due recurring invoice with "could not find table
'pay_applications'": that table was known only to the web app, so a server's
cron entered nothing, recurring or memorized. Every table is registered with
the rest of the models now, and the script runs in a process of its own.

**The wide dialogs use the window's width, and the splash scrolls on a
short window.** A dialog with a wide line table (Enter Bill, an estimate, a
job cost entry) took 90% of the window, so since 2.31.0's move column the
bill's lines scrolled sideways at a 1264px window with Amount out of view,
and a construction company's bill, with its Cost Code and Cost Type
columns, scrolled at any window size. Such a dialog now takes the window's
width less a margin, up to 1280px, the line cells sit closer, and each
line's move controls fold two by two where the table is tight, so the bill
shows every column at a 1264px window; and at 900px or less, where Enter
Bill's vendor panel goes under the form, the lines' table scrolls inside
the dialog instead of the whole dialog scrolling sideways.
With the terms and What's New showing on a window 700px tall, the splash ran
past the bottom of the screen with its button out of reach; it scrolls now.

**The top bar fits a window down to 900px.** It ran 1,265px wide at any
width, so at 900 Sign Out sat past the edge. Its quick-entry buttons now
stay wherever they fit and step aside only as the window narrows: all five
at Windows' own default window and wider, Quick Entry and Bill Entry going
below 1250px and New Customer, Create Invoice and Receive Payment below
1110px, while Back, the company, Home, Reports, search, About, Contact
support and Sign Out stay in view. Invoice Quick Entry has its own sidebar
link now, and the bar's buttons name their shortcuts (Home Alt+H, Create
Invoice Alt+N, Receive Payment Alt+P, Quick Entry Alt+Q) as the pages'
buttons do.

**One shape for every refused field.** A field an edit sends as null that may
not be empty (a schedule's mode, a bill's vendor) answered a bare sentence;
it is refused now as every other field is, a list with a plain `message` for
each field the page shows. An occurrence asked for before a schedule starts
says so, rather than that it was just entered.

**An expense keeps the memo it was given** (#648, from the 2.31.0 gate). An
expense's memo was read back off its bank line, which holds the memo or,
when none was typed, the payee. So a memo typed the same as the payee came
back blank, and an expense entered for a vendor with a different payee typed
and no memo came back with that payee as its memo. The expense now stores
the memo it was given and returns exactly that, blank when none was typed.
Expenses saved before this release are read as before. The bank line is
unchanged, so the register shows what it always did.

**A bill's void or edit takes its stock back out at the cost it came in at**
(#646, #647, from the 2.31.0 gate). A stock line on a taxed bill is received
at the line's rate with its share of the tax, the figure the bill puts on
Inventory, but voiding the bill took the stock out at the rate alone, and an
edit of a bill with the same item on two lines took the whole quantity out at
the last line's rate; either way the ledger's Inventory no longer equalled
quantity x average cost, and selling out left a figure in Inventory with
nothing on hand. Each receipt now comes back out by itself at the cost it
carried, one reversal movement per receipt naming it, the way a sale's void
walks its postings; a bill edited on an earlier release and voided now
reverses only the receipt the edit left standing. Two edges of the
re-averaging that came with 2.31.0 are closed as well (#647): a reversal that
lands the count on zero, or is worth more than the stock holds, left the
difference sitting in Inventory. That difference is now posted to the item's
cost of goods account (its own, else the chart's) under the void or edit that
caused it, so Inventory reads quantity x average cost afterwards, 0.00 with
nothing on hand. The receiving side is covered as well: stock that comes in
while the count is below zero (sold ahead of its receipt) first fills that
hole, and the difference between what the units sold ahead were costed at and
what they cost now goes to the same cost of goods account under the bill, so
bill 5 at 10.00, invoice 8, bill 3 at 14.00 leaves 0 on hand, Inventory 0.00
and the 12.00 difference in cost of goods, where it used to leave 12.00 in
Inventory with nothing on the shelf; a receipt bigger than the hole is stock
at its own price past it, and a sale's void, a credit memo's return and a
count adjustment up fill the hole the same way. A bill's void or edit that
takes stock already sold below zero now says so in the response's `warnings`
("Widget: 2 on hand; this void takes it to -3."), the way a sale past the
stock does, and the Bills page shows it as a toast; with Refuse a sale of
more than is on hand turned on, the void or edit is refused naming the item
and the shortfall, with nothing posted. Each reversal movement names the
receipt it reverses ("VOID Bill B-2 line 2") and the movements API carries
`reverses_movement_id`, so the two reversals of a two-line bill no longer
read the same. Vendor credits now keep Inventory at quantity x average cost
too, and a credit that returns more of an item than is on hand says so in
`warnings` ("Widget: 2 on hand; this credit takes it to -3.") or, with that
setting on, is refused.

**Sub-customers with parent billing** (#638, from Discussion #633). A customer
can now sit under another, one level deep, the way QuickBooks spells
"Parent:Sub": a property manager keeps each property as a customer and each
tenant as a sub-customer under it. A tenant is made inactive on move-out
without touching the property (making a parent inactive asks about its active
sub-customers first, and can take them along), and everything rolls up to the
property: its page lists its sub-customers with their balances and the total.
Every customer picker shows a sub-customer as "Parent: Sub" under its parent,
and searching the property's name finds its tenants. Bill with parent, on the
sub-customer, puts its invoices on the parent's A/R: the printed invoice bills
the parent and names the sub-customer under the address, the parent's
statement and A/R Aging row carry the sub-customer's open items, overdue
statements and collection letters go to the parent, and the parent's payments
apply to the sub-customer's invoices. Without it a sub-customer is billed and
aged on its own. The IIF import asks whether a file's Customer:Job names are
sub-customers or jobs (jobs, as before, unless told), and the QuickBooks
Online export's "Parent:Sub" customers come in as parent and sub-customer. A
name in an imported file is read the way QuickBooks spells it: a bare name is
a top-level customer, never a tenant that happens to share it, so a file's
"Smith" does not post to "Oak St:Smith" and "Smith:Unit 2" never makes a
third level; a three-level name is imported one level deep and the import
says so. A statement's payment and credit lines are what relieved the
invoices on it, whoever paid, so a tenant's own statement shows the
property's payment that paid its rent and reads what the tenant owes, and
while the property's money is on a tenant's open invoices, Bill with parent
stays on. A property is not made inactive while a tenant billed with it
still owes (the 409 says what is owed and what to do), the question about
active tenants names each one's open balance, and a tenant is not made
active again under an inactive property. A credit memo of the property
applies to a tenant billed with it, as a payment does. The IIF export spells
a sub-customer "Parent:Sub" on every row, every invoice response names a
sub-customer the same way, the printed invoice prints the billed customer's
country, and a second property's Unit 1 is not a duplicate of the first's.
Tenants do move: once every invoice the property's money is on is settled, a
tenant may be billed on its own or moved to another property, and the
statements keep the history. A customer's statement lists its own payments
and credits that relieved another customer's invoices as a pair, the payment
and the invoice it paid ("for Unit 1: #1001"), so the former property's
statement still shows what it paid and its balance is unchanged, and the new
property's statement carries neither the old property's payments nor the
invoices they relieved. The printed invoice keeps the Bill To it was made
with: the name and country are frozen on the invoice with the street, so a
move or a flag change afterwards does not alter a printed invoice, and
neither does renaming the customer, the way its street never did (books from
before take the name and country of the customer each invoice is billed to
at the upgrade). An invoice moved to another customer by an edit, a
duplicate and an estimate converted to an invoice are billed as of that
moment: the whole Bill To, street, name and country, is the payer's then
(the property's for a tenant billed with it) and the ship-to the
customer's. Recurring invoices and a pay application's invoice, which used
to carry no street and printed a name alone, are billed the same way. An
edit can correct the invoice's addresses, and a duplicate is checked against
the credit limit as a new invoice is. The printed Ship To keeps its country
the same way: the country is kept on the invoice with the ship-to street,
the customer's own, so an old invoice no longer prints the country a
customer has moved to since under the street it was sent to (books from
before take each invoice's customer's ship country at the upgrade), and an
edit can correct it as it corrects the street (`ship_to_country`). An
address part an edit sends empty is now left empty, also when the edit moves
the invoice to another customer, where it used to take the new customer's
anyway; a new invoice still fills a part left empty from the customer. An
invoice with a payment or credit memo applied to it stays with its customer:
moving it to another customer is refused with a sentence naming each payment
and credit, whose it is and for how much, and saying to void it and enter it
again where it belongs first (409 `money_applied`), since the moved invoice
put the payment on both customers' statements. Every customer now
answers `billed_balance`, what sits on its A/R, its own open documents plus
those of the tenants billed with it, the figure its A/R Aging row shows; the
Customer Center shows it as what a property owes, beside its own balance and
the roll-up, and the customer CSV names a tenant in full, "Parent: Sub". The
credit limit checked when an invoice is saved is the payer's: an invoice to
a tenant billed with its property is checked against the property's limit
and what sits on its A/R, tenants included. Every tenant listed under its
property shows its own name, not only the first, and among the tenants of
one property only the same name is a duplicate, so Unit 2 may follow Unit 1.

**Memorized bills and journal entries, entered on a schedule** (#605, asked
by two people moving from QuickBooks). A bill or a journal entry can now be
kept whole with a schedule: the vendor, terms, bill number and every line
with its account, memo, job, cost code and class for a bill; the lines,
reference, basis and adjusting mark for a journal entry. The schedule takes
the choices QuickBooks offers (daily, weekly, every two weeks, twice a
month, monthly, every two months, quarterly, twice a year, yearly, or every
N days, weeks or months), a next date, and an end date or a number of times;
a monthly schedule begun on the 31st lands on the last day of a shorter
month and on the 31st again after it, and twice a month is the next date's
day and fifteen days later. A recurring invoice now keeps the day of its
start date the same way: one begun on the 29th, 30th or 31st used to slip
to an earlier day for good after the first shorter month (the 28th, after
February), and a catch-up could make one invoice too many in the month it
ran. One that has already slipped goes back to its day at its next
installment, and a re-activated one resumes on that day. A frequency that
carries its own count (every
two weeks, twice a month, quarterly, twice a year) takes no interval: sent
with none, or 1, it is that count, and with another it is refused, naming
the word; daily, weekly, monthly and yearly take one. In auto-enter mode the
app posts the document on its date: it enters every due auto-enter memorized
bill and journal entry when it opens and once a day while it runs, every
missed date in order. When the company has a password, those runs wait until
someone has signed in since the app started (a sign-in the app remembers
counts, an API token does not), so nothing is entered behind the sign-in
screen; the audit log names the person signed in for what a run enters (an
administrator or bookkeeper), or "scheduled run" when nobody signs in (a
company with no password yet, the cron script) or only a read-only or an
accountant's sign-in has. The Memorized Transactions page says what was
entered while
you were away (or, when a run entered nothing and had to skip something,
what could not be entered and why), and a box under its list (on by default)
turns the automatic runs off, for a server that runs
`scripts/run_recurring.py` from cron instead; the script catches up both
kinds the way Enter All Due does, every missed installment and occurrence,
where it used to make one installment of each recurring invoice per run.
Recurring invoices are not entered on their own: as before, they wait for
Generate, Enter All Due or the server's cron, so a company upgrading with an
overdue schedule finds no invoices it did not ask for, and the Memorized
Transactions page lists their mode as Generated, with a note naming those
three. Enter All Due, pressed by you, enters every due schedule of both
kinds, every missed date in order however far behind; when another window
generates one of those installments first, it keeps going, as the cron
script does, so the installments after it are still made in the same run.
In remind mode it waits on the due list until
Enter now posts it, dated the scheduled date or today, and moves the
schedule on. Enter now names the occurrence the page showed: two windows
pressing it for the same occurrence post one document, and a page left open
after that occurrence was entered elsewhere (another window, Enter All Due
or the app's own run) is told so, with the schedule's next date, and posts
nothing, rather than entering the next one early; dated today, it still
enters that occurrence. Asked for an occurrence later than the schedule's
next one, Enter now says that occurrence is not the next one, naming both
dates, and posts nothing. The schedule is moved on in one guarded statement
before anything posts, and a recurring invoice's installment is claimed the
same way, so two generations at once (two windows, Generate, Enter All Due
or the cron script) invoice a period once: Enter now on an installment just
generated says so and makes nothing, and a run leaves it to the other. When
the company file is busy saving another change, Enter now says so and asks
you to try again in a moment, and a run names what it could not enter.
Enter now on an ended schedule says it has ended, paused or not, and so do
Resume on one and ticking Active again on a recurring invoice past its end
date ("move or clear the end date first"), which names the end date the
schedule has, and an end date sent with it that is still too early; an
edit that moves the end date past the next date, or clears it, in the same
request goes through. A schedule that ended by its number of times says to
raise the number of times instead. A memorized
bill's number follows one rule: left blank, each bill is numbered the date
and the vendor's initials, as Enter Bill numbers one; a number on the
template is used as it is on the first bill and -2, -3 after that, since a
vendor's bill number cannot repeat, which is why Memorize from a bill leaves
the number blank. Schedules pause and resume (resuming skips the dates
missed). The new Memorized Transactions page, beside Recurring Invoices in
the sidebar, lists every schedule in one place, recurring invoices included,
with type, next date, how often, mode, last entered, status and amount, a
Due filter, and Enter now, Pause, Edit and Delete on each; Memorize on a
bill's page or a journal entry's page starts a memorized one from it. API:
`/api/memorized` (GET, POST, PUT, DELETE; a recurring invoice's row has
the mode `generate`), `/api/memorized/due`,
`/api/memorized/{id}/enter`, `/pause`, `/resume`,
`/api/memorized/enter-due`, `/api/memorized/entered-recently`, and
`/api/recurring/{id}/generate` to enter one recurring invoice now (both
Enter now routes take the `occurrence` the page showed); the setting is
`auto_enter_on_open`. IIF carries no memorized transactions, so the
QuickBooks guide says to rebuild them here. Migration `c9e5a7b3d1f2` adds
the two tables.

### v2.31.0 — Split expenses, lines that move, and stock that comes back

**From the release gate.** Voiding a credit memo's return took the stock out at
the return's own cost without re-averaging what was left, so once a dearer
receipt had come in the ledger's Inventory and the stock valuation (quantity
times average cost) parted ways, and a residue stayed in Inventory with
nothing on hand; the average now follows the value that leaves, and the two
figures stay one figure. An expense's `memo` over the API read as its first
line's memo once lines carried their own; it is the memo typed on the expense
again. Typed Cc addresses plus the always-copy settings over fifty together
were refused as a failed send blamed on the SMTP settings; the limit's own
sentence answers (400) before anything is rendered. Insert line below left
the keyboard on the page, because the new line's item picker becomes a
type-ahead box a moment after the line lands; the focus now goes to that box.

**A sale's reversal comes off each posting's own accounts at its own cost**
(#622, @ContractorKeith). Voiding a sale, or editing its quantity down,
reversed the cost at the item's current average cost against the item's
current accounts, so a reversal after the item's cost or accounts had
changed left a residue in Cost of Goods Sold and Inventory. The reversal now
walks the sale's own postings, newest first, and takes each off the accounts
it went to at the cost it carried, one reversal movement per posting naming
the one it reverses (`inventory_movements.reverses_movement_id`, migration
`b8d4f2a6c1e3`); a reversal of a sale posted before this release is charged
to the oldest posting, and a piece with no account to post to is logged
rather than dropped. The credit memo return in this release (#641) walks the
same postings.

**The sidebar's bottom link now calls for artists.** The link under the left menu pointed at the discussion asking who uses SlowBooks for real work; it now opens the artists' call to action (discussion #636), which is how the community art repo finds its contributors.

**Reinstalling the same version replaces the program file** (#643). Running
the Windows Setup over an install of the same version replaced every file
except SlowBooksPro.exe, because every build of a version carries the same
version number and the installer took the program file already there for the
one it was shipping. The installer now replaces the whole program folder
whatever version is already there.

**Job reports read a timestamp on the local day** (#644). A cost-to-complete
forecast and a change order approval are stored with a UTC timestamp, and the
construction reports compared that timestamp's UTC date with the local "as of"
day. On a US evening, once it was already the next day in UTC, a forecast
typed that night made the WIP Schedule as of the same day warn that it was
entered the next day (on the screen, in the CSV and in the PDF), and a sub
change order approved that night dropped out of Commitment Status as of that
day; the change order log and the WIP revised contract read an owner change
order's approval the same way. The timestamp is now read as the local calendar
date before the comparison. Also, a commitment that is partly billed now reads
as sent on an as-of day before its first bill, the way a commitment closed by
a later bill already read as open before that bill.

**The About dialog credits the artists** (#635). The community art repo,
github.com/VonHoltenCodes/Slowbooks-Pro-Art, promises everyone whose art
ships in the app a credit in About, and About now keeps it: an Artists
section with each artist by name, the pieces they made and where the app
uses them, and a link to them when they gave one. The credits are a small
file shipped with the app, app/static/artists.json, so adding an artist is
one line in that file and not a code change. Until the first piece lands the
section says the turtle is waiting for its first artist and links to the art
repo.

**A credit memo's lines take their own class and job** (#640, from
Discussion #633). A memo's lines all posted with the header's class, so a
credit against work in two divisions had to be two memos. Each line now
takes a class and a job of its own, as an invoice line does: the form draws
the Class cell on every line once the company has a class to choose, the
reversal of that line's income posts with the line's class and job, the tax
and receivable lines with the memo's, and a line left without one takes the
memo's. P&L by Class and P&L by Job net the credit against the division or
job that earned the sale, and a void nets each back to zero. The memo's
entry now carries the memo's own job as well (it carried the class only), so
a memo with a job counts on P&L by Job, and a job on a memo line alone keeps
the job with its customer the way a job on an invoice line does. Over the API
a line's `class_id` and `job_id` are optional, and a line's job must be the
customer's, as the memo's is.

**A sale past what is on hand says so** (#642). An invoice or a sales
receipt that sold more of a stock item than was on hand posted without a
word, and the count went below zero where only the Items page's To reorder
list showed it. The sale still posts as before (some businesses enter the
receiving bill after the sale), and now the response carries a `warnings`
list in plain words ("Widget: 2 on hand; this sale takes it to -4."), which
the invoice and sales receipt forms show as a toast after the save; a line
shows "N on hand" under its quantity once a stock item is picked. A new
setting, Refuse a sale of more than is on hand (`inventory_refuse_oversell`,
off by default, under Invoice Defaults), turns the warning into a refusal
naming the item and how many short, with nothing posted. The Items page
shows a count below zero in the warning color with a note saying what it
means, and the item's form, Adjust and History say it in words.

**Hide zero balances on the statements** (#625, from Discussion #354). The
Profit & Loss and the Balance Sheet already left out an account with no
activity, but one that had activity and nets to $0.00 for the period, or a
Balance Sheet account that ends at $0.00, still printed. The Profit & Loss,
the Balance Sheet, the Trial Balance and the P&L Detail now have a Hide zero
balances checkbox (`hide_zero=true` on the report, its PDF and its CSV) that
leaves those accounts out, a parent whose every sub-account is zero with
them. The totals are the same either way, and the choice rides on the
address, the saved report and the PDF and CSV links the way the Basis choice
does. On the Trial Balance a row goes when both of its columns are empty, so
each column still adds up to its total. Off unless asked for.

**An item of your own can be a discount** (#639, from Discussion #633). A
negative line on an invoice or sales receipt was allowed only on the item a
QuickBooks Online discount came in on; a discount item made here was refused
with "rate must be non-negative; use a credit memo for refunds". The item
form (product and service items) now has "Discount or concession: may carry
a negative price". A line on such an item takes a negative price, and the
amount comes off the item's income account on the accrual and the cash basis
both. Every other item, and a line with no item, is refused as before, in the
same words. The item a QuickBooks Online discount came in on is marked the
same way by the migration, so one rule covers both; the items CSV export and
import carry a Negative Price column, and an IIF item of type DISC imports
marked. API: `allows_negative_price` on the item create, update and response,
with `is_discount` saying whether a line on the item may go negative.

**Choose where each piece of a pay run posts** (#620). Settings → Payroll
Accounts names the account for net pay, gross wages, employer payroll taxes
and each payable (federal and state withholding, Social Security, Medicare,
FUTA, SUTA, other deductions). Each defaults to the seeded account payroll
always posted to, so a company that chooses nothing posts exactly as before.
Net pay can go to a bank account or to a liability such as 2300 Payroll
Liabilities, for wages paid later: the run then credits 2300 instead of the
bank, the Balance Sheet carries the wages until they are paid, and the
payment is recorded against 2300 when it goes out (a check or register entry,
a bill payment, or a journal entry). The save refuses an account of the wrong
type, an inactive one, a credit card or a control liability, in a sentence
saying what the piece takes; a chosen account that stops working refuses the
pay run rather than posting somewhere else; and voiding a run reverses the
accounts it posted to, whatever the settings say by then.
`GET /api/settings/payroll-accounts` lists the pieces with their chosen and
default accounts.

**A credit memo that takes stock back puts its cost back too** (#641, from
Discussion #633). A credit memo for a returned stock item put the quantity
back on the shelf but posted nothing for its cost, so Inventory and Cost of
Goods Sold kept the sale's cost after the goods were back. The return now
posts the cost of what came back, Dr Inventory / Cr Cost of Goods Sold, in
one entry per memo that the stock movement links to. When the memo names the
invoice it credits, the cost is the original sale's, taken off that invoice's
sale postings newest first and put back on the accounts those postings used,
even if the item's cost or accounts have changed since; a memo naming no
invoice uses the item's average cost and the item's accounts. Voiding the memo
reverses the entry and the movement together. The Profit & Loss's cost of
goods and Sales by Item's COGS column both net the return, so the margin on a
sale that was partly returned is what it should be. Returns posted before this
release stay as they are: one journal entry moving the cost from Cost of Goods
Sold to Inventory corrects a past return.

**Cc and Bcc addresses are read the way a mail program reads them** (#611,
@ContractorKeith). A pasted `"Smith, Bob" <bob@x.com>` is one address and its
display name is dropped, so the Cc header carries bare addresses; an entry
that is not an address (non-ASCII, malformed, or text left over from a
header-injection attempt) refuses the send (400) or the settings save (422)
naming it, rather than sending to a guess; an address both typed and in the
always-copy settings is copied once; the always-copy settings are stored
normalised, at most 500 characters of addresses; and the log row is cut to
its column so a long list can never fail the send's own log entry.

**Move lines and insert one in the middle of a document** (#604, from
Discussion #595). On an invoice a line could only be added at the end or
removed, so a missed line meant removing and re-keying everything below it.
Every line form (invoices, estimates, sales receipts, credit memos, recurring
invoices, bills, purchase orders and vendor credits) now has Move line up and
Move line down buttons on each line, a handle to drag a line with the mouse,
and an Insert line below button that opens a blank line right under that one.
The totals follow, and the order is saved with the document and used on the
screen, the PDF and the print view. Saving a document whose lines only
changed order now keeps the new order, and the order is always the order the
lines were sent in.

**Enter Bill shows the vendor beside the form** (#601, from Discussion #593).
Pick a vendor on Enter Bill (or open a bill to edit it) and a panel beside the
form shows what you owe them, their last five bills and payments, and their
notes, with a link to the vendor's page. The owed figure is the vendor page's and the A/P aging's.
It fills in while you work, never holds the form up, clears when the vendor is
cleared, and sits below the form on a narrow window.

**Receipts on register entries** (#600, from Discussion #593). A check, a
deposit or a card charge typed straight into a bank or card register can now
take attachments, the same Attachments panel a journal entry has. Open the
entry with Edit and attach the receipt, the scanned check or the deposit
slip; it stays with the entry, even if the entry is later voided. A firm that
keeps a paper trail for every transaction no longer has to re-enter register
entries as Expenses just to hold the file.

**An expense can be split across several accounts** (#599, from Discussion
#592). A lump sum on a bank or card statement often covers several kinds of
cost, and the Expense form could only record it against one account. The form
now has a Lines grid like a bill's: each line takes an account, a memo, a job,
a cost code and cost type, a class and function, and a billable mark of its
own, and a running total shows the amount paid against what the lines add up
to. It starts with one line, so a plain receipt is entered as before; Scan
Receipt fills that first line. The lines must add up to the amount paid, and
a line of 0.00 is refused. The ledger takes one debit per line and a single
credit to the account it was paid from, so reports by account, job costing and
the printed check's stub (which lists every line) see each share; voiding
reverses all of them. Through the API, `POST /api/expenses` takes `lines`, and
the older single `expense_account_id` still works as one line.

### v2.30.0 — Construction from estimate to pay application, and reports on a cash basis

**Stripe payments record again.** On the current Stripe library a paid
checkout's webhook was answered with an error and the payment was never
recorded, and Check payment status failed the same way; the library's
objects are no longer dictionaries, and the provider read them as one. Both
work again, and with the clearing account on the processing fee is booked
from the payment as #583 intends.

**Sales Tax on the cash basis ties to Sales Tax Payable on a pay
application's invoice.** Such an invoice holds retainage back, so its amount
due is less than its total; the report prorated each payment's tax on the
total while the payment's own cash lines prorated on the amount due, and the
two disagreed. The report now prorates the way the cash lines do, to the
cent.

**The desktop window's zoom level comes back after a relaunch, and Ctrl +
wheel zooms on a Mac.** On Windows the level was kept but not applied again
at the next start; on a Mac only the keys zoomed. Ctrl + wheel (Cmd on a
Mac) now steps the same remembered level on both.

**Contact support's Send opens the mail program on a Mac.** The desktop
window on macOS dropped the mailto link; it now hands it to the launcher,
which opens the default mail program with the message written.

**A wide report's scrollbar stays in view.** A report wider than its window
(the WIP Schedule) scrolled sideways only from a bar at the table's foot; a
bar at the bottom of the window now scrolls it while the table is in view.

**Smaller:** the note that lists an entity type's equity accounts names them
the way the company does (no numbers when account numbers are off); the
Commitment Status report as of a date shows a commitment's status on that
date, not today's "closed" on a row that was still open then; the refusal to
edit a locked contract sum says an *approved* change order locks it; at 1280
wide the top bar keeps the company name beside Contact support (the clock
and the brand's year give way below 1366).

**A lien waiver per payment and job** (#576). A payment applied to two jobs'
invoices used to get one waiver, for whichever invoice came first, and a
payment whose first invoice carried no job waived the whole payment. A waiver
is now for one payment and one job: its amount is what the payment applied to
that job's invoices, `POST /api/lien-waivers` takes a `job_id` (needed only
when the payment pays more than one job; refused with 400 `job_required`
naming the jobs otherwise), the Waivers screen makes the waiver for its own
job, and one of each type is allowed per payment and job.

**Voiding a pay application is all or nothing** (#576). The application's
deposit payment, its invoice and the application itself are now voided in one
transaction. Before, the deposit was voided and saved first, so when the
invoice's void was refused (a payment still applied, the closing date) the
deposit stayed voided under an application and invoice that still stood. A
refusal now leaves all three as they were.

**Sales Tax report on the cash basis; retainage on bills; payroll stays on
both** (#483, step 4). Reports > Sales Tax takes a Basis (Company default /
Accrual / Cash), like the Profit & Loss does. On the cash basis it lists the
tax collected on the money received in the dates, each payment taking its
invoice's sales, taxable amount and tax in the proportion paid, and checks
that against Sales Tax Payable on the cash basis; credit memos are not
counted (no cash came for them). The accrual report is unchanged, and
paying the tax is the same either way. A bill that holds retainage is
expensed on the cash basis only as it is paid: paying the net recognizes
that much of each expense line, and the held part is recognized when it is
released (so the Balance Sheet carries no Retainage Payable on the cash
basis until then). Pay runs read the same on both bases: payroll
liabilities stay on the cash Balance Sheet, as other current liabilities do.

**Cash basis: editing a paid invoice or bill, and a basis for journal
entries** (#483). Changing the lines of an invoice or bill that has been paid
now moves what its payments counted on the cash basis to match: if half of an
invoice was paid and you move its amount from one income account to another,
the cash Profit & Loss moves the paid half too, on the day of each payment.
(A payment on or before the closing date keeps what it has; void and re-enter
the payment to change that.) An invoice brought in from QuickBooks Online and
then edited now shows its income on its payments' dates on the cash basis
instead of dropping out of it. The journal entry form has a new Basis choice,
Both (as before), Accrual only or Cash only: enter an opening Accounts
Receivable or Accounts Payable balance as Accrual only and it stays on the
accrual reports without sitting on the cash Balance Sheet. Editing or voiding
the entry keeps its basis.

**Reports on a cash basis, step 2** (#483, @ContractorKeith). The Trial Balance,
General Ledger, Profit & Loss Detail, an account's drill-down (and a P&L
total's), P&L by Class, by Job and by month, Job Profitability and the
nonprofit Statement of Activities, Statement of Financial Position and
Statement of Functional Expenses now take the same Basis choice the Profit &
Loss and Balance Sheet have (Company default / Accrual / Cash, beside the
dates; `?basis=cash` on their API, PDF and CSV, which say "cash basis" when they
are). On the cash basis a ledger line is the payment's: income on the day the
money came in, in the paid proportion, and the balance brought forward is
read the same way, so each account still foots. A drill-down opened from a
cash-basis statement stays on the cash basis, so its lines add up to the
figure clicked. Without a choice they follow Settings → Company → Report
Basis, and on the accrual basis they print what they always did. The
Accountant's Package now sends its General Ledger and Trial Balance on the
company's basis too, and its README says so.

**Trial Balance: balance-sheet accounts at their balance as of the end date**
(#597). For a date range the Trial Balance showed only that range's activity
on every account, bank and card accounts included, so it never matched a
QuickBooks Trial Balance side by side. Asset, liability and equity accounts
now show their balance as of the end date, on the debit or credit side; income,
cost and expense accounts still show their activity from the start date. The
earlier periods' net income, which the balance-sheet rows carry and the
income and expense rows leave out, prints as one "Net Income (prior periods)"
row so the debit and credit totals still agree. The screen, the PDF and the CSV
(the accountant's package included) all read the same way.

**A retainage set by hand on a converted bill survives a re-post.** Editing
the lines, tax or date of a bill converted from a commitment re-computed the
retainage held at the commitment's rate, wiping an amount that had been set
by hand through the API. A hand-set retainage now stays; one that was just the
commitment's rate on the old lines still follows the rate to the new lines.
The bill records which it is (`retainage_manual`), so a derived retainage
keeps following the commitment's rate after that rate is changed, instead
of being mistaken for a hand-set figure and frozen at the old percent.

**The desktop window zooms.** Ctrl +, Ctrl - and Ctrl 0 (Cmd on a Mac) now
make the desktop app's window larger, smaller or normal again, and the level
holds across pages and launches; Ctrl + wheel zooms the window and its document
windows. They did nothing before. (#597)

**Void can record a refunded processing fee.** Voiding an online payment
leaves the fee its provider kept booked as an expense, and the Void button
gave no way to say the provider had given the fee back. The Void confirm on
an online payment with a booked fee now has a "The provider refunded its
processing fee" checkbox, unticked by default; tick it and the fee is
reversed with the payment. Other payments' Void confirm is unchanged.

**An inventory sale's cost posts to the item's COGS account** (#622, from
Discussion #621, @Financials911). Selling a stocked item posted the cost side
to the first cost-of-goods account in the chart (5000, the parent) whatever
the item's *Expense or COGS Account* said, so the Profit & Loss showed it as
"Direct postings to Cost of Goods Sold" instead of under the sub-account. The
sale, its void, and a QuickBooks Online document that becomes ours now post to
the item's account when it is a cost-of-goods account; an item with no account
or an expense-typed one posts to 5000 as before. Entries already posted stay
where they are: one journal entry moving them from 5000 to the right
sub-account cleans up history.

**CC and BCC on email** (#611, from Discussion #607, @PeterRichardsonGolf).
The Email Invoice dialog now has CC and BCC boxes, comma-separated. Settings →
Email (SMTP) gains *Always CC* and *Always BCC*: addresses copied on every email
the program sends, so statements, collection letters and acknowledgments carry
them too, with no dialog. Bcc is never written into the message, only the
envelope. Recent sends shows the copies under the recipient. API: `POST
/api/invoices/{id}/email` accepts `cc` and `bcc`.

**One bank deposit, several donors** (#606). A deposit that is really two
gifts, $750 each from two donors, can now be booked as one entry with a line
per donor. In the register's + Entry (and in the bank feed's add call, which takes
the same lines), every line has a Customer (Donor in a nonprofit) and, when you use
classes or funds, its own Class or Fund; "+ New Customer" in the list adds
one on the spot. The deposit matches the bank statement, and each donor's
year-end giving statement and gift count include their own line; voiding the
deposit takes them all back out. The register shows the donor's name on a
one-donor deposit and "Split (2 names)" on several. An entry you booked
earlier can have a donor added from its Edit form, a reconciled one included,
since a name changes no amount, and each donor line can print or email the
same thank-you letter a donation gets. Check images on a deposit are not part of
this.

**Print the checks Pay Bills wrote in one go** (#603, from Discussion #594).
Each check used to print on its own from its payment. Pay Bills by check with
Check # left blank now leaves the checks waiting, and **Bills → Print Checks**
(offered right after Pay Bills, too) lists them for a bank account with a tick
box on each. The starting check number is filled from the next number on the
account and numbers the ticked checks in order; any row's number can be
adjusted. Print Checks makes one PDF with a check to a page on the usual
voucher stock, gives each check the number it printed with, and takes it off
the list. A number the account already has, a void payment and a payment
dated in a closed period are refused. For API users:
`GET /api/checks/unprinted` and `POST /api/checks/print-batch`. The list
opened after Pay Bills ticks only the checks it just wrote, opened from the
Bills page it ticks none (Select all is there), a payment dated on or before
the closing date is not listed at all, and a number the account already has
asks the same keep-or-edit question a single check does, under the same
warning setting (`?allow_duplicate_check_number=true` keeps it).

**A bill's memo prints on the check that pays it** (#602, from Discussion
#594). A check printed from a bill payment had a blank memo line, though the
bill carried the account or invoice number the vendor wants on it. Paying
one bill now carries that bill's memo onto the payment and its check; paying
several bills leaves the memo for you to type, and a memo you enter yourself
is never replaced. The payment's view has a **Check memo** field you can edit,
and Print Check saves it before the check opens.
**A register line opens over the register.** Clicking a line in a bank or
card register used to go to the posting's own address, which drew that
document's whole list first: for a journal entry, every journal entry in the
company, which took minutes on a file with years of imported history. Closing
it then left you on Journal Entries instead of the register. The line's
posting now opens over the register, with nothing else loaded, and Close
comes back to the register where you were; voiding or saving it there brings
you back to the register too. Opening a document by its address
(a bookmark, a report's drill-down) is unchanged; Ctrl-click still opens it
in a new tab.

**Balance Sheet: sub-accounts beneath their parents, a total per family**
(#565, from Discussion #562, @ContractorKeith). The Balance Sheet now prints a
parent's family together, as the P&L has since #416: the parent as a heading,
its sub-accounts indented beneath it, the parent's own postings as "Direct
postings to …" and a "Total …" for the family, inside each Current / Fixed /
Other Assets and Current / Long Term Liabilities group and in Equity — on the
screen, in the PDF (the accountant's package included) and in the CSV, with
and without the prior-year comparison, where each family total has its
Current, Prior Year, $ Change and % Change. A parent gathers only the
sub-accounts that print in its own group; a sub-account placed in another
group by its detail type prints there, flat, by its full path. Every line
prints once, no figure or subtotal moves, and a chart with no sub-accounts
prints exactly as before. An account line still opens its transactions; a
family's total has no drill-down yet (the #479 set drill-down reads a
period's lines, not a balance to date). The API's `groups[].tree` and
`tree.equity` carry the rows; the flat lists stay for the drill-down.

**Vendors: search the list, and a payment history per vendor with CSV export**
(#569, @ContractorKeith). A vendor's page has a **Payment history** section
in place of the two payment lists: every bill payment, direct expense (Enter
Expenses) and bank-feed entry to the vendor in one list, oldest first with a
running total, over a date range that starts as year to date (From / To /
Show), the paid-in-range and all-time figures above it, voided rows listed,
marked and left out of the totals, and **Export CSV** for the same range
(Date, Type, Method, Check # / Ref, Amount, Running total, Paid from, Notes,
Voided, a Total paid line last), now built by the CSV export service like the
other exports. `GET /api/vendors/{id}/payment-history` answers the page
(`rows`, `totals` by kind, `total`, `all_time`; no dates is year to date, one
date leaves the other side open); `GET /api/vendors/{id}/payments/csv` keeps
its address and its all-time default. The bill-payment subtotal is summed by
the 1099 query itself, so for a 1099 vendor over a year it is the vendor's
1099-NEC figure before the register entries that name the vendor (#590, which
count by their expense lines from bank accounts only); direct expenses, which
the 1099 leaves out, are subtotalled beside it rather
than folded in. The list's search box
(#335) stays as it was — name, company, phone, email — and the list route's
`search` parameter now covers the same four fields instead of the name alone.

**Record a provider payout and match it to the bank feed** (#584,
@ContractorKeith). Step 2 of the clearing-account feature (#583, merged). When a
provider's net payout lands in the bank, the deposit line in the bank
review queue offers a **Payout…** button for any deposit whose payee names
Stripe, PayPal or Square and whose provider has clearing on. It posts a
split that credits the provider's clearing account for the gross, debits
Merchant Account Fees for any fee the payout still carries, and leaves the
net in the bank — through the normal Add path, so the statement line links
and voids/reconciliation behave like any bank entry. A payout that arrives
without a feed is recorded from the provider's settings card with **Record
payout** (date, bank account, net, fee), which posts the same split. Each
provider's card shows the clearing balance awaiting payout with a link to
its register; it returns to zero once every payout is in.

The **Payout…** modal prefills the gross with the deposit's net and shows the
clearing balance for information (clearing already holds the net of every
capture not yet paid out), and both the review-queue and the Record payout
routes refuse a gross larger than the clearing balance. A deposit that
already matches an entry in the books, such as a payout recorded by hand
whose feed line arrives more than five days later, offers Match instead of
Payout… and the payout route refuses to post it twice. Refunds and disputes
(a void of an online payment) reverse against the provider's clearing
account, never the bank, and a void leaves the fee the provider kept booked
as an expense unless it is marked `fee_refunded`. Voiding a payment that
looks already paid out warns (`warning` on the void response). Turning
clearing off while the account holds money warns and keeps payouts available
until the balance is zero; new payments then go to Undeposited Funds. The
manual route rounds its amounts and names the provider "PayPal", not
"Paypal".

**A clearing account per payment provider, with the processing fee** (#583,
@ContractorKeith). Each online-payment provider (Stripe, PayPal, Square) gets
an optional clearing-account setting, off by default. With it off, a captured
payment keeps posting DR Undeposited Funds / CR A/R exactly as before. With it
on, the payment posts DR the provider's clearing account (an asset created on
demand — "Stripe Clearing" / "PayPal Clearing" / "Square Clearing", or an
account you choose) / CR A/R gross, and the processor's fee posts DR Merchant
Account Fees / CR clearing in the same entry — so the clearing balance is the
net payout you'll later see land in the bank. The fee comes from the Stripe
balance transaction, the PayPal capture's `seller_receivable_breakdown`, and
the Square payment's `processing_fee`; when it isn't known yet (Square can
report it late) only the gross posts. A clearing payment doesn't appear in
Make Deposits, because it isn't in Undeposited Funds. Settings → Online
Payments carries the toggle and the two account pickers on each provider's
card. (Recording the payout and matching it to the bank feed is step 2, #584.)

**Account numbers optional on the chart** (#567, @ContractorKeith). From
support: many businesses no longer number their accounts. Settings → Company
has a new box, **Use account numbers**, ticked by default so a company that
leaves it alone sees no change; the setup wizard asks a new company. Unticked,
every picker, report and PDF names an account by its name alone instead of
"6100 - Name", the Chart of Accounts and the Trial Balance hide the Number
column, accounts list by name within their type, the quick-add panel leaves
the number off, and a chart import brings a row with no number in unnumbered
instead of handing it the next free one. A number is optional on the account
form either way (as since 2.23.5), an account keeps the number it has, and
ticking the box again with unnumbered accounts in the chart is allowed: those
simply show no number until given one. The seeded chart keeps its numbers, and
the control accounts (1100, 2000 and the rest) are still found by theirs, so
nothing posts differently. One label helper on each side decides
(`app/services/account_label.py`, `accountLabel()` in `utils.js`); the pages
that built "6100 - Name" by hand now go through it. Every PDF and message follows
it too: the drill-down and adjusting-entries PDFs (and the drill-down's file
name), the nonprofit functional-expenses PDF, the bank reconciliation PDF, the
closing-date exceptions report, the control-account refusals, the pay-run void
notes, the duplicate-check-number warning, the IIF, QuickBooks and chart
imports' notes and the accountant's copy preview name an account by its name
alone when numbers are off. A control account's note no longer says it is "found
by its number"; it says the software relies on the account. The CSVs keep their
number column. docs/migrate-from-quickbooks.md
answers what happens to the starter accounts after a real chart is imported.

**The QuickBooks ledger import warns about a report over 12 months** (#568,
@ContractorKeith). A Transaction Detail by Account export whose period — read
from the title QuickBooks prints above the columns — runs more than 12 months
imports as it always has, with a warning in the result: for a range over a
year QuickBooks prints the balance sheet accounts for the whole range but the
income and expense accounts for its last year only, so the earlier years can
come across half-complete; export one year per file and import them oldest
first. A July–June fiscal year is 12 months and says nothing, and the
adjusting-entries import never warns. If such a file also fails the "does not
balance" check, the first of those errors carries the same explanation. The
migration guide says the same under *One year per file*.

**The register keeps the last entry's date, and the date keys move it**
(#566, from discussion #561, @ContractorKeith). After a post, the register's
entry row and the + Entry dialog open on the date of the entry just posted
rather than snapping back to today — each register keeps its own, for the
page's life (until a reload or sign-in); no preference. In any date box, + and −
step the date a day, T is today, M and H are the first and last day of its
month, Y and R the first and last day of its year — QuickBooks-style keys,
one handler for every date box in the app. The "date far from today"
question (#481) is asked when the date is typed or moved, not again for a
date carried over from the last entry.

**The register's payee box suggests vendors and links the entry to the one
named** (#590, from discussion #561, @ContractorKeith). Typing in the payee
box — the entry row or + Entry — lists the vendors; picking one, or typing a
name that is exactly a vendor's, puts that vendor on the entry (`vendor_id`,
as a bank-feed line has, #491), so the entry shows on the vendor's payment
history (#569). `POST /api/banking/transactions` and `PUT
/api/banking/entries/{id}` take `vendor_id`, or match the payee by name when
it is left out, and the entry comes back with `vendor_id` and `vendor_name`.
A name that is not a vendor stays text and is still offered "Add as a
vendor?". A linked entry counts toward the vendor's 1099-NEC and the 1099
Summary with its bill payments, under the same rules (1099 vendor, NEC type,
$600, voided left out; a linked bank-feed line counts too); a transfer or an
unlinked payee does not. Only entries paid from a bank account count, never a
credit card (the card processor reports those on a 1099-K), and only the
entry's expense and cost-of-goods lines, not the bank amount, so a payment to
Accounts Payable or Sales Tax Payable adds nothing and a split counts its
expense part. A reprinted 1099-NEC or 1099 Summary for an earlier year can
differ from the one filed when register entries were linked to the vendor
since.

**Reports on a cash basis, step 1** (#483, @ContractorKeith). The Profit &
Loss and the Balance Sheet run on the cash basis: income when the customer's
payment lands, a bill's expense when it is paid, each prorated over the
document's lines (and their items' accounts, classes, jobs and sales tax)
by the part paid, with Accounts Receivable and Accounts Payable at zero and
a payment taken before its invoice as Unapplied Cash Payment Income (a bill
payment's remainder as Unapplied Cash Bill Payment Expense) until applied.
Settings → Company has a Report Basis default (accrual, as before), and
each of the two statements a Basis choice beside Sort by (`?basis=cash` on
their API, PDF and CSV, which say "cash basis" when they are). Every ledger
line now carries a basis; a file from an earlier build is tagged and its
payments' cash lines written once at the next start, in batches of 200
with a savepoint per payment (one that fails is logged by id and skipped,
and start-up warns with the count), on a new index of
`transactions(source_type, source_id)` that took the backfill from minutes
to seconds on a big book. The IIF, QuickBooks report and QuickBooks Online
imports write their payments' cash lines at the end of the import. Online card payments with a clearing account write their cash lines too, as does the payment of a QuickBooks Online sales receipt or invoice once an edit makes it ours; an invoice the old QuickBooks Online connector posted counts once on cash, on its posting's date. An
account, job or cost code that has only cash-basis lines (Unapplied Cash
Payment Income, say) counts as in use and cannot be deleted. When A/R or
A/P is not zero on a cash-basis report (history that came in as journal
entries), a note under the report says so, on screen and in the PDF. The
Accountant's Package follows the company's report basis for its Profit &
Loss and Balance Sheet, and its README says which. Every other report,
the registers, agings and exports stay accrual until a later step. Design:
`docs/design/cash-basis.md`.

**A legal entity type on the company** (#488, @ContractorKeith). Settings →
Company now asks for the company's legal form — sole proprietor, general
partnership, limited partnership, limited liability partnership, LLC (with its
tax election), C corporation or S corporation — kept separate from the company
type, which stays a vocabulary mode. It is unset by default, so an existing
company sees no change until it chooses. The entity type decides which federal
return the company files, and Schedule C is now offered only to the ones that
file it: a sole proprietor and a single-member LLC taxed as one. A company set
to anything else sees one sentence on the Tax Reports page saying which return
applies (Form 1065 for the partnerships and an LLC taxed as one, Form 1120-S
for an S corp, Form 1120 for a C corp, Form 990 for a nonprofit), and the
Schedule C API answers 409 with the same sentence. An unset entity type leaves
Schedule C exactly as before. A nonprofit no longer sees Schedule C; it files
Form 990, whatever entity type it has chosen. The books never change; this is a
tax-form matter only.

**Entity-aware equity accounts, and the 1065 / 1120 / 1120-S returns** (#488
step 2, @ContractorKeith; answers #557). The setup wizard now asks the legal
entity in one "Legal entity" picker (an LLC's tax election folded in), and
the equity accounts follow the entity type while the chart is still the
untouched seed and nothing has posted: a sole proprietor keeps 3000 Owner's
Equity, 3100 Owner's Draw and 3200 Retained Earnings; a partnership (or an
LLC taxed as one) gets Partner 1 / Partner 2 Capital and Distributions; a C or
S corporation (or an LLC taxed as either) gets Common Stock, Additional
Paid-in Capital and Shareholder Distributions in place of Owner's Draw. 3000
and 3100 are renamed in place, 3200 and 3900 Opening Balance Equity are never
touched, nonprofit mode keeps its net-asset seed, and the chart stays yours to
edit. Once the books have a posting, or an equity account has been renamed or
added, changing the entity type reseeds nothing: the save says which accounts
to rename or add under Chart of Accounts. The Tax Reports page now draws the
return the entity files — page 1 of Form 1065, Form 1120 or Form 1120-S, from
the P&L the way Schedule C is, with each form's own lines and summary rows,
exported as CSV under the form's title (`GET /api/tax/return`, `/csv`);
Schedule C is exactly as before for the entities that file it, and a
nonprofit's Form 990 is not drawn. An S corporation sees one note under the
entity picker, on Tax Reports and on Payroll: an active shareholder-employee
takes reasonable compensation as W-2 wages through Payroll before any
distribution, and a distribution is equity, never P&L.

**Contact support from inside the app** (@ContractorKeith). A Help → Contact
support form (beside About, on the About dialog, and on the desktop launcher's
error dialog) lets a user describe what went wrong and press Send. The app
opens the user's own mail program with the message already written to
support@slowbookspro.com — it makes no outbound network call of its own and
ships no credentials, so the no-telemetry promise holds. The email carries an
environment block (version, commit, platform, Python, deployment) and the last
~50 lines of the log, redacted before they are placed: emails, personal and
company names, dollar amounts, account and routing numbers, addresses, phone
numbers and tax IDs become bracketed tokens, while timestamps and stack traces
stay readable. A read-only `GET /api/support/diagnostics` endpoint builds the
block and tail (never 500s on a missing log). Copy diagnostics puts the full
block on the clipboard; long logs are trimmed in the mailto because some mail
clients truncate long bodies; Reveal log file opens the log's folder on native
desktop installs only. Security reports still go through GitHub Security
Advisories. See docs/support.md.

**Construction cost codes by division and section, trade packages, and a
cost type on every line** (#550, @ContractorKeith). The Construction company
type (#431) keeps its contractor accounts, its Sub vendor type with the
1099-NEC transition rule, its light vocabulary (Subcontractor → Sub) and its
Report Center ordering (Job Profitability, Job Budget vs Actual, P&L by Job).
What changes is the cost-code chart. Codes now use the two-level
division/section numbering — a **division** ("03") and a **section** ("03 30 00", with an optional ".16"
extension) — and a section sits under its division automatically. What you
type is normalized on save and import (`033000`, `03-3000`, `03.30.00` all
become `03 30 00`); a code that numbers its own way (`L-100`, `EQ`, a numeric
`1000`/`2000` chart) is left exactly as typed and never rewritten on
re-import. The switch (and the Cost Codes page's **Load standard divisions
and common sections** button) seeds the standard division titles plus a
modest set of common sections — the full numbered section list is far too
large to ship, so you import your own through **Import CSV** (a few hundred
sections with just `code,name` land normalized and auto-parented in one
call). The accounts, cost types and the standard catalog still seed only into
a company that has no cost codes of its own yet, so a custom chart is left
alone.

New **Trade Packages** (Concrete, Drywall and Ceilings, HVAC, Electrical …):
a bid package is what a sub bids and gets awarded, mapped to the cost-code
sections its costs post to. A package can span divisions; a division can be
split across packages. Construction setup seeds the defaults, mapped to the
sections it has. And a **cost type** now rides each budget, estimate,
commitment and bill line — not fixed per code — so a line can carry a type
that differs from its code's default; left blank, it falls back to the code's
type, so existing books read exactly as before. In construction mode the cost
type picker appears beside the cost code on bills, expenses, journal entries,
purchase orders and estimates (Business and Nonprofit forms keep their
columns and post the code's type); job-cost reports roll a section's cost up
under its division.

Not yet: no first-run "what kind of company is this?" prompt (company_type
still defaults to Business; Construction is chosen in Settings, as Nonprofit
is), no new accounting, no change orders / draws / pay applications screens,
no COI-expiry warning in Pay Bills, and nothing references a trade package
yet (bids and commitments are later steps). A prompt to collect a Sub's W-9
is a follow-up. See [docs/contractor-mode.md](docs/contractor-mode.md).

**Construction estimating** (#551, @ContractorKeith). The construction
estimate becomes a commercial bid. Its lines now belong to the trade packages
(#550) a general contractor awards, each line is a plain base line, an
**allowance**, an add/deduct **alternate**, or a **unit price** (a rate card,
not part of the total), and each carries a unit of measure. The **lines stay
at cost** — a base or alternate line with a unit cost is priced at cost, one
with no unit cost is priced direct and never marked up — and the four markups
are their own figures **under the subtotal**, **compounding in order**:
general conditions, then insurance, then fee, then bond, each figured on the
running total before it. On a $100,000 cost of work at 8 / 1.5 / 5 / 1 percent
that is $8,000 GC, $1,620 insurance, $5,481 fee and $1,151.01 bond, a
**$116,252.01 bid total**. The bid total is pre-tax; tax covers the lines and
the markups together (nothing when the customer is exempt), and the Total is
subtotal + markups + tax. An alternate with a unit cost is shown at its
marked-up price, and accepting it adds its cost to the markup base; an
allowance budgets its amount as cost. The customer PDF groups the lines by
package with the section code, then the allowances, alternates (marked-up
price) and unit prices in their own blocks, and foots Subtotal, a row per
non-zero markup, Bid total, Tax and Total. Converting carries the markups onto
the invoice as their own lines, so it foots to the bid.

The GC decides where markup goes: **markup on allowances is off by default**,
a per-estimate flag the form, view, totals panel and PDF show as On or Off;
on, the allowances join the markup base. **General conditions are both**: the
GC percent stays markup revenue and its amount is also budgeted as a cost (a
"GC" General Conditions budget row) when the estimate is accepted. A code
budgeted by hand keeps its own share of the markups instead of pushing it onto
the other rows.

Accepting an estimate **locks the job budget to it**: the estimate seeds the
budget from the bought scope (a row you edited by hand still wins), and those
rows are then locked — the lock is per row, so a manual budget row on a code
the estimate never touched still saves afterward, but a locked row's own key,
or re-seeding the whole budget from another estimate, is refused. There is no
unlock: a new estimate or, later, a change order moves a locked budget, and a
construction estimate that locked a budget refuses changes to its lines,
markups, customer, job, tax and status (moving it back to pending would
re-seed the locked budget); a save that resends the same values still goes
through, and Business and Nonprofit estimates are never frozen.
Converting an accepted estimate to an invoice drops the unit-price lines and
any un-accepted alternate, and now carries each line's cost type and unit cost
onto the invoice so the cost basis isn't lost. A Business or Nonprofit
company's estimate form and PDF are exactly as they were. See
[docs/contractor-mode.md](docs/contractor-mode.md).

**The contract on the job** (#552, @ContractorKeith). Review fixes: the
contract sum and contingency edit freely until the job has billing on the
schedule of values or an approved owner change order, then lock (409 `contract_sum_locked` /
`contingency_locked`; a change order moves them from there), so a sum typed
before the bid is just corrected; the original follows the sum until then;
building from an estimate stamps the original even when the job form set the
sum first, and never gives a cleared sum a new one; contract amounts are
rounded to the cent, schedule values too, the money fields are bounded to what the
database stores, and the fee percent is limited to 0-100; a fixed fee shows
no `fee_period`; and building defaults the job's fee percent from the
estimate's when the job has none. A construction job can
now carry a contract — a **lump sum**, a **GMP** (guaranteed maximum price) or
**cost-plus** — with a fee (a percent of cost or a fixed amount, the fixed fee
winning), a cap (the GMP maximum, or a cost-plus not-to-exceed), owner
contingency and a retainage percent held on each billing. A new **Contract**
tab on the job (construction mode only) shows the terms, summary tiles
(contract sum, changes, fee, cost to date, cap remaining, contingency
remaining, billed to date and %) and the owner's **schedule of values** — the
contract sum broken into billable lines (item no, description, package,
section, kind, scheduled value), which must balance to the contract sum; the
balance stays highlighted until it does. The contract sum is **pre-tax** —
tax is added on each invoice. **Build from accepted estimate**
(`POST /api/jobs/{id}/contract/from-estimate/{estimate_id}`) lays the schedule
out from the estimate — one work line per trade package (its base lines plus
any accepted alternates, **at cost**), an allowance line per allowance, one
line per non-zero markup (general conditions, insurance, fee, bond), and a
contingency line when one is set — and defaults the contract
sum to the estimate's pre-tax bid plus the contingency, so a freshly built
schedule balances to zero. `GET`/`PUT /api/jobs/{id}/contract` read and set the
terms, `PUT /api/jobs/{id}/sov` edits the schedule (a line may be negative — a
deduct alternate nets the sum down), and the Job Profitability report gains the
contract type and, for cost-plus/GMP, the period fee (`fee_period`, the fee on
that period's cost — the job-to-date contract fee lives on the contract
summary). The original contract amount is stamped once and kept while the
current sum moves. Later issues move the contract with change orders (#554)
and bill it as owner pay applications with retainage held and released (#555).
A Business or Nonprofit job is exactly as it was. See
[docs/contractor-mode.md](docs/contractor-mode.md).

**Buyout and commitments** (#553, @ContractorKeith). A commitment is a
purchase order: in construction mode a PO is either a **purchase order** or a
**subcontract**, its lines are its schedule of values, and it bills in parts.
The PO form grows a Type select, a Package, a Retainage % and scope notes
(construction only; a business company's PO is unchanged), and a subcontract
to a vendor not marked a Sub is allowed with a one-line note that its license
and insurance aren't tracked. `POST /api/purchase-orders/{id}/convert-to-bill`
now takes an optional `lines: [{line_id, amount}]` so a commitment bills a
period at a time: each line tracks billed-to-date, the PO goes **partial**
while anything remains and **closed** when fully billed. A commitment with a
**retainage %** holds that percent of each bill's subtotal on **Retainage
Payable** (2050) instead of A/P, so Pay Bills pays the net; a hand-entered bill
can hold retainage the same way. Committed cost now means the **remaining**
(unbilled) open commitment, with **committed total** and **billed to date**
alongside it in the job overview and cost tree. A new **Buyout** tab on the job
(and `GET /api/jobs/{id}/buyout`) pairs each trade package's bid against what
has been bought — variance, committed-remaining, billed-to-date and the
commitments behind it. Bills and Pay Bills carry each Sub vendor's compliance
(`vendor_compliance`: W-9 on file, COI expiry); a missing W-9 or COI warns,
while a Sub whose COI has **expired** is not paid without an override (Pay Bills
confirms and says why; `coi_override` on `POST /api/bill-payments`, recorded on
the payment). Pay Bills also offers a per-bill lien-waiver status saved through
`PUT /api/bills/{id}`, which works on closed-period bills since it posts
nothing. The To Bill dialog takes a **bill date** (default today; `date` on
`convert-to-bill`) used for the bill, its journal and the closing-date check,
editing a converted bill's lines keeps the commitment link and re-tallies
billed-to-date, and the 2050 retainage line carries the job. Editing a converted bill's lines re-computes its retainage at the commitment's rate (an explicit `retainage_held` still wins), and a fully billed commitment refuses a higher amount with a 409 pointing to a sub change order.
Sub change orders (#554), progress billing with retainage released (#555) and
the buyout report / job cost by vendor (#556) build on this. A Business or
Nonprofit company sees none of it. One behavior change for everyone: a $0
(description-only) PO line is no longer copied onto the bill a PO becomes —
the converted bill carries only the lines with money on them. See
[docs/contractor-mode.md](docs/contractor-mode.md).

**Change orders** (#554, @ContractorKeith). A change order is how a locked
construction budget, its contract and its commitments move, with an audit
trail. It comes in three kinds: a **potential change order** prices a change
the owner hasn't approved yet (and **promotes** to an owner change order,
copying its lines, when they say yes); an **owner change order** revises the
contract; a **sub change order** appends scope to a commitment. Material and
labor are priced separately, each line carrying its own markup — the line's,
else the change order's, else the job's new **Markup on change orders**
contract term (kept between -100% and 1000%) — and allowance- and
contingency-funded work carries **none by default**, with an **Apply markup**
flag on the change order to turn it on (the record, form and PDF show whether
markup was applied). An owner change order's **funding** decides the
effect on approve: *contract* adds its sell total to the contract amount,
appends a read-only `change_order` line to the schedule of values and writes
locked `source=change` budget rows with the sell as revenue (the job-cost
tree's Changes column); *contingency* draws the owner's contingency down (409
`contingency_exceeded`), and *allowance* spends an allowance line at its sell price, markup included, as contingency does (409
`allowance_exceeded`), both writing the cost with no revenue (the contract
already carries that money). A sub change order appends cost-only lines to an
open commitment (a sub change order linked to an owner change order approves only while the cost of the approved ones under it, this one included, stays within the owner change order's cost: 409 `owner_co_budget_exceeded`; the lines a change order added keep their job, cost code, type, quantity and rate on a plain purchase-order edit) on the same job (409 when it is on another job or not open),
and the Buyout tab's *bought* grows. The CO's figures freeze at approve, so
changing a contract term afterward never moves an approved CO. Every effect
reverses on **void** — except a commitment line already billed against, which
refuses the void (409 `co_billed`). **Numbers run per job**: the job number,
then `CO-001`, `PCO-001`, `SCO-001` (a job with no number uses `J<id>`; older
company-wide numbers keep theirs). A **PCO can be revised** (`POST
/api/change-orders/{id}/revise`): the new revision (`…-R2`) supersedes the
prior one, which stays as history, the list shows the latest, and only the
latest promotes. **Several PCOs roll up into one owner CO** (`POST
/{id}/promote` with `pco_ids`): the owner CO carries all their lines and each
PCO links to it. The commitment and budget can no longer drift apart: a sub CO
made from an owner CO approves only once that owner CO is approved, an owner CO
with an approved sub CO under it cannot be rejected or voided (void the sub CO
first), the allowance line must be an allowance on the same job, and a plain
purchase-order edit cannot drop or reprice the lines a sub CO added (409
`commitment_co_line`). A sub CO on a fully billed commitment is still refused
(409 `commitment_not_open`). The budget key widens to include
`source` so a change row sits beside an estimate-locked one. A **Change
orders** tab (construction only, after Buyout) holds the log, the line form
with live cost and sell per cost type, and Submit / Approve / Reject / Void /
Promote / Make sub order / PDF; the Contract tab's Changes tile goes live, its
terms gain **Markup on change orders**, and the schedule of values shows
change-order lines read-only with each allowance's used and remaining. An
owner CO / PCO prints as a document showing the price per line and cost type
(`GET /api/change-orders/{id}/pdf`; cost and markup stay in the app). Progress
billing against the
revised schedule (#555) and the change-order log report (#556) build on this;
a Business or Nonprofit company sees none of it. See
[docs/contractor-mode.md](docs/contractor-mode.md).

**Progress billing and retainage** (#555, @ContractorKeith). A construction job
now bills its owner from the schedule of values with a **pay application**:
each SOV line carries previous, this period, materials presently stored,
completed-to-date, percent complete, balance to finish and retainage, and the
application totals the way the owner's payment application reads — completed and stored
to date, retainage to date, total earned less retainage, less previous
payment applications, the current payment due, and the balance to finish. A new
application pre-fills every SOV line (change-order, allowance and contingency
lines bill like work); only one may be open per job (409). **Approve** creates
the invoice for the job's customer — one line per SOV line billed this period
(this period plus the change in stored materials, so stored is billed when
stored and reversed when it is installed) — and posts a retainage journal: DR
A/R net of retainage, DR **Retainage Receivable** (1150) for retainage held
this period, CR 1150 for any retainage released, CR income per line, CR sales
tax (charged on the billed work at the application's tax rate, defaulted from
the job's accepted estimate). A dropped retainage percent makes the retainage
this period negative and the 1150 leg a credit, and the entry still balances.
The invoice carries `retainage_held`, `retainage_released` and its
`pay_application_id`, and its balance due is the net of retainage. **Owner
deposits** (`POST /api/jobs/{id}/deposits`) hold money on **Customer Deposits**
(2210); a pay application's *deposit applied* draws one down as a payment to
2210 on approve. **Void** reverses the invoice (and 1150), restores an applied
deposit, and leaves later applications' figures correct (they read history
live). On the **sub** side, a commitment's schedule drives a **Sub pay app**
(the existing partial convert) and **Release retainage** writes a bill DR
**Retainage Payable** (2050) / CR A/P, payable through Pay Bills; 422 over what
is held, and voiding it restores the figure. Lien waivers ride on both sides:
an application warns about sub bills still missing a waiver for the period. The
first pay application locks the contract sum and contingency (409
`contract_sum_locked` / `contingency_locked` until it is voided). The
schedule can no longer be rebuilt once billed (409 `sov_has_billings`), a line
cannot shrink below what it has billed (422), and an owner change order whose
SOV line has been billed cannot be voided (409 `co_billed`). A **Pay apps** tab
(construction only, after Change orders) holds the application grid, the totals
block, the deposits block and Save / Submit / Approve / Void / PDF
(`GET /api/pay-applications/{id}/pdf` prints the pay application and its
line detail); the invoice view and PDF show the retainage lines. The
WIP schedule, cost-to-complete, the change-order log, the buyout report and job
cost by vendor (#556) build on this; a Business or Nonprofit company sees none
of it. Retainage to date is net of releases, so the application, its invoice and
account 1150 agree after a release, and it cannot go below zero (422): dropping
the retainage percent and releasing on the same application is refused when the
release is more than what is held. An invoice made from a pay application only
takes note edits (409 otherwise) and is voided with the application, not from
the invoice screen (409 `invoice_belongs_to_pay_application`); only the latest
approved application can be voided (409 `later_application`). Sales tax is on
by default with a per-application *Charge tax* switch, taxes at the estimate's
rate to six decimals (8.875% stays 8.875%), shows on the application so its
current due matches the invoice, and is saved on edit. Stored materials move
into the work on a later application, and an application that only moves stored
material is approved with no invoice. The PDF is titled "Application for
Payment" with a "Line detail" sheet and prints the contract sums as of approval.
Each payment can carry conditional or unconditional, progress or final lien
waivers for the part applied to the job (`POST /api/lien-waivers`, PDF per
waiver). A deposit payment applied to an application can't be voided from
Payments (409), and a negative this-period or stored that would take completed
to date below zero is refused (422). See
[docs/contractor-mode.md](docs/contractor-mode.md).

**Construction job reports** (#556, @ContractorKeith). Five reports lead the
Report Center in a Construction group — the three that always existed (Job
Profitability, Job Budget vs Actual, P&L by Job) and then these five, which show
in construction mode only. Each is a plain grid with a JSON route, a PDF and a
CSV like P&L by Job, and takes an `as_of` date (or `start_date`/`end_date` where
a period applies) with optional `job_id`, `customer_id`, `status` and
`include_closed`; closed and not-awarded jobs are left out by default. The **WIP
Schedule** (`/reports/wip-schedule`) lists each job with a contract — contract
sum, approved changes, revised contract, estimated cost and gross profit, cost to
date, percent complete, earned revenue, billed to date, over and under billing,
retainage outstanding, cost to complete and projected gross profit — on the
**cost-to-cost** method: percent complete is cost ÷ estimated cost (capped at
100%), earned is the revised contract times that percent, over billing (billed −
earned) is a liability and under billing (earned − billed) an asset. Every figure
reads **as of the date** — cost and posted revenue to that day, billing and
retainage from the applications approved by then, the revised contract with the
change orders approved by then. Billing reads
from the approved pay applications' completed-to-date when the job has one by the
date, else the posted revenue carrying the job (`billed_basis` says which). The
report **posts nothing** (see the WIP additions below for the adjusting entry
it computes). **Cost to Complete**
(`/reports/cost-to-complete`) is per job and cost code (division › section) —
budget, committed, actual, cost to complete (remaining budget plus open
commitments), projected final, variance and percent — a tree in JSON, flattened
with the code path in PDF/CSV, the totals footing the clamped rows. **Change
Order Log** (`/reports/change-order-log`) lists every change order per job with
the running approved total (as of the date) and the contract it builds, the
pending total and counts by status. **Buyout Report** (`/reports/buyout`) foots
the per-job buyout across jobs (bid vs bought, variance, committed-remaining,
billed, Unassigned kept), as of the date. **Job Cost by Vendor**
(`/reports/job-cost-by-vendor`) groups posted job cost by the transaction's
vendor (a No vendor bucket for journals and job cost entries) with bills, paid to
date, retainage held outstanding and open A/P; cost is period-filtered, the bill
figures job-to-date and prorated by the job's share of each bill's line amounts
(a split bill splits). Job Profitability and Job Budget vs Actual gained the PDF
and CSV routes they lacked (honoring `customer_id` / `include_inactive`). A
Business or Nonprofit company sees none of these reports. See
[docs/contractor-mode.md](docs/contractor-mode.md).

**Job reports, WIP additions** (#556). The WIP schedule now shows
the **adjusting entry with amounts**, per job and net: under-billings (asset),
over-billings (liability), the revenue offset and any loss provision, balanced,
in the JSON, a second PDF grid, a CSV block and on screen (computed, never
posted). A **cost-to-complete forecast** per job, section and cost type
(`job_cost_to_complete`, migration `b4d6f8a0c2e3`; `GET`/`PUT
/api/jobs/{id}/cost-to-complete-forecast`; report `cost-to-complete-forecast`
with PDF and CSV) defaults to budget − actual floored at zero, and the WIP
schedule's estimated cost is now actual + cost to complete, so a job past budget
with work left reads under 100% instead of 100%. A **projected loss** is booked in
full when projected cost passes the contract: the provision is loss × (1 −
percent complete), added to the entry. A **commitment status** report
(`commitment-status`, PDF and CSV) lists each PO and subcontract with committed,
billed, retainage held and remaining, totals per job, read as of the date
(sub change orders approved later are left out; a closed commitment is open on
a date only if a bill against it is dated after that date). A job with no budget
and no forecast earns nothing: it is listed with a warning and left out of the
totals and the adjusting entry until its cost reaches the contract, when it
reads 100% complete and the loss is recognised once, not twice. The WIP
warnings print under the report on screen, in the PDF and in the CSV.

### v2.29.2 — A register line opens over the register

**A register line opens over the register.** Clicking a line in a bank or
card register used to go to the posting's own address, which drew that
document's whole list first: for a journal entry, every journal entry in the
company, which took minutes on a file with years of imported history. Closing
it then left you on Journal Entries instead of the register. The line's
posting now opens over the register, with nothing else loaded, and Close
comes back to the register where you were; voiding or saving it there brings
you back to the register too. Opening a document by its address
(a bookmark, a report's drill-down) is unchanged; Ctrl-click still opens it
in a new tab.

### v2.29.1 — Profit & Loss Detail, Bill Quick Entry, and pre-printed checks

**Profit & Loss Detail** (#477). A new report on the Report Center with every
transaction under each income, cost of goods and expense account for the
period, in the P&L's order and QuickBooks Desktop's columns (Type, Date, Num,
Name, Memo, Split, Amount, Balance). Each account has a running balance and a
total, sub-accounts sit beneath their parents with a total per family, and
Total Income, Total Cost of Goods Sold, Gross Profit, Total Expenses, Other
Income / Other Expense (when there are any) and Net Income are the Profit &
Loss's for the same dates. It narrows to one class or one job, sorts by
number or name and can leave the adjusting entries out; a line's Type opens
its document. Saves as PDF (landscape) and CSV, and as a saved report; the
CSV's Split column reads -SPLIT- in a spreadsheet as on the screen.

**The Profit & Loss's totals open the transactions behind them** (#479).
Total Income, Total Expenses, Gross Profit, Other Income / Other Expense, Net
Income and each sub-account family's "Total …" are links on the Profit &
Loss and on one class's P&L, and so are the Total column's subtotals on P&L
by Class and P&L by Job (when no columns are left out) and each job's
subtotals on P&L by Job. They open the drill-down for every account behind
the total, on the statement's dates, class, job and adjusting-entries
choice: each line with its account, costs counting against Gross Profit and
Net Income, and a running total that ends on the statement's figure. The
drill-down's address takes `section=` or `family=` in place of
`account_id`, and saves, prints and exports the same way.

**The Profit & Loss by month or quarter** (#478). A Columns choice on the
Profit & Loss (Total only, Month, Quarter) puts one column per month, or per
quarter of the fiscal year, across the period with a Total column, on the
P&L by Class grid: the Account column stays put while the months scroll,
Go to / ‹ Prev / Next › and the arrow keys move through them. Each column is
the Profit & Loss for its own dates and the Total column the P&L for the
whole period; sub-account families and their totals show in every column.
An amount opens that account's lines for that month, a subtotal or family
total the lines behind it. The choice rides on the address and a saved
report; the PDF prints the grid landscape and the CSV is the grid (a
sub-account indented beneath its parent) or one row per account and month. The
prior-year comparison is off while the columns are on. Switching to Month or
Quarter widens the dialog with the sidebar kept beneath it, so the title, the
Dates control and the account names stay in reach. A period too long for 60
columns is refused with a sentence that suggests quarters only to a request by
month.

**The Profit & Loss CSV carries the sub-account families** (#489). The
export was flat, one row per account by its full path, so a spreadsheet lost
the grouping the screen shows. It now prints the screen's tree: the parent's
row, its sub-accounts beneath it (the name indented two spaces a level, still
the full path), "Direct postings to …" and the family's "Total …", with the
prior-year columns when the comparison is on, so the file adds up the way
the screen does. The columns are where they were (Section, Account number,
Account name, then the figures). One class's P&L exports the same way; P&L by
Class and P&L by Job have no families on the screen and stay as they were.

**Bill Quick Entry** (#487). A stack of vendor bills can be keyed one after
another, as paper invoices can on Quick Entry: Vendors & Payables → Bill Quick
Entry, the top bar's Bill Entry, or Quick Entry on the Bills page. Pick the
vendor (or add one; its terms and default account follow), the date and the
vendor's bill number, then each line's account, words and amount, with no
quantity or rate. Save & Next (or Ctrl+Enter) saves the bill, lists it in this
batch's log under the form with a running count and total, and starts the
next bill with the vendor, date and terms kept and the focus back on the
vendor. A line's Account can add a new account and its Item a new item, as on
Enter Bill; the item's "Track quantity on hand (stock)" box shows only for a
product or material, not a service or labor item. A read-only or accountant
sign-in is not offered the page.

**A new account from the bill line that needs it** (#485). The Account cell on
an Enter Bill line has an Add button beside the picker, as the bank register's
category picker has had since 2.27.0. It opens a small panel for the account's
name, its type (Expense or Cost of Goods Sold), an optional parent account and
an optional number; Save adds it to the chart, picks it on that line and
offers it on the others, and the bill stays as it was. The same Add is on
vendor credit lines, on each line when a purchase order is turned into a bill,
and beside the expense's account. Control accounts (Cost of Goods Sold 5000,
Payroll Tax Expense and the others the software posts to by number) are never
offered as a parent. Cancel or Escape closes the panel, and the keyboard goes
back to the picker either way. A read-only or accountant sign-in is not
offered it. Items keep their own quick add, which records an item in a cost
of goods account.

**A new account from the bank-feed review and the Bank Rule form** (#492). The
"Pick a category" picker on a To review line and the Bank Rule form's Category
Account have the same Add button. On a review line the new account is picked
and kept on the line, as a category you choose is, and every other line can
choose it too; on the rule form it becomes the rule's category. Reviewing a
feed with a new kind of expense no longer means leaving the review for the
Chart of Accounts.

**Invoice Quick Entry can add a customer** (#484). Its customer picker has the
New Invoice form's "+ New Customer": type a name the books don't have and the
quick add opens with it filled in, Save adds the customer and picks it, and the
date, terms, PO number and lines you already typed stay as they were. The
focus goes back to the customer picker. Before, the only way was the top bar's
New Customer, which cleared the half-entered screen and left nobody picked.
Read-only and accountant sign-ins are not offered it.

**A payee from the bank feed reaches the vendor list** (#491). Adding a line
from To review (Add, or Add all categorised) posted a bank entry that carried
the payee as text only: no vendor was made or found, and the "Add X as a
vendor?" offer the register's quick row and + Entry form make never came, so
after adding "NT Suites" from the feed the vendor list was empty. Now the entry
names the vendor whose name is the payee (capitals and surrounding spaces
ignored), and a money-out payee no vendor has gets the register's toast — one
toast for all of them after Add all — which makes the vendor and names it on
the entry. The entry stores its vendor (`transactions.vendor_id`, migration
`d7e8f9a0b1c2`), so the vendor's page lists its bank and card entries under
Payments beside its bill payments, its paid this year and all time count them,
and its payments CSV has them as "Bank entry" rows. A transfer names no
vendor, and a line added as a transfer (or with no payee) is not offered as
one.

**A bank-feed rule from the vendor form** (#493). A bank rule could be made
from the feed or on the Bank Rules page, but not from the vendor, and the rule
form had no field for the vendor its model already carried; the rules engine
matched on the account only. The vendor form now has "Bank feed: lines from
this payee post to the default account": ticked, it makes the vendor's bank
rule (its name as the pattern, Contains, any case, the default expense or COGS
account as the category) or updates the one it has; unticked, it turns it off.
A rule that names a vendor also matches the vendor's own name, and a line it
categorises is added for that vendor. The Bank Rule form has a Vendor field,
and the Bank Rules list names each rule's account and vendor (it showed the
account's id).

**Journal entries and deposits open for editing from the register** (#388, @ContractorKeith).
The bank-entry edit shipped in 2.27.0 left two register rows still opening
only their own view: a hand-entered journal entry and a deposit. Now each
has **Edit** too. A journal entry opens the journal form filled in, and
Save rewrites it in place (`GET` and `PUT /api/journal/{id}`) — the same
journal entry, so its attachments, statement match and audit trail stay
with it, its lines replaced the way a bill's are on edit (each old line a
DELETE in the audit log, each new one an INSERT). A deposit opens the
deposit form with its date, slip reference and the payments it took, plus
any still waiting; Save reposts it through the posting helpers (`PUT
/api/deposits/{id}`), moving the payments it no longer takes back onto the
Make Deposits list and stamping the new ones with it, the register, the GL
and the Undeposited Funds balance tying.

Both follow the rules the bank-entry edit set. An entry a completed
reconciliation holds keeps its amount and date — a change is refused with
the same sentence ("…so its amount and date cannot be changed, just as it
cannot be voided. Correct the difference with a new entry.") — while its
memo, reference, class and job can still be corrected. For a journal entry,
a change that moves an amount to a different account in a reconciled period
warns first, with **Change it anyway** in the form, and the audit log
records that the edit moved past that reconciliation. A line whose account
and amount did not change keeps its cleared mark; one that changed loses
it. A void entry is not edited, and only a hand-entered journal entry opens
this way (an imported one keeps to its own correction path).

A deposit imported from IIF or a QuickBooks report, posted with its own
splits to income or other accounts (with their classes and memos), keeps
every line when its date or reference is fixed; changing the payments it
takes is refused with a reason, since reposting it as bank / Undeposited
Funds would take its income off the books. A journal entry edited from a
company with no line classes or cost codes keeps each line's own class and
cost code (the form sends them only where it shows a picker for them). A
deposit whose new total takes the cleared mark off its bank line returns the
same note a journal entry's edit does.

**Pre-printed check stock** (#440, @ContractorKeith, from @KWBsupport's note in discussion
#354). Check stock that already carries "Pay to the order of", the memo and
signature lines and the amount box no longer gets SlowBooks' own labels and
lines printed on top of it. Settings → Check Printing adds a per-company
choice: plain / voucher stock (the default, unchanged) or pre-printed stock,
which prints only the values — payee, amount, amount in words, date and memo
— in their places. A horizontal and a vertical alignment nudge (−0.5 to +0.5
inches, in 0.01 steps) shift the check portion only, not the stubs, to line
the values up with the pre-printed boxes, and a "Print a test check" button
produces a sample check so the nudge can be set on plain paper held against
the stock. The choice applies to every check print path — a bill payment,
Pay Bills, a register check and an expense paid from a bank account — through
one helper, so none of them drift (`check_stock`, `check_nudge_x_in`,
`check_nudge_y_in`; `GET /api/checks/test-print`).

On pre-printed stock the labels, signature rule, company name and address and
check number are left blank in place rather than taken out, so every value
sits where it does on plain stock and one nudge lines them all up; the test
print uses the form's unsaved stock and nudges.

**Recent sends under Settings → Email (SMTP)** (#447, @ContractorKeith, from discussion #422). A
new user's test email failed with "see the email log for the reason" and there
was no email log anywhere in the screens, though every send has always written
one. Settings → Email (SMTP) now shows a Recent sends list: the last 50 emails,
newest first, with when each went out, who it went to, its subject, what sent
it (invoice, statement, test, collection letter, portal), and whether it sent.
A failure shows the reason in a sentence a person can act on, with the raw SMTP
error underneath; there is a "failed only" filter and a "Show more" for older
rows. The list is the administrator's, like backups and API tokens
(`GET /api/email-log?limit=&offset=&status=`, bounded to 200 a page).

A failed test email now says why itself instead of pointing at a log — the
server rejection ("535 Username and Password not accepted") in the response,
plus a short hint for the mistakes new users actually hit: Gmail and Google
Workspace need an app password, and a server that cannot be reached means the
host, port, or Use TLS setting is wrong. The three "see the email log"
messages (the test email, an emailed invoice, a collection letter) now point
at Recent sends, and the collection-letter one names the customer whose send
failed. Recent sends is an administrator's section, so anyone else is told
"An administrator can see why under Settings → Recent sends." with no link to a
page they cannot open, and a failed invoice email's toast is an error toast
(an action toast can now be one, kept at least the six seconds an error stays).
The failure sentences live in one place on the server; the list shows the
sentence the API returns with each failed row (`failure`).

Every saved secret field on Settings — the SMTP and closing-date passwords,
the payment-provider keys and the ACH account — now says under it "Saved.
Shown as a placeholder; type a new value only to change it." The placeholder
stays eight characters so no password length leaks; the same new user had read
it as a truncated password.

**An optional sound when a transaction posts** (#476, @ContractorKeith, asked for by a
QuickBooks Desktop user). QuickBooks Desktop played a short beep when a
transaction saved, and the toast is easy to miss when you're keying a stack.
Settings → Sounds now has a per-user toggle, "Play a sound when a transaction
posts" — off by default, kept per sign-in so it follows you to another
machine. When it's on, a short original chime plays when a transaction
posts — an invoice, bill, payment, sales receipt, deposit, check or expense,
journal entry, transfer, pay run, credit memo or a register row; a delete, a
void, a copy, a saved setting, an error or a warning stays silent. The sound
is generated in the browser (Web Audio, no asset) and guarded, so a browser or
desktop WebView without it carries on quietly; its audio is started inside a
click or key press so the macOS app's WebView does not leave it muted. Every
signed-in role has the toggle, read-only and accountant included; an API
token has no preferences to set.

**A company that charges no sales tax can stop unticking the Tax box on every
line** (#486). Settings → Invoice Defaults has a new choice, "New lines and
items are taxable". It stays Yes, as before, unless you change it. Set it to
No and every new invoice, estimate, sales receipt, credit memo, recurring
invoice and Quick Entry line starts untaxed, and so does every new item, on
the Items form and in the line's quick add. You can still tick Tax on any
line, an item marked taxable still taxes the line it is picked on, and a
tax-exempt customer is still never charged. Through the API, a line or item
sent without `is_taxable` follows the same setting.

**Three races between two sign-ins on PostgreSQL** (#501). Each was a
read-then-write two people could both pass at once; SQLite, with one writer
at a time, never saw them, and behaves as before.

- **One receipt deposited twice.** Make Deposits locked the payment lines it
  took, but read back the copies it had loaded a moment earlier, so a deposit
  that committed while it waited for the lock went unseen and the payment was
  deposited a second time. The locked read now refreshes them: the second
  deposit is told the payment was deposited a moment ago (409).
- **A write-off without a lock.** Writing off an invoice read it plainly, so a
  payment landing at the same moment was lost: the write-off saved the balance
  it had read, and A/R was off by the payment. The write-off (one invoice, or
  the small-balances batch) now locks the invoice the way a payment does, so
  each waits for the other and reads the balance it left.
- **Duplicate bill numbers.** Enter Bill checked a vendor's invoice number with
  a read, then saved, so two sign-ins could both save the same one. A unique
  index on (vendor, bill number) now refuses the second, with the same 409 the
  check gives, on a new bill and on a renumbered one. The upgrade (migration
  `f2e3d4c5b6a7`) first renames any pair already in the books: the earliest
  bill keeps its number and the next becomes "111 (2)", then "(3)". A purchase
  order turned into a bill whose "BILL-…" number the vendor already has takes
  "BILL-…-2".

**A typed deposit can't exceed Undeposited Funds** (#494, @ContractorKeith). Make Deposits with
no payments ticked took the typed total as given and posted it, so a $5,000
figure went into the bank against a single $100 payment waiting to be
deposited. The ticked-payments path already refused a total that disagreed
with what was waiting; the no-ticket path now caps the typed total at the
Undeposited Funds balance the same way and answers 400 with what is actually
waiting when it is asked for more. The cap is the live Undeposited Funds
balance: after a partial typed deposit ($60 of a $100 payment) only the $40
left can be deposited, where the payment used to count in full and a second
$100 deposit drove Undeposited Funds to -$60. Ticked payments, and a deposit
edited from the register to take more of them, are held to the same live
balance, so a payment an earlier typed deposit took part of can't be
deposited in full on top of it.

**The Payables card nets vendor credits** (#495, @ContractorKeith). The dashboard's Payables
card summed open bill balances by itself, so a $100 bill with a $30 unapplied
vendor credit read $100 against an A/P Aging total of $70. The card now reads
the A/P Aging report's TOTAL row, the same source the report page shows and
the way the Receivables card already reads A/R Aging, so the two can no longer
disagree.

**Emailing an invoice with no recipient is a clean 400** (#496, @ContractorKeith). The Email
Invoice request let the recipient default to nothing, but EmailLog.recipient
is NOT NULL, so a send with no address crashed on its own log row — and the
route's own error handler crashed a second time logging the same empty
address — leaving the operator an unhandled 500. The route now settles the
recipient first (the typed address, else the customer's email on file) and,
with neither, answers 400 asking for one before anything is logged. The
statement and collection-letter sends already skipped a customer with no
email, so they were left as they were. The email preview now shows the same
address the send will use (it showed the typed one, empty, while the send
went to the customer's email on file).

**A reconciliation already open, and the typed statement kept** (#497, @ContractorKeith). Starting a reconciliation while one is already open for the account no longer
quietly throws away the statement date and ending balance you just typed
(#497). The server still answers that only one session can be open at a time,
but the screen now says which statement is open and offers to move it onto the
date and balance you just entered; confirm and it does, cancel and the open
session is reopened unchanged.

**A re-run migration import no longer posts a long-referenced journal twice** (#498, @ContractorKeith). The dedupe key was cut to the
reference column's width while the journal was stored with the full reference,
so the two never matched and a second import booked the entry again. The
import now stores the same cut value the key uses, so a re-import recognises
what it already posted.
Books imported before this fix, which hold the full reference, are recognised
too: the already-imported set is cut to the same width.

**A no-charge invoice no longer leaves an empty journal entry behind** (#499, @ContractorKeith). A
$0.00 invoice saved with the no-charge say-so used to post a journal whose
A/R debit and every line were zero, so the invoice pointed at a transaction
header that held no splits — an entry that balanced only because it was
empty. A $0.00 invoice now posts no journal at all and keeps no transaction;
voiding it still works, and an edit that gives it a real total posts the
journal then. An invoice edited down to $0.00 drops its old header the same
way instead of leaving the husk. Editing the amounts of an invoice the
QuickBooks Online import created still posts it exactly once, and the QBO
import paths that post invoices handle a $0.00 one too.

**A late fee now carries the invoice's job, and voiding the invoice takes the
fee with it** (#500, @ContractorKeith). A late fee posts its own A/R debit on top of the
invoice; it used to carry no job even on a job-costed invoice, so the job's
A/R came up short, and a void reversed only the invoice and left the fee's
A/R debit stranded with nothing to apply it to. The fee's lines and its
journal entry now take the invoice's job the same way the invoice's own
posting and void reversal do, and the invoice void reverses every late-fee
posting for the invoice in the same transaction, so the customer balance,
A/R and the job's A/R all return to zero. A fee already voided in the
journal is not reversed a second time, and each fee line comes off with its
own job and class, so a fee posted before this release (with no job) or
before the invoice's job changed never credits the job's A/R.

**A QuickBooks Desktop ledger import checks each total against its own
section.** An account the report lists as two sections no longer trips the
cut-short check: each "Total" row is measured against its own section's lines
(sub-accounts included) rather than every line posted to that account path.

**Enter can move between fields, and the decimal point can place itself** (#480).
Two QuickBooks Desktop data-entry preferences, under Settings → My Preferences,
each person's own and both off unless they are turned on:

- *Enter key moves between fields*: Enter goes to the next field, and only
  Enter in the last field, or on Save, saves. The register's new-entry row
  works the same way: Enter walks Date, Payee, Memo, Ref, Category and the two
  amounts, and posts from the last amount. A type-ahead picker keeps Enter
  only while its list is open, to take the highlighted name; closed, with a
  name chosen or empty, it moves on, so Enter walks a bill's or an invoice's
  lines past their Item and Account pickers. A memo box keeps its new line.
  Off, Enter saves a form and posts the register row from any of its fields,
  as before.
- *Automatically place the decimal point*: 12345 typed in an amount is
  $123.45, and 5 is $0.05. A decimal point you type yourself is kept, and an
  amount already on a saved document is never divided. It covers the amounts
  on every transaction form, Bill Quick Entry and the register row.

My Preferences sits above the company settings and saves each box as it
changes. Every sign-in sets its own, read-only and accountant sign-ins
included; an API token sets none.

**Three QuickBooks Desktop warnings** (#481), available under Settings →
Transaction Warnings for the whole company, each off by default: turned on,
each asks before a save and is answered "save it anyway" when the entry is
right:

- *A date far from today.* A transaction dated more than 90 days in the past
  or 30 days in the future (both numbers yours to change) asks before it saves,
  on every transaction form, Bill Quick Entry and the register's new-entry
  row. A register entry dated 2028-06-30 used to post without a word. January, with the books still
  in last year, is when it catches most. The closing date keeps its own lock.
- *A duplicate check number.* A check, register payment or bill payment whose
  number is already used on that bank account asks: keep the number, or go
  back and edit it. Two entries numbered 5001 used to post silently. The
  number is looked up across register entries, expenses and bill payments on
  the same account; a deposit's number, a void's and anything but digits
  ("ACH", "DEBIT", "rcpt 1187") don't count. Through the API, with the
  warning on, it is a 409 (`duplicate_check_number`) that the request sent
  again with `allow_duplicate_check_number=true` passes.
- *Editing a transaction.* Saving changes to a transaction already saved asks
  first, a journal entry or deposit opened from the register included (a void
  and a delete already asked).

All three are off after the update, in new and existing books alike, so
nothing asks until an administrator ticks one under Settings → Transaction
Warnings (and changes the number of days, if 90 and 30 don't suit) and
Saves.

**An open report redraws after a change, and has a Refresh button** (#482).
With the Profit & Loss open, a $1,000 journal entry left it at the old total
until you went away and came Back. Now an open report runs again by itself
after a change to the books made in this window, in another window or tab of
the same books, or when you come back to the window after a while away. The
figures change in place: the report keeps its scroll position, the keyboard
stays where it was, and a note beside the buttons says when it last ran. Every
report also has a Refresh button beside Close.

Running reports again by itself is a personal preference, "Refresh reports
automatically", under Settings → My Preferences. It is on unless you turn it
off; with it off, the report changes only when you press Refresh. The
Financial Statements Pack, which only opens its PDF, is made again only when
you change its dates or press Refresh, never on coming back to the window.

Two schema changes, run in every company file one after the other:
`transactions.vendor_id` (`d7e8f9a0b1c2`) and one bill per vendor invoice
number (`f2e3d4c5b6a7`), which renames a duplicate already in the books to
"111 (2)"; the head is `f2e3d4c5b6a7`. 641 API operations.
### v2.29.0 — A mid-year payroll switch, the fiscal year, and reports by item

**A company whose fiscal year does not start in January can say so** (#444, @ContractorKeith).
Settings → Company Information has a "First month of fiscal year" choice. Set
it to July or October and the reports' new This / Last Fiscal Year presets and
their default period, the dashboard's profit card and nonprofit mode's year to
date all run from that month instead of January 1. A January start is the
calendar year and nothing changes. Payroll forms (W-2, 941) stay on the
calendar year, as the law requires.

Every report screen opens on the fiscal year to date: the Profit & Loss,
Balance Sheet, Trial Balance, General Ledger, Income by Customer, the cash
flow statement and the rest, the Classes page and the dashboard's "Full P&L"
link with them. Custom starts on the fiscal year's first day, and a Balance
Sheet line's drill-down on the first day of its date's fiscal year. New
Previous / Next period buttons beside the period step by the period shown:
a fiscal year on a fiscal preset (This Fiscal Year back one is Last Fiscal
Year), a month or a quarter on those, and a Custom range by its own length.
The Schedule C and the 1099 Summary stay on the calendar year. The Possible
Duplicates report, asked with no dates, opens on the fiscal year to date too.

The Balance Sheet's Net Income line is still every period's to date: the app
has never posted a year-end close into retained earnings, and this release
does not add one.

**Pulling past customers by service address and last job date** (#436,
@ContractorKeith), the thing a trade asked for as what would move it off
QuickBooks — a ready-made mail list built from what is already in the books,
nothing re-entered. A **Past Customers** view, on the Customers page and in
the Report Center, puts one row per customer with their name, contact, the
service address (the job's `site_address`, else the ship-to, else the
bill-to), the first and last job dates, the job count, lifetime sales (net of credit
memos; a write-off is not a sale given back), and the last job's type and
name. A site address typed on one line ("123 Main St, Austin, TX 78701")
splits into its street, city, state and ZIP like a multi-line one, a ZIP+4
is kept whole, and a third street line goes into Address 2 rather than
being dropped. Filter by last job date, city or zip, state, job type,
customer type, lifetime sales, and active or inactive; a customer whose
notes say "do not contact" ("don't contact", "do-not-contact", "do not
mail", DNC) is marked and left out of the export, and "No contact person on
site" is not read as one. Export a mail-merge **CSV** (address parts in
their own columns, the usual formula guard and BOM) or a **labels PDF** on
Avery 5160 (30 up) with the service address, where a full five-line label
(company, name, two street lines, city/state/ZIP) prints its last line
inside the label. A row opens the customer's page, and the view carries its
filter in the address so it can be bookmarked and saved as a report. The
figures are summed per customer in the database, so a very large customer
list does not run past SQLite's query parameter limit.

**Sales by Item and Purchases by Item** (#435, @ContractorKeith). Two reports
QuickBooks users look for and did not find: Sales by Item, one row per item
for a period with quantity, amount, average price and — for an item whose
stock is tracked — COGS, gross margin and margin % from the item's own
inventory movements, built from posted invoices and sales receipts less credit
memos with voids left out; and Purchases by Item, the same shape from bills
less vendor credits with an average cost (expense lines carry no item, so
purchases are bills and vendor credits only). A line without an item is one
"No item" row so the sales total ties to the P&L's income for the same
accounts. Both narrow by customer or vendor, class and job (a line's own class
or job wins, else the header's), open the documents behind a row, and save as
PDF, CSV and a saved report.

Sales by Item counts only the lines that post to an income account, the
item's own or the default income account, so an item pointed at a liability
(a deposit held, say) is not a sale and the total ties to the P&L's income
from sales; a write-off credit memo, which posts to bad debt, is not a
return. COGS follows an edited invoice: sell 5 and edit it to 3 and the
COGS is the cost of 3, the P&L's figure. A credit memo's return puts stock
back without a COGS entry, so it leaves the COGS column alone as it leaves
the P&L's. Foreign-currency lines count at their invoice's rate, rounded per
line as the invoice's journal is. Both reports open on the fiscal year to
date, and an item's lines open under its name as it is ("Nuts & Bolts").

**Items: quick-add from any line, and an item code** (#445, @ContractorKeith).
An item can be added from the line being typed. The item picker on
an invoice, estimate, sales receipt, credit memo, recurring invoice,
purchase order, vendor credit, bill or Quick Entry line offers **+ Add
item**, which opens a small form in the line: name, code, type, and on a
sale a rate and an income account that follows the type (4000 to 4300 in
the seeded chart). On a bill, purchase order or vendor credit it asks
instead for what the item costs and the cost of goods account it is
recorded in (5000 to 5300 by type; only cost of goods accounts are
offered, since an item bought for a job or resale is never an operating
expense), and whether a product or material is
stock (the box and its label on one line inside the panel, however narrow
the cell), so the new item posts that line where it was asked to and a stock
item is received into Inventory. Save creates the item and picks it on
that line, filled in as a pick would be, and nothing else on the document
changes; a name typed in the picker before taking **+ Add item** comes
along. The form opens only when **+ Add item** is chosen (arrowed to and
taken, or clicked): Enter or Tab on a name that matches no item opens
nothing, and Tab goes on to the next cell. Cancel, Escape and Save put the
focus back on the line's item picker, Save with the new item in it. A
read-only or accountant sign-in is not offered **+ Add item**, since the
server would refuse the save. A picker value that
is not an item (`--`, `+ Add item`) saves as no item. Items also take an
optional code (`items.code`, migration `c4e5d6f7a8b9`), unique when set
without regard to capitals (409 "Item code X is already used by ..."),
shown before the name in every line picker so typing either finds it, on
the Items page with a search box over name and code, in
`GET /api/items?q=` (a typed `%` or `_` is that character, not a
wildcard), and as a Code column in the items CSV export and
import (a code already used is left off that row, with a note). The IIF
export is unchanged: QuickBooks 2003's `!INVITEM` header has no field for
a code.

**A processed pay run can be voided** (#432, @ContractorKeith). `PayRunStatus.VOID` and the
refusal to process a void run were already there, but nothing set the status:
there was no route and no button. Void now reverses the payroll journal entry
the way every other void does — a dated reversing entry, both staying in the
register — reverses the burden Job Cost Entry when the run wrote one, backs the
run's amounts out of each employee's YTD and out of `BenefitYTD` (the stub
snapshots stay, as the rebuild expects), and puts the time entries the run paid
back to approved-unpaid so the next run can take them. The stubs read VOID, and
a void stub's PDF says so the way a void deposit slip does. A run whose pay date
is in a closed period is refused; a run whose NACHA file was already made is
voided only after a second look: the void asks first, naming the file's date
and total, because the bank may already have it and the void does not stop the
money.

A run's posting is reversed once. The Journal page no longer voids a payroll
entry (it says to void the pay run instead), and voiding a run whose entry was
already reversed there — a company file from before this may hold one — is
refused and names that reversal, so wages, liabilities and cash never come
off twice. A run whose posting has a line in a
completed reconciliation (net pay that cleared the bank) is refused with the
account and statement date, so a reconciled balance never moves; otherwise the
void gives its matched bank-feed lines back to review and un-clears its bank
lines, as every other void does. Besides the NACHA file, two more things ask
first: liabilities the run accrued that have had payments out of them since
the pay date (a 941 deposit out of 2310 Federal Withholding, a benefit
remittance), since the void would leave what was paid as a balance the agency
owes back; and a Form 941 for the run's quarter, or W-2s for its employees, a
W-3 or a 940 for its year, generated after the run posted, since the run drops
off them (file a 941-X or W-2c if they were filed). The page lists the reasons
and voids only on OK; `POST /api/payroll/{id}/void` answers 409 with the
warnings and changes nothing until `?confirm=true`. A loan's balance goes back
to the enrollment the run deducted from — the stub records which one — so with
an ended loan and a new one on the same code, the new one gets it back.

**A mid-year switch carries the year's payroll over** (#433, @ContractorKeith). Year-to-date
pay was summed from SlowBooks' own stubs only, so a company that switched in
May had every W-2, 941 and wage-base cutoff (Social Security, FUTA, SUTA)
wrong for the rest of the year. Each employee now has an opening balance per
year, entered quarter by quarter the way QuickBooks takes year-to-date
adjustments, through the day before the first SlowBooks pay run: gross,
federal withholding, Social Security, Medicare and FUTA wages and tax (both
sides), deductions, garnishments and net for each quarter; per state and
quarter the state wages, withholding, SUTA wages and tax and other state
taxes; benefit amounts by code for the year. Enter it on the employee's page
(Opening YTD, where each quarter's state table fits the dialog instead of
running past its edge) or import it for everyone from Payroll → Import opening
balances, using the template there (a Quarter column, one row per employee
per quarter, a further state on a row with only the state columns); the
import's Apply button appears only after a Preview says what there is to
write.

- **Each quarter's 941 carries only that quarter.** The old system filed the
  941 for every quarter it finished, so a May switch's Q1 941 is exactly the
  Q1 figures, and the Q2 941 is April and May plus SlowBooks' June runs. The
  tax liability schedule carries the same figures, so its 941 line agrees
  with line 12, and names the old payroll's share (`prior_system`) apart
  from what is left to deposit (`due`).
- **The wage bases come from the wage fields.** The paycheck's Social
  Security cap, the Additional Medicare threshold, the FUTA $7,000 and each
  state's SUTA base start from the old system's own taxable wages, not its
  gross, and the 941, 940 and W-2 measure the same way, so the runs and the
  forms agree. The SUTA base is a state's own: wages paid in another state
  do not fill it, and the state SUI report counts a stub in the state it was
  worked in.
- **Every form reads it.** The 941 by quarter, the 940 (the FUTA base is not
  handed out again), the W-2 and W-3 (every box, 3 and 5 from the taxable
  wages, 16 and 17 from the state rows), the state SUI report for each
  quarter, the employee's YTD and the stub's YTD.
- **Locked once a pay run in the year is processed:** a change or a delete
  is then a correction with a reason, kept in the audit trail, and the as-of
  date stays before that run.
- **A draft run figured from the old figures says so.** Changing or deleting
  an opening marks the employee's draft runs for the year; processing one
  asks first, and offers to discard it instead.
- **The Social Security wage base is the year's own.** A 2025 opening,
  paycheck, 941 and W-2 are measured against 2025's $176,100, not 2026's
  $184,500 (2023 through 2026 are known). A year SlowBooks has no base for
  is measured against the nearest one, and the opening and the pay run say
  so rather than refusing.

It is not a pay run and not a journal entry: the old system booked that
payroll and the opening balance sheet carries what it still owed, so benefit
remittances, the pay-run list, direct-deposit files and the payroll journal
never see it. A reader for QuickBooks Desktop's Payroll Summary report waits
for a real export to build against.

**Discard draft.** A draft pay run can now be discarded, from the Payroll
list or the run's view (`DELETE /api/payroll/{id}`, admin only like the rest
of payroll). Its stubs go, and so does everything creating it changed: the
benefit year-to-date its stubs added (a row only it made is removed), the
loan balances it paid down, the time entries it took, which the next run can
pay. A later draft figured while it counted toward the year-to-date is
flagged, as an opening change flags one. A processed run is never discarded.

**Paychecks count their taxable wages toward the caps.** Each stub counted
its gross toward the Social Security base, the Additional Medicare
threshold, FUTA and SUTA, so an employee with a Section 125 plan reached
them early and the next check was short-taxed. A stub now counts what it
was taxed on, gross less Section 125 and HSA (a 401(k) still counts), the
same way the openings do, and the 941, 940 and state SUI report measure the
same way. The W-2 follows each tax's treatment too: box 1 and 16 drop the
pre-tax amounts that reduce income tax, boxes 3 and 5 those that reduce
FICA (they were gross).

**A W-2 line per state.** Boxes 15 to 17 were one total under the
employee's work state. They are now one line per state the employee had
wages or state withholding in (stubs by the state worked in, the opening's
state rows by theirs), two to a form; a third state prints on an additional
W-2 that carries only the state lines, as the IRS instructions say. The
W-3's boxes 16 and 17 still total every line. Form history keeps every
earlier record: a one-state W-2 has the shape (and hash) it always had, and
Check re-figures a form generated before this release the way it was
figured then, so it still matches when the pay runs behind it have not
changed, and says when today's figures differ.

**API tokens: never an administrator, a backups permission, and revoking
that sticks** (#434, #443, @ContractorKeith). The API tokens from 2.11.1
already give a program a role and a key (`Authorization: Bearer sbp_…`): a
name, a prefix to match it by, the last time it was used, revoke, a SHA-256
at rest, and audit rows in the token's name. Now:

- A new token can no longer be made with the admin role: bookkeeper,
  accountant or read-only. Settings, users, tokens and restoring a backup
  stay with a signed-in administrator.
- **Can make backups**, a box an administrator ticks on a token (when making
  it, or later in the token list, which shows it): the token may make, list
  and download this company's backups on top of its role, so an import
  tool's safety net works without an admin token. The download is in the
  audit log too, as the token.
- No token restores a backup, whatever its role or permission. Restoring
  replaces the whole company; an administrator does it signed in.
- Revoking is final. Switching a revoked token back on is refused (the
  Reactivate button is gone); make a new token instead. A request with a
  revoked token is answered with a sentence naming the token and where to
  get a new one, not "Not authenticated", which sent an unattended client's
  operator to the sign-in page. A secret that matches nothing is still
  refused without a word.
- An admin token made before 2.29.0 keeps working, except that it cannot
  restore a backup and stays revoked once revoked. A tool that restored with
  one (resetting the books between runs) takes its backups with a token
  allowed them and leaves the restore to an administrator. See
  [docs/server-edition.md](docs/server-edition.md#api-tokens-programs-not-people)
  for what a token can and cannot do.

**Mercury bank feed** (PR #356, @yapishu). Connect a Mercury account with a
read-only API token (Banking → Bank Feed (Mercury)), map each Mercury account
to a bank account, and **Sync Mercury** brings posted deposits and withdrawals
into the account's *To review* list, deduplicated by Mercury's transaction id
and matched like any other feed. Optional signed balance webhooks keep the
displayed balances current. The token and the webhook secret are encrypted at
rest; connecting, disconnecting, mapping and webhook settings are an
administrator's; disconnecting keeps imported transactions. A bookkeeper's
card, connected or not, says an administrator does those, as SimpleFIN's does.
SlowBooks Pro is not affiliated with Mercury; see `docs/setup-mercury.md`.

**A Recent dropdown instead of the Open list** (#462). Since 2.24.0 every
screen opened added a line with an × at the top of the sidebar, up to
twelve, pushing the menu down. It is one line now, "Recent: <the screen
showing> ▾", a button that opens the last seven screens, most recent first,
the one showing marked, each a link back with its report period, register
account or document title as before; a screen opened again moves to the
top rather than listing twice, and Clear at the foot empties the list. The
button says whether it is open to a screen reader, the arrow keys, Home and
End move through the list, Esc closes it and returns to the button, and Tab
moves on. The list is still kept for the session, per sign-in and company,
and survives a reload; it fits a 320 px window in both themes.

**Hidden menu items stay hidden** (#457, reported by tithetaker). Settings →
Sidebar dropped every item already hidden from its list, so it could not be
shown again, and the next Save wrote only the items on the page, which
brought the first batch back. The list now always has every item the
company can hide, and a box now means "show": everything is ticked to start
with, untick an item to hide it, tick it again to bring it back, one at a
time or in batches. An item hidden for another reason (a nonprofit page on a
business company, an administrator's page for another role) keeps the choice
made for it, and a nonprofit page unticked on a nonprofit company no longer
comes back on the next reload. The stored setting is
unchanged (`hidden_menu` lists the hidden items), so a list saved by an
earlier version keeps working. A toast no longer takes the click meant for
what is under it: "Settings saved" sat on Save Settings for its few seconds,
and a second save in that time saved nothing.

**Chart import preview: the detail type and parent each row will get**
(#461). The dry run of a chart CSV showed each row's base type only
(`4960 Rebates Earned · income`) though the import creates it as Other
Income, and the same for Fixed Asset and Long Term Liability; the parent a
row would be linked under was not shown, and the change notes sat under a
column titled "Detail". Each preview row now shows the detail type it will
be written with (the file's, the parent's for a sub-account, the number and
name rule for an account given none, the chart's own for a control account)
and the parent's number and name, in their own "Detail type" and "Parent"
columns; the notes column is titled "Notes". The preview and the import read
the same plan, so what the preview shows is what the import writes. An
account the file retypes is written with the detail type the preview shows
(a "Truck Loan" moved to liability is a Long Term Liability, and so are its
sub-accounts), an account the file marks as a bank shows Bank, the import's
answer reads every row back from the chart, and a replace shows a kept
account's parent under the name the file gives it. A sub-account the file
lists unchanged keeps its own detail type; when the Balance Sheet prints it
in its parent's group (2.28.0, display only) its row says so.

**A bookkeeper can sync SimpleFIN again.** Since 2.26.0 saving the SimpleFIN
mapping is an administrator's, but Sync Now and Fetch older history saved the
mapping first for every role, so a bookkeeper's sync stopped at "Admin role
required". A bookkeeper now sees the mapping and the Reverse signs boxes
locked, with a sentence saying an administrator chooses them, and Sync uses
the saved mapping. Connect and Disconnect, also an administrator's, are no
longer offered to other roles.

**The register tells a voided payment from an unrelated posting** (#448,
@ContractorKeith). The bank register marks a posting void when a `<type>_void` reversal points
at it. It did that by matching the reversal's `source_id` against the
transaction id, which is right only for reversals that store the voided
transaction's id (an expense, a journal entry, a transfer). A payment's and
a bill payment's reversal stores the document's id instead, whose posting is
a different transaction, so a customer payment received straight to the bank
and then voided still showed live, while an unrelated posting whose
transaction id happened to equal the document id was marked void. One module
now owns which of a void's two conventions applies (`app/services/voids.py`),
the register and reclassify route through it, and a test keeps every void
type classified.

**Reclassify updates the stored account balances** (#490). Reclassify
moved a line to its new account and left the running total the Chart of
Accounts shows on the old one, so the Balance column, the accounts CSV
export and the AI tools' totals kept the amount on the account the line
had left while the P&L and General Ledger, which read the lines, showed
it where it went. The move now carries each line's amount off the account
it leaves and onto the one it lands on, in each account's own direction,
and moving the lines back restores both. Books already touched are
repaired on upgrade: the stored balances are recomputed from the ledger
once at start, and an administrator can run the same repair any time
(`POST /api/accounts/rebuild-balances` answers with the accounts it
corrected, none when the books agree).

**A bank entry's row says what its link opens.** In the register, a bank
entry (posted with + Entry, the quick-entry row or Add from the bank feed)
showed its memo as a link to `#/journal/…`, which read as "this is a
journal entry", the kind that cannot be edited, when Edit on the same row
is where it changes. The memo is now words, with a small Posting link
beside it that says what it is (the journal posting behind this bank
entry; use Edit to change it), and the posting's own page says "Posted
from the bank register of <account>; edit it there" with the account
linked. A void bank entry keeps the plain link. `GET /api/journal/{id}`
carries `register_account_id` and `register_account_name` for a bank
entry, empty for everything else.

**The IIF export guards the contact fields too.** The CUST and VEND rows'
phone, mobile or fax, email, terms and tax id went out as typed, so a
vendor whose email was `=HYPERLINK(...)` would run in Excel, the documented
way to fix an IIF file before import (noted on #410). A value starting with
`=` or `@` now takes a leading apostrophe; one starting with `+` or `-` does
not, because QuickBooks Desktop keeps the apostrophe, so an E.164 phone like
`+15551234567` or `-0001` terms reach it as typed. The terms on an invoice or
bill row follow the same rule. Names keep the full guard from #410, and the
importer takes the apostrophe off again (#449, @ContractorKeith).

**What a bank import needs first, written down.** `docs/banking.md` says a
CSV or OFX import needs only the bank account you import into, linked to its
ledger account: no vendors, no expense accounts (#446, @ContractorKeith).

Three schema changes, run in every company file one after the other: the
payroll opening balances (`a4330b1c2d3e`), `api_tokens.allow_backups`
(`c5e8a1d47b20`) and `items.code` (`c4e5d6f7a8b9`); the head is
`c4e5d6f7a8b9`. 632 API operations.

### v2.28.0 — Account types and sub-accounts

**Account detail types** (#390, from Kim Morden Bookkeeping's notes). Every
account now carries one of QuickBooks' fifteen account types beside its
type: Bank, Accounts Receivable, Other Current Asset, Fixed Asset, Other
Asset; Accounts Payable, Credit Card, Other Current Liability, Long Term
Liability; Equity; Income, Other Income; Cost of Goods Sold; Expense, Other
Expense. The account form has one picker, grouped by type, and the Chart of
Accounts lists each type's accounts under a heading per detail type, so a
loan sitting among the current liabilities shows in the first scroll. The
detail type cannot contradict the type, a bank or card account is Bank or
Credit Card, Accounts Receivable and Payable stay on 1100 and 2000, the
sixteen control accounts keep theirs. A sub-account shares its parent's
detail type, except under a bank, card, Accounts Receivable or Accounts
Payable parent, where it is set on its own — QuickBooks' rule. So a Savings
account (bank kind bank) under an Other Current Asset folder is a 400 here
where it was allowed before; an existing one is kept and logged
(`detail_type` on `POST` / `PUT /api/accounts`, a 400 naming the reason;
`GET /api/accounts?detail_type=`; `GET /api/accounts/detail-types`). A bank
or card account with reconciliations, feed rows or register entries keeps
its bank kind: changing it would take the register away.

The upgrade fills the detail type in from where the cash flow statement
already puts each account: the fixed-asset register's accounts, accumulated
depreciation and equipment-like 1500–1999 assets are Fixed Assets, other
1500–1999 assets Other Assets, loans, notes, mortgages and lines of credit
(the seeded 2400 Loan Payable among them) Long Term Liabilities, 4900 Other
Income Other Income, and the 6999 exchange and 7999 disposal gain/loss
accounts Other Expense. A sub-account left at the default shares its
parent's only where that keeps it current or non-current as the cash flow
had it (a default-typed sub-account of 1500 Equipment or 2400 Loan Payable
stays current), so no figure moves between working capital, investing and
financing; the one exception is 2000 or 2200 renamed like a loan, a control
account whose detail type stays Other Current Liability. The statements below print by it, so after
upgrading, open Chart of Accounts and check the detail type of any loan,
vehicle, equipment or long-term note; a line of credit kept in a loan
account, for one, is current.

The QuickBooks lists import keeps the type each account has in the file
(FIXASSET, LTLIAB, EXINC…) and the IIF export writes it back, CCARD included:
2400 Loan Payable went out as OCLIAB and 2500 Other Current Liabilities as
LTLIAB, guessed from their numbers. Non-posting accounts (estimates,
purchase orders) are skipped with a note rather than made assets, and an
account already in the chart keeps its own detail type, the import naming
any the file disagrees with. The Xero, Wave, Sage 50, Zoho Books, MYOB and
QuickBooks Online imports keep their files' fixed-asset, long-term and
other-income / other-expense types the same way; the chart CSV export has a
Detail type column, and the chart import reads it.

**The statements print by detail type** (#390). The Balance Sheet groups
its assets under Current / Fixed / Other Assets and its liabilities under
Current / Long Term Liabilities, each with its subtotal, on the screen, in
the PDF (and the accountant's package) and in the CSV, whose Section column
is now the group, with the side in a new last column, Type. A group with no
account is left out; accumulated depreciation is a Fixed Asset and nets
inside its group; the prior-year columns carry the subtotals. A
sub-account still at its default detail type prints in its parent's group,
with its family (1520 Trucks under 1500 Equipment among the Fixed Assets,
Accrued Interest under a loan among the Long Term Liabilities); its detail
type, its cash flow line and every figure stay its own, and one given
another detail type keeps its group. The nonprofit
Statement of Financial Position groups the same way. The Profit & Loss
prints Other Income and Other Expense below Net Operating Income, with Net
Other Income; Net Income is the same figure, and a company with nothing in
them sees the P&L it saw, Net Operating Income included only when there is
something below it. The printed Total Income and Total Expenses no longer
include the Other Income / Other Expense accounts (4900 Other Income, 6999
and 7999 among them): the two together are the old figures. The API keeps
`total_income`, `total_expenses` and `gross_profit` as they were (every
income / expense account, Other included) and adds `total_operating_income`,
`total_operating_expenses` and `operating_gross_profit` for the printed
figures (on the grids, also `operating_income` / `operating_expenses` /
`operating_gross_profit` per column and `total_operating_gross_profit`). P&L by Class and by Job
get the same rows, so the three reports tie line for line; the Classes list
counts other income and expense with income and expenses, as before. The
cash flow statement reads the detail type instead of guessing from numbers
and names: Fixed Asset and Other Asset are investing, Long Term Liability
financing; the fixed-asset register's accounts stay investing and
accumulated depreciation an adjustment. The upgrade's detail types put
every account where the old rules did, so an upgraded company's statement
is unchanged.
An account created without a detail type (the register's Add account panel,
the API, the chart import, the QuickBooks and other imports) takes it from 2.27.0's
number and name rule: an asset numbered 1500–1999 or named like equipment
is a Fixed Asset, a liability named like a loan, note or mortgage a Long
Term Liability, so a new Truck Loan is financing as before; a sub-account
still shares its parent's, and a type given always wins.
The QuickBooks Online report import brings Cost of Goods Sold in as cost of
goods sold, above Gross Profit; it came in as an expense.

**Sub-accounts print under their parents** (#416, from Chris Cree). The
Profit & Loss (and one class's P&L) and the nonprofit Statement of
Activities print a parent's family together on the screen and in the PDF:
the sub-accounts indented beneath it, the parent's own postings as "Direct
postings to Travel", and "Total Travel" for the family, a parent heading
its family even with no postings of its own. Each account prints once and
every total is the one the flat list gives; the prior-year columns add up
by family too. The CSV stays flat, each account named by its full path
("Travel: Hotel"), now on the Statement of Activities as well, which
printed the bare "Hotel". An account under a parent of another section, or
in a parent loop, prints at the top level with its path.

**Sub-accounts show and move on the Chart of Accounts** (#416, from Chris
Cree; the chart half — the statements' family subtotals are a separate
change). An imported Travel › Hotel was kept in the books but listed flat,
and the account form had no way to see or change a parent. The chart now
lists each sub-account indented under its parent within its detail type,
says "sub-account of Travel" to a screen reader, gives the full path
("Travel: Hotel") on hover, and writes it beside the name where two accounts
share a leaf name, the parent is listed elsewhere, or the filter has hidden
the parent; the filter matches the path. The form has a **Sub-account of**
picker, opened on the current parent, offering active accounts of the same
type and never the account itself or one under it; a parent other than 1100,
2000, a bank or a card sets the Type to its own. Choosing a type the parent
cannot take lets the parent go in the same save, and choosing one it can
brings it back, so the base-type change the detail types refuse under a
parent is now done from the form, and that 400 says "(Parent account: none,
on its form)". The server's refusals show in the form, where a passing toast
had them. New rules, refused on a move or a type change (a pair saved before
stays editable, and resending the parent it has is no move): under 1100,
2000, a bank or a card a sub-account keeps its own detail type but not
another base type — an expense under a bank account is refused, either side
of the pair; a Bank or Credit Card parent turned plain is refused while a
sub-account does not share its new type; and a control account takes no new
parent. The chart import leaves off a link the API would refuse, the row's
note saying why in the dry run and when applied, and the Xero, Wave, Sage
50, Zoho Books, MYOB, GnuCash and QuickBooks Online imports bring such an
account in unlinked, with a warning. Where the link stands but the file
gives a sub-account a detail type its parent cannot share, the child takes
the parent's instead — the link is right, so the family stays together on
the Profit & Loss — with a note naming the type the file asked for; under a
bank, card, 1100 or 2000 parent it keeps its own.

**Possible Duplicates counts the groups it shows** (#458, from the 2.27.0
release check). With "Show groups marked not a duplicate" ticked, the line
read "0 groups" above the marked group it was showing; the open groups are
counted, and the marked ones apart, "(shown)" when the box is ticked.

**The macOS release staples on any retry** (#459). The 2.27.0 build's
notarization ticket failed to staple once with a message the retry didn't
recognize; once Apple has accepted the app, any stapler failure is retried
within the same bound, and the error names what the stapler said.

One schema change, run in every company file: `accounts.detail_type`
(4ac01efbd72a), filled in so every statement shows the same figures as
before. 603 API operations.

### v2.27.0 — A register you can edit, and a bookkeeper's wish list

**The register adds a payee or a category as it is typed** (#386, from a
bookkeeper's notes). A payee typed into the register's entry row or the +
Entry form that is not already a customer's or a vendor's name gets a toast,
on leaving the box and again when the entry posts: "Add … as a customer?"
for money in (a deposit) and "Add … as a vendor?" for money out — the
categorized import's rule — with Add and Not now. Add makes the customer or
the vendor (`POST /api/customers` or `/api/vendors`, the name alone), so the
entry's payee resolves to it by name; either way the entry posts with the
text as before, and a name answered Not now is not asked about again that
session. The toast moves focus to itself and gives it back to the row only
when it is answered (or still has the focus as it goes), and holds its
auto-dismiss while it has focus or the pointer, so the keyboard can answer
it; a toast left to time out does not take the caret back from wherever the
typing moved on to. In the + Entry dialog, whose Tab is trapped, the toast's
buttons are folded into the dialog's Tab cycle so the keyboard reaches and
answers the offer. A new account is added from an **Add** button
beside the category picker (not an option on the select, which trapped the
keyboard) — name, type, an optional parent of that type and an optional
number, in a panel under the picker; the parent list leaves out the control
accounts the software posts to by number. Added, the account is in every
picker on the page (the split lines' too), chosen, and the cursor moves on
to the amount or the memo. No server change.

**A register deposit splits like a check, with a fee line** (#387, from a
bookkeeper's notes). A card processor pays over the gross it collected less
its fee, and only the net reaches the bank; a check could be split across
lines since 2.23.5, a deposit could not, so it never matched the statement.
A split line may now go the other way from its entry: the dialog's split
table has a **Taken out** box per line, so the fee is typed as the positive
number the statement shows, and a 97.00 deposit is Income 100.00, Bank
Charges & Fees 3.00 taken out, posted as one entry (CR income 100, DR fees
3, DR bank 97). A ticked line always runs opposite the entry, whichever way
the entry goes, so the same box on a check is a refund netted against it (a
−500 check paying Insurance 620 less a 120 refund), and the check's printed
stub lists that refund as a negative line so the stub still totals the
check. On the API each split line is signed on its own, and a line of 0.00
is refused rather than dropped.

**A register entry opens for editing** (part of #388, from a bookkeeper's
notes). A typo in an entry made from the bank register meant voiding it and
entering it again; now the row has **Edit**, which opens the + Entry form
filled in (the split lines included), and Save rewrites the entry in place
— the same journal entry, so its links, statement match and audit trail
stay with it (`GET` and `PUT /api/banking/entries/{id}`). A fix that leaves
every line's account and amount alone (payee, memo, check number, date,
class, job) updates the entry where it is, and saving it unchanged writes
nothing; a new amount or category replaces the lines the way a bill's are
on edit, each old line a DELETE in the audit log and each new one an
INSERT. A field the PUT leaves out keeps what the entry has, and the form
carries back what it has no box for: the entry's job, a split line's own
class or job, and a class archived since. A line with its own class (an
imported check's lines can have one) keeps it through an edit. A memo-only
entry (a memo, no payee) now reopens with the memo in Memo, not in Payee: no
payee carries the sentinel "Bank entry" on the entry's header instead of the
memo, so a memo-only entry is told apart from a payee-only one, and the
register shows its Payee column blank rather than the memo or the sentinel.
This needs no migration and changes only new entries; a memo-only entry
posted before this release was stored the same as a payee-only one, so it
still reopens with its text in Payee.

An entry a completed reconciliation holds says so as it opens, and its
amount and date stay as the statement has them: a change to either is
refused, as voiding it is ("so its amount and date cannot be changed, just
as it cannot be voided. Correct the difference with a new entry."). Its
payee, memo, check number, class and job can be fixed without a word; a
new category or split asks first — "Changing its category moves its amount
between accounts in a period already reconciled." — with **Change it
anyway**, which saves the form as it is then (`confirm_reconciled`, and the
audit log says the edit moved past that reconciliation). On an entry that
is only cleared, a changed amount loses the tick and the answer says so.
An entry added from a statement line keeps that link through an edit (on
PostgreSQL too, where the edit failed); one whose amount changed sends the
statement line back to review without its category, so **Add all
categorised** cannot post it a second time. A void entry is not edited, an
edit that would turn the entry into a transfer is refused (void it and post
the transfer), the closing date holds for the old date and the new one, and
a read-only or accountant's sign-in is not offered Edit. Journal entries
and deposits still open their own views from the row; editing them in
place is still to come.

**A bill line can be an amount alone** (#391, from a bookkeeper's notes).
A utility bill or a pest-control bill has an amount, not a quantity and a
rate, and Enter Bill asked for both on every line. Qty and Rate now start
blank and the Amount cell is a box: type what the bill says and the line
is that amount; type a quantity or a rate and the amount is worked from
them as before. Typing a quantity on an amount-alone line seeds the rate
from that amount, so the line prices at quantity x amount (and clearing the
quantity brings the amount back) rather than multiplying a blank rate to
zero. Typing the amount after a quantity reads the amount as the line total,
so the rate is amount / quantity — Qty 3 then Amount 30 gives Rate 10 and
posts 3 x 10, instead of dropping the quantity and posting 1 x 30. A stock
item is shown with the quantity 1 it is received as, both when it is drawn
from a stored line and as soon as it is picked on a new line, not as a bare
amount or a blank Qty box. On the API a line may send `amount` by itself; it
is stored as
quantity 1 at that rate, so the journal, job costing, the PDF and the
exports read it as they always have, and a bill opened for editing draws
such a line as an amount. An `amount` sent with a quantity and rate must
agree to the cent or the line is refused (422); the strict model used to
refuse any `amount` field outright, also with a 422.

**The statement's ending balance can be corrected while reconciling**
(#389, from a bookkeeper's notes). The ending balance was typed once, at
the start; a transposed digit meant abandoning the reconciliation and
ticking every line again. The reconcile screen's Statement Balance card
has a **Change…** button now, for the balance and the statement date
(`PUT /api/banking/reconciliations/{id}`, either field optional). The
ticks stay and the difference is refigured from them. A date moved later
brings the lines up to it onto the session; one moved earlier leaves the
lines after it off the session with their ticks kept, as Abandon keeps
them. The ticks an earlier move leaves behind — lines that were in reach
of the old date but fall after the new one — are reported back as a count,
with a note that they carry to the next reconciliation still ticked, in the
change response and on the reconcile screen, since completing this session
won't stamp them. The count is only those lines: a deposit cleared by a
bank-feed match or a register clear, dated after a date that never moved,
is not among them, so a fresh reconciliation of a feed-linked account
reports none. A date on or before the last completed
statement is refused as a fresh start is, and a completed reconciliation
refuses the change. The change leaves an `UPDATE` row in the audit trail.

**Reclassify Transactions filters by payee** (#394, from a bookkeeper's
notes). An unrecognized vendor is parked in Other expenses until the
client says what it was, and the tool found lines by account and period
only, so moving that vendor's meant picking them out of everything else
parked there. A Payee text box and a vendor select beside the account and
period list one payee's lines, ready to tick and move in one pass, both
riding on the address like the account does. Each row now names its payee
the way the bank register does (reusing `payees_for`): a bill's or
expense's vendor, else the payee read off a bank entry, check or card
charge — so an IIF card charge with no "CC Charge:" prefix reads the same
in both places; a journal entry has none. `GET /api/reclassify/lines`
takes `vendor_id`, matched as whole words anywhere in a row's payee,
ignoring case (so bank-feed spellings like `HOME DEPOT #4521 JOLIET IL` and check
memos like `Check 1042 - Home Depot` come along with vendor "Home Depot", while vendor "Ace" doesn't take
"Space Coast Supply"),
and `payee`, a case-insensitive part of the name; each row carries
`vendor_id` and `payee`.

**Save CSV on the A/R and A/P Aging reports** (from a bookkeeper's notes,
#393). A client who asks for the aging as a spreadsheet could only have it
from the Accountant's Package, so one file meant building the whole zip.
Each aging report has a **Save CSV** button now (`GET
/api/reports/ar-aging/csv` and `/ap-aging/csv`, `as_of_date` as the
screen's) that writes the file the package carries — the same preamble,
columns and totals row, made by the one function both use, so the two
cannot drift. It is always the whole company, as the screen is, even when
the report was opened from a customer's or vendor's page (which only
highlights their row).

**A Reconciliation Reports card, and pinned cards first on the Report
Center** (#395, from a bookkeeper's notes). CPAs ask for bank reconciliation
reports; each completed one was in the Accountant's Package but had no card
of its own. Reports → Reconciliation Reports lists every completed
reconciliation by account and statement date, with the statement balance,
the cleared total and the day it was finished, each to the on-screen report
or its PDF (`GET /api/banking/reconciliations?status=completed`, which now
takes `status` and carries `account_name`; nothing new is generated). A
reconciliation from before 2.10 whose ledger account is gone has no account
to name and no report, so it is left off the list, as the Accountant's
Package already leaves it out. Close on an on-screen report opened from the
card returns to that list, not past it to the Report Center. And the cards
can be arranged: each has a star, a toggle button reached by Tab after the
card, and pinned cards lead the grid in the order they were pinned, the rest
in their fixed order. The pins are the preference `report_center_pins`
(`{"pinned": [view, …]}`), kept per company file and, once the company has
users, per user, as the dashboard's layout is; the star is hidden from a
read-only sign-in, whose preference writes the server refuses. The saved
reports strip is as it was.

**Saved invoice messages, one the default, chosen on the invoice** (#392,
from a bookkeeper's notes). The note that says how to pay — Zelle to this
address, ask for a card link — was typed into every invoice's Notes by
hand. Settings → Invoice Messages keeps a short list of them now (name,
text, a Default radio; add, edit, delete, an administrator's writes like
the settings around it), and the invoice form offers the list in a
**Message** select above Notes, "(none)" first: choosing one copies its
text into Notes, where it can still be edited — appended on a new line
when Notes already hold something typed by hand, so nothing is thrown
away, and replacing them only when they are empty or still hold a saved
message's text; "(none)" clears Notes only in that same last case. A new
invoice starts with the default message's text (with no default, the
Default Invoice Notes setting as before; an estimate converted with no
notes of its own starts the same way). The invoice keeps the text, not
the choice, so a message edited later leaves old invoices alone, and the
PDF and email print it where they printed Notes.
`GET/POST /api/invoice-messages`, `PUT/DELETE /api/invoice-messages/{id}`;
setting one message's `is_default` clears the others in the same
transaction, each through the ORM so the old default turning off is
audited. The email templates are unchanged.

**A ministry's own message and footer on the giving statement** (#415, a
bookkeeper for several ministries; stacked on #392's saved messages). The
year-end statement ended with a fixed "Generated by Slowbooks Pro 2026"
footer and had no place for the ministry's words, so statements were merged
in a third-party program to add each ministry's header and footer. The saved
messages (#392) gained a **kind** so one list holds both: invoice messages
fill an invoice's Notes as before, and **giving-statement messages** open the
year-end statement. Settings → Giving Statement (nonprofit mode) manages the
giving-statement messages with the same saved-message UI — the default one
prints above the gift table (a thank-you from the pastor or the board) — plus
a **Footer text** setting (`giving_statement_footer`) that replaces the
product footer (the ministry's address, website, EIN, a verse). Both are
plain text with line breaks, printed as typed and escaped as text (no HTML
injection), an administrator's to write and audited like the settings around
them. The default is **per kind**: one default invoice message and one
default giving-statement message, never crossed; the invoice picker and list
still show only invoice messages (`/api/invoice-messages?kind=` filters, the
invoice behavior unchanged). The same words ride on all three outputs — the
single PDF, the all-donors stack and the emailed copy (one code path). An
empty message or footer prints what printed before, and the product-name
footer is gone either way so a donor's statement carries no product name; the
IRS acknowledgment sentence is always printed and is not editable. The footer
is a **running element** in each page's bottom margin box (`@bottom-center`),
so a six-line footer on a multi-page statement no longer overprints the gift
table the way the old `position: fixed` footer did (verified with a real
WeasyPrint render). Length caps hold a pasted block on the page: a
giving-statement message is at most **1500 characters** and the footer at most
**500** characters and **six lines** (a line over 90 characters counts as two),
enforced server-side (422), so the footer always fits above the page's edge. **Preview one donor's statement**
(`GET /api/donors/giving-statement/preview`) renders the first donor's with
the saved words (a sample donor on a file with no gifts yet). A new migration
(`f9a0b1c2d3e4`, stacked on `e4f5a6b7c8d9`) adds the `kind` column with a
server default of `invoice`, so a file upgraded from #392 keeps every saved
message as an invoice message.

**Possible Duplicates, for bank and card accounts** (#414). A migration
brings the old books across as they are, so a QuickBooks register line the
bank feed added on top of one someone had keyed, or a statement entered
twice, arrives as two real entries. Reports → Possible Duplicates lists,
for one bank or card account and a period, groups of entries with the same
amount on the same side and the same or a similar payee at most three days
apart (two equal monthly payments are not grouped). A group is bounded by
the window measured from its first entry, so a run of like charges a few
days apart breaks into small groups instead of chaining into one, and a
daily charge never becomes one giant group. A payee that is only a number
(a store or pump number) matches nothing, and a one-word payee must be the
start of a longer name, not sit anywhere inside it. Each entry shows its
date, number, payee, memo, source (imported, keyed or migrated) and whether
it is reconciled, opens, or voids through its own void route — including an
imported QuickBooks Desktop check, which voids through the journal route —
so a reconciled entry is not offered and a closed period asks for the
closing-date password. **Not a duplicate** keeps a group off the report for
everyone, stored in a new `duplicate_dismissals` table (migration
`b7d2e9a41c63`), keyed by a fixed-length hash of the group so a long group's
key never overflows on PostgreSQL; a new copy joining the group brings it
back. Save PDF and
Save CSV as the other reports. Read-only and accountant sign-ins read it;
dismissing is refused to them. The QuickBooks migration guide's *After the
import* suggests running it once. It never voids anything by itself.

**The Interoperability page says where a bank statement goes** (#396, from
a bookkeeper's notes). Its CSV imports take lists and reports; a bank or
credit card statement (CSV, OFX, QFX) is imported from the account itself,
under Banking → the account → Import file, and the Report CSV section now
says so with a link, as does the QuickBooks migration guide. The guide also
answers whether the vendors and accounts on a statement must be entered
first: they need not — each line comes in as a statement line with its
payee as text, and waits in the account's To review list to match or
categorize unless it matches one entry already in the books, which it is
matched to on import.

An inventory item created with a starting quantity on hand posts that stock
now, as QuickBooks does (found in PNWImport's fork,
SlowBooks-Pro-Testing#101). Ten on hand at $4.00 used to write 10 onto the
item and nothing else: no movement, no journal entry, so the $40 never
reached the balance sheet and the first sale took its cost of goods out of
an Inventory account that had never been given it. The item's opening
quantity is a movement at its cost and one entry, DR Inventory / CR 3900
Opening Balance Equity, under its own source type (`item_opening`), so a
fixed asset that happens to share the item's id is no longer mistaken for
its purchase. The entry is dated the day the item is created, or an `as_of`
date you give (books set up as of a prior year-end); the form notes that an
opening trial balance's 1300 already counts this stock, and the entry is
refused on a closed date. Only a stock item posts — a service item with
tracking forced on through the API does not. A zero cost moves the stock
with no entry; a negative starting quantity is refused. The entry is listed
on the Journal page but not voidable there (reversing it would leave the
stock without its value); correct it with an inventory adjustment. Opening
Balance Equity is matched by account number 3900, so a chart that already
holds it under another name — a renamed account, or QuickBooks' "Opening Bal
Equity" — is reused rather than grown a second one. Only an **equity** 3900
counts, both for that resolution and as the control account the renumber and
delete guards now protect; the registry matches on number **and** the type the
posting code expects, so an imported chart's non-equity 3900 (an expense "3900
Miscellaneous Expense", say) is an ordinary account you can still renumber or
delete, and the same holds for any other control number carrying the wrong
type. A later change to
on-hand still posts as an inventory adjustment, as the item form already
sends it; `PUT /api/items/{id}` never sets it. The Balance Sheet now rounds
its current-period net income and total equity to the cent the same way the
Profit & Loss does, so the two reports agree and no 777.4000000000001 sits
beside the P&L's 777.40.

A recurring invoice that has made invoices can no longer be deleted. Deleting
one answered 200 and left its invoices pointing at a template that no longer
existed; now the delete is refused (409). Nothing ends on the delete — it
keeps billing until the user acts — so the sentence counts the invoices it
made and says to set an End Date to stop it for good or clear Active to pause
it, and the edit form has the Active box that sentence names. Re-ticking
Active now rolls next_due forward to the first occurrence on or after today:
a template paused in January and re-activated in July no longer back-dates an
invoice for every missed month, and a run no longer refuses every schedule
because one back-dated installment fell inside the closing date. A schedule
skipped for a closed period is reported with advice the operator can follow —
move the closing date, or clear and re-tick Active to roll the due date
forward past it — not "set a later start", which the edit form has no field
for. `scripts/run_recurring.py` now prints the skipped schedules (each with
its reason) so the cron log shows the ones it passed over, instead of
skipping them silently every day. A schedule that has made nothing still
deletes (found in PNWImport's fork, SlowBooks-Pro-Testing#101).

**A negative number in a CSV stays a number, an identifier stays text**
(found in PNWImport's fork, SlowBooks-Pro-Testing#101; reviewer follow-up,
#410). The formula guard every CSV export shares put an apostrophe in front
of any cell starting with `-`, so a Schedule C loss (`-1234.56`) opened as
text and would not sum. A cell that is only a signed amount (`-1234.56`,
`-0.5`, the reconciliation's `-$1,234.56`) is now written as is; `=1+1`,
`-1+1`, `-SUM(A1)`, `@x` and the like keep the apostrophe. A value that only
looks like a number but is really an identifier keeps its apostrophe too, so
a spreadsheet shows it verbatim: a phone like `+15551234567` or
`+447911123456` (the Phone columns on the customer and vendor exports are
marked identifiers), a leading-`+` code with no decimal point, and a
leading-zero reference like `-0001`. Nothing that goes through the IIF
export's text path is an amount, so its names, memos and descriptions always
stay text; the audit log's and closing-date-exceptions' before/after columns
stay text as well.

**A file the bank import can't read is said so, not a 500** (found in
PNWImport's fork, SlowBooks-Pro-Testing#101). Random bytes, a PDF, a CSV, a
truncated statement, an OFX with broken markup or a nonsense amount
(`NaN`, `Infinity`, `1e999999999`), or a CSV with an absurd date all raised
an error as a 500. The OFX/QFX and CSV preview and import now answer "That
file isn't a bank statement this can read: an OFX, QFX or CSV export from
the bank." for any file they can't parse (an empty one says it is empty),
and write nothing; an unrecognised CSV still goes to the column-mapping
step. A UTF-16 export (either byte order) is decoded by its byte-order mark
and read, and a complete statement that is only missing its closing
`</OFX>` or carries trailing NUL padding still imports. A file that is
nothing but a byte-order mark (UTF-8 or UTF-16) decodes to no content, so it
answers the empty-file sentence like any other empty file rather than a 200
or an "unreadable".

**An account can't become a sub-account of its own sub-account** (found in
PNWImport's fork, SlowBooks-Pro-Testing#101). Only an account named as its
own parent was refused: Vehicles under Truck with Truck already under
Vehicles was saved, and the IIF export's full names recursed until they
failed. The API that sets a parent refuses it now ("That would make Vehicles
a sub-account of itself (through Truck).") at any depth — including a loop
longer than the walk's safety cap, which used to slip through — a parent id
that names no account is refused on create and edit, and a chart file whose
rows name each other as parents leaves the closing link off with that
sentence as the row's note, shown in the dry-run preview and when applied
alike. The report paths and IIF names stop at a loop saved before this
release. The same one walk now guards the cost-code tree too.

`POST /api/accounts`, `PUT /api/accounts/{id}` and the CSV chart import
(`/api/csv/import/accounts`) now refuse the account numbers the posting code
resolves control accounts by. A new expense numbered 5900 used to become where
every inventory adjustment posts, because the software finds that account by
its number; the same slots (1100, 1200, 2000, 2200, 3200, 5900, …) are now
reserved, and creating or renumbering an ordinary account onto one — or a chart
import row that lands a new account on one — is refused with a message naming
what the number is for (the import shows it in the dry run). The one exception
is restoring the control account itself: the registry's exact name AND its
expected type restore an empty slot, which is what the "account missing"
message tells you to do — a right name with the wrong type (an "Inventory
Adjustments" booked as income) is refused and names the type to set. A restored
account that the standard chart seeds comes back `is_system`, so it matches a
fresh company's. The internal paths that create the control accounts directly —
seeding, the chart import's match-and-rename of an existing account, the
IIF/QuickBooks/Xero/MYOB migrations, and on-demand ensure_account creation —
do not go through these guards and are unaffected.

- The vendor payments CSV (`/api/vendors/{id}/payments/csv`) now goes through
  the shared export helpers: a vendor, method, check number, account or note
  that begins with `=`, `+`, `-` or `@` is written as text with the same
  leading apostrophe as every other export (it was written raw, so a vendor
  named `=HYPERLINK(...)` was a live formula), and the file starts with the
  UTF-8 byte-order mark so Excel reads accented names correctly. Amounts stay
  numbers. The download's file name goes through the shared
  `content_disposition` helper, so a vendor whose name Latin-1 can't carry
  (`Łódź Supply`) no longer fails the download with a 500 in the
  Content-Disposition header: the header sends an ASCII fallback
  (`Payments_Lodz-Supply.csv`) plus `filename*=UTF-8''…` with the exact name.
  The desktop shim's inline header is honored too.

**A deposit QuickBooks prints under several numbers imports** (discussion #349). In a
Transaction Detail by Account export, a bank deposit of several customer checks
shows its bank line with no number and each income line with that check's own
number. The ledger import grouped by number, so the deposit came apart into
halves that only balance together and the file was refused. An unnumbered half
and the same-day numbered halves that add up to it now post as one journal entry.

**The macOS build's Pillow moves to 13.0.0.** Dependabot had ten open alerts
on the 12.3.0 pin in `packaging/macos/requirements-build.txt`, two of them
high (a JPEG comment heap overflow and a libopenjp2 heap overflow), all
fixed in 13.0.0. The HarfBuzz rule in the mac spec (#141) excludes Pillow's
font module by name, so it holds unchanged; nothing in the app draws text
with Pillow.

**macOS release tooling (testing-repo #104).** `release.py` now waits for
Apple's notarization ticket before giving up. Right after notarization is
accepted, the ticket may not have reached Apple's CDN yet: `stapler staple`
exits 0 and `stapler validate` fails a second later, or staple itself fails
with "Could not find base64 encoded ticket" or "Record not found" (three of
the four 2.26.0 sign jobs; each passed on rerun). The staple and validate pair
is retried, up to six attempts over about five minutes, and the final error
names the attempts. Any other staple error stops the run on the first try.

Four schema changes, each run in every company file: `reconciliations.max_statement_date`
(a1f2e3d4c5b6), `invoice_messages` (e4f5a6b7c8d9) and its `kind` (f9a0b1c2d3e4), and
`duplicate_dismissals` (b7d2e9a41c63). 602 API operations.
### v2.26.0 — Direct deposit from the page, and last year beside this one

The sentence a Server Edition server answers for a company it cannot open
now is always one of its own, looked up by the server rather than read off
the exception that carried it (two code-scanning alerts on 2.25.0 read that
path as a possible traceback; it never was one, and now cannot be).

**A new Docker install no longer signs people out at random.** The image runs
two server processes, and on a first start each made its own session key
when none was on disk yet, so a request reaching the other process was
refused as not signed in (12 of 30 in one session on a fresh stack) until
the container restarted. The first process to write the key now wins and
the other reads it. `SESSION_SECRET_KEY` in the environment still overrides
the file.

**A Postgres backup restores again** (Discussion #417, @teich). On the Docker and
server installs that keep the books in PostgreSQL, every restore from the
Backups page or `POST /api/backups/restore` was refused as "made under another
key" and asked for a recovery key, since 2.24.0: the check meant for an
encrypted company file took any backup that wasn't plain SQLite for one, and
a pg_dump backup isn't SQLite. Only a `.db` backup is checked for a key now,
and the backup lists no longer mark Postgres backups encrypted.

**A processed pay run's direct deposit file, from the page** (discussion
#211, @ContractorKeith). The NACHA file could only be made by an API client
that sent the bank's numbers in the request body; the page had no button,
and nothing kept the numbers. Settings → Direct Deposit (ACH) keeps them
now: the bank's routing number and name, the company account the pay comes
from (encrypted at rest) and the two identifiers the bank assigns, "1" +
EIN from the company tax id when blank. A processed run's view has a
**Direct deposit file** button (`GET /api/payroll/{id}/nacha`), the file
named for the pay date, and says who it pays and who is paid by check
(`direct_deposit` on each stub, a Paid by column). A run nobody on has an
account, or a company with the bank details blank, is refused with the
sentence that says what to do. `POST .../nacha` takes each field as
optional now, outranking the saved one, and its `effective_date` reaches
the batch header, which always carried the pay date. The file header holds
a 10-character immediate origin whole: a space and nine digits dropped the
leading "1" of "1" + EIN. The builder itself refuses a run with no
credits rather than returning a well-formed empty file (from PNWImport's
fork, 5f522667). Settings refuse a routing number that is not one and an
identifier longer than its field. Each file made leaves an `EXPORT` row in
the audit trail (who, which run, how many it pays, the total and the
effective date, never an account number), and the Audit Log page lists and
filters it, as it now does a backup `RESTORE`.

**Docker build context and compose hardening**. `.dockerignore` now
excludes the auto-generated encryption/signing keys (`.slowbooks-master.key`,
`.slowbooks-session.key`), SQLite company files and their WAL/shm/journal
sidecars, `app/static/uploads/`, and log/coverage artifacts, so `COPY . .`
can't bake a developer's secrets or data into a shared image — while still
copying everything the container needs at runtime (alembic migrations,
`app/static` assets, `index.html`, the entrypoint). `docker-compose.yml` now
binds both published ports to `127.0.0.1` by default (`POSTGRES_BIND` /
`APP_BIND` to override, `POSTGRES_PORT` still sets the host port), so the dev
database — which keeps its convenient default `bookkeeper` password — is no
longer reachable from the LAN on a routable host. `docker-compose.prod.yml`
already published neither service; unchanged. The image's HEALTHCHECK moved to
a stdlib `scripts/docker_healthcheck.py` that no longer follows redirects, so
it stays healthy when `FORCE_HTTPS=true` answers `/health` with a 307. New
tests parse `.dockerignore` (secrets excluded, runtime paths kept), assert the
compose ports are loopback-bound, and exercise the healthcheck probe.

**Time-entry approval integrity.** Approving a time entry records the
signed-in user as the approver — the same name the audit log carries — instead
of taking it from the request body, so no caller can stamp an approval in
someone else's name. The `approved_by` field is still accepted on
`POST /api/time-entries/{id}/approve` for backward compatibility but is ignored.
`PUT /api/time-entries/{id}` no longer changes an entry's status: it still
accepts `status` so a client can round-trip the whole entry, but only to resend
the current value — a real change (e.g. straight to `approved`) is rejected with
a 400, so status moves only through `/submit`, `/approve` and `/reject`. PUT and
DELETE now also refuse an entry already costed to a job (`job_cost_id` set),
mirroring the existing pay-run lock, so a job's posted labor cost can't be left
orphaned. QuickBooks-imported entries keep the approval name from their import.

**API change.** Callers of `/api/time-entries/{id}/approve` that relied on
`approved_by` from the body no longer control the recorded approver. Callers of
`PUT /api/time-entries/{id}` can no longer change `status`.

**The uploads folder is refused whatever the address says.** The guard that
keeps pre-2.18 files in `app/static/uploads/` (logos, attachments, W-4s) off
the web matched only the plain `/static/uploads/…` path; `/static//uploads/…`
and `/static/css/%2e%2e/uploads/…` reached the static mount and were served
without signing in. The mount now resolves each request and refuses anything
inside the uploads folder, however it is spelled, symlinks and case included.
Only installs upgraded from before 2.18 that still have files there, served
over the network, were exposed. Found in MorrisAEGIS's fork (arkcpa-slowbooks).

**A permit's Copy buttons copy the text, never run it.** The reseller permit
Verify dialog built each Copy button as an inline handler with the value
inside a JavaScript string. `escapeHtml` turns a quote into an entity, but
the browser decodes that before the script runs, so a permit number or tax
ID with a quote broke the button, and a crafted one ran script for whoever
opened the permit. The buttons now carry the value in a `data-` attribute,
read as text. The same dialog showed a customer's or vendor's name as
`[object Object]`; it shows the name. A test now fails on any escaped value
inside a quoted inline-handler string. Found in LayoverLogic's fork.

**Sessions end when access changes.** A signed-in session is now
re-checked against the users table on every request instead of being trusted
from the signed cookie alone. Sessions end on the next request when a user is
deactivated, their role changes, or their password changes or is reset; the
role is read from the user row, so a role change takes effect at once. A
user's own password change keeps the session that made it and ends their
others. A switch to another company (`POST /api/auth/company`) re-checks the
session the same way before the cookie's role opens anything, so a demoted or
deactivated administrator cannot set up a new company from a stale session. A
sign-in past its end date is signed out on its next request, and setting an
end date in the past ends the sessions at once. Sign out ends the user's other
sessions too, so a cookie copied before it stops working. Single-user desktop
sign-in and API-token requests are unchanged; an API token outlives its
maker's deactivation by design, until it is revoked itself. Adds
`users.session_version` (one Alembic migration, run in each company file).
Found in MorrisAEGIS's fork (arkcpa-slowbooks).

**Account balances update atomically under concurrency.** Posting a
journal entry used to read each account into memory and add the line's amount
in Python (`account.balance += delta`). On PostgreSQL, two sessions posting to
the same account at once could both read the same starting balance and one
overwrite the other, so `accounts.balance` drifted. The journal lines were
always correct — only the stored balance was affected — but anything reading
`Account.balance` saw the drift. Posting now aggregates each account's change
and applies it as a single `UPDATE accounts SET balance = balance + delta`, so
the database performs the addition and no concurrent update is lost; the same
atomic path now backs the invoice/bill journal rebuild. Per-account updates are
applied in ascending account-id order, so a single posting cannot deadlock with
another; an edit's reversal followed by its repost in one transaction can still
contend with a concurrent edit of the same accounts, which the database resolves
by failing one of them. NULL balances are coalesced to zero, and in-session
Account objects are refreshed so a response built in the same request reflects
the new balance. Behavior is unchanged on SQLite. Found in MorrisAEGIS's fork (arkcpa-slowbooks).
The Audit Log no longer lists an account row for each balance a posting
moves (a change of `balance` alone); the posting's own lines, which are what
moved it, are recorded as before.

**Reverse-proxy client IP and shared rate-limit counters** (fix). Behind a
TLS-terminating reverse proxy the app saw the proxy's address on every request
instead of the caller's, because uvicorn trusts `X-Forwarded-For` only from
`127.0.0.1` by default and nothing widened that trust. That collapsed the login
rate limiter into one shared bucket for all users (5 attempts/minute across
everyone, not per client) and recorded the proxy's IP in the `login_attempts` /
`portal_accesses` audit tables. Separately, rate-limit counters lived in
per-worker memory, so `APP_WORKERS=4` made every configured limit 4x looser.
Set `FORWARDED_ALLOW_IPS` to the proxy's address or CIDR: uvicorn reads it from
the environment itself, so the Docker entrypoint passes no flag. The client
address is now decided in that one place — `client_ip()` (login and portal
audit rows) reads what uvicorn reports and no longer parses `X-Forwarded-For`
itself, and the `TRUST_PROXY_HEADERS` knob is retired (removed from
`.env.example`, `docker-compose.prod.yml` and the docs). The limiter honors
`RATE_LIMIT_STORAGE_URI` (e.g. `redis://…`) for shared counters, defaulting to
in-memory as before; the `redis` client now ships in `requirements.txt` (a
`redis://` URI used to fail at import without it), and when the URI is set the
storage is health-checked once at startup, so an unreachable Redis stops the
app with a clear message instead of making every login a 500. The app logs a
startup warning when a proxy is implied (`FORCE_HTTPS` on) but the trust list
is empty, or when more than one worker runs with in-memory counters.
`docker-compose.prod.yml` passes `FORWARDED_ALLOW_IPS` through; left blank, it
starts as before with the warning. Desktop and single-worker installs are
unaffected. See `docs/tls-proxy-setup.md`.

**CORS and the security headers now sit outside the login gate.** Starlette
makes the last-registered middleware the outermost layer, so registering CORS
and the security-header middleware before the auth gate had made them the
inner layers — the gate wrapped them. Two consequences, both fixed by
registering the gate inside CORS and the headers: an unauthenticated CORS
preflight (browsers send it without credentials) was answered 401 with no
`Access-Control-Allow-*` headers, so a deployment with a configured
`CORS_ALLOW_ORIGINS` allow-list could sign in and then fail every cross-origin
API call; and the gate's own 401/403/503 refusals (unauthenticated, role
refusal, a company that cannot be opened) carried no CSP, `X-Frame-Options`,
nosniff or Referrer-Policy. The allow-list and credential handling are
unchanged, and a route that chose a stricter header of its own (the portal's
`Referrer-Policy: no-referrer`) still wins.

**Validators reject a trailing newline.** Several input validators built a
Python `re` pattern ending in `$` and checked it with `.match()`/`.search()`.
In Python `$` also matches just before a trailing `"\n"`, so a value like
`"evil.db\n"` passed. The backup and company `.db` filename allow-lists, the
Postgres database-name allow-list, the chart account number, the username, the
preference key, the idempotency-request key, the Cloudflare account id and the
AI worker-url host check now use `re.fullmatch` (anchored to the whole string),
which rejects the trailing newline. HTTP entry points that already `strip()`
their input were not reachable, but the regexes are hardened for any caller.
Pydantic `pattern=` constraints are unaffected: they use the Rust regex engine,
where `$` is end-of-text.

**Bank-feed connection management is admin-only.** Connecting a SimpleFIN
bank feed, remapping its accounts and disconnecting it change a stored
credential and the books' wiring, so they now require the administrator
role — the same boundary as Settings and the AI provider key. Running a
sync or reading status on a feed the administrator has already connected
stays available to the bookkeeper as daily books work; read-only is
unchanged. Previously a non-admin sign-in or token could reach these.

**Hostile input is a 422, not a 500.** Four malformed-input classes that
passed schema validation and then crashed downstream are now refused at the
request boundary, centrally in the shared request base model
(`app/schemas/common.StrictModel`) rather than field by field:

- A non-finite float (`NaN` / `Infinity`) in any float field — a bill line
  quantity/rate hit `decimal.InvalidOperation`, a bill-payment amount became
  a NULL insert — is rejected (`allow_inf_nan=False`); the ~200 float fields
  are covered in one place. Decimal money fields already refused these.
- A NUL byte (`\x00`) in any string, which SQLite stored silently and
  PostgreSQL rejected with a 500, is refused everywhere a request carries text.
- A document/transaction date outside 1900–2199 is refused: an invoice dated
  `9999-12-31` overflowed computing its Net-30 due date. The window still fits
  every real document, hire date and birth date, and file importers
  (QuickBooks/Xero/IIF) build rows directly, so historical imports are
  unaffected.
- A PUT that explicitly sets a NOT NULL column to `null` (e.g.
  `PUT /api/customers/{id}` or `/api/vendors/{id}` with `{"name": null}`) is
  refused with a 422 naming the field, via a generic helper
  (`reject_null_updates`) applied to every all-optional Update route, instead
  of the IntegrityError 500 it caused. An empty `{}` PUT stays a no-op 200.

The NUL check also walks `list[str]` fields, and `BudgetUpdate` now shares
the strict request base, so an unknown field on it is a 422 like everywhere else.

The four above were reported in PNWImport's fork as still present upstream,
and each was checked against 2.25.0 before it was fixed.

**An import's whole error list, and a file of it** (discussion #349,
@ContractorKeith). The Transaction Detail by Account and categorized-sheet
imports cut their list at twenty and said "… and 14,070 more", and the
person asked whether there was a way to see the whole report. There was
not. Both lists come whole now, as the IIF import's already did; the box
on the Interoperability page says how many problems there are and has
**Save the list**, a text file of every line (the desktop app saves it to
Documents/SlowBooks Pro/Reports and says where).

A QuickBooks Desktop ledger export whose parent accounts have sub-accounts
imports: QuickBooks reports a parent's own postings in a section it names
"<Parent> - Other", which is not an account, and the import refused the
whole file as "accounts not in the chart" for each of them (discussion
#349). Those lines post to the parent account itself now.

**Profit & Loss and Balance Sheet compare to last year** (#347, PR #367, @JohnH-code). "Compare to
same period last year" on the P&L, and "Compare to same date last year"
on the Balance Sheet, add a Prior Year column on screen and in the PDF
and CSV (`compare=prior_year` on `/api/reports/profit-loss`,
`/api/reports/balance-sheet` and their exports), with $ Change and
% Change columns that "Show $ and % change" turns off (`hide_changes=1`
on the exports). The prior period is the same dates one year earlier, a
month's last day mapping to that month's last day, so a full February
compares with a full February across a leap year. An account with
activity in only one of the two years shows 0 in the other; % Change is
"—" against a zero. The rows keep the chosen order, and "Without
adjusting entries" applies to both years. A prior-year amount drills into
that year's transactions and "Back to …" returns to the comparison; both
choices ride on the address and in saved reports. The Balance Sheet
screen also shows the Liabilities + Equity total its PDF already had.

A Balance Sheet line's drill-down for an as-of date in an earlier year
started on January 1 of the current year, after its own end date, so the
dates were refused and this year's transactions shown instead. It starts
on January 1 of the as-of date's year (#347).

**The served sign-in reaches the company chosen** (#369, #370, PR #372,
@ContractorKeith). A session signed in to a company whose file then went
missing chose another company on the sign-in screen and got a blank page;
it switches there signed in now. The setup form on a served host offers the
host's other companies a choice away.

**The Mac app needs macOS 15 or later** (PR #376, @ContractorKeith). GitHub
retires its macOS 14 build machines on November 2, so the Mac app is built
on macOS 15. The PDF libraries it carries are built for the macOS they are
built on, so 2.26.0 opens on macOS 15 (Sequoia) or later, and says so
(`LSMinimumSystemVersion` 15.0) rather than closing at launch on macOS 14;
every Apple Silicon Mac can update to 15. The build refuses a bundle whose
libraries need a newer macOS than the app declares. latest.json names the
lowest macOS (`macos_minimum`), and from this release the update check does
not offer a Mac an update it can't open.

One schema change: `users.session_version`, run in each company file.
587 API operations (`GET /api/payroll/{id}/nacha`).

### v2.25.0 — Several companies on one server

**Server Edition serves every company file** (#358, PR #363, @ContractorKeith). The sign-in screen asks
which company, then who; a session works in the company it chose, so two
people work in two companies at once. Each company keeps its own users and
roles. Signing in checks the same username and password against the other
companies, and the topbar's company switch opens each one that matches in one
click, with that company's role. The rest ask for their own password. Audit
log, backups, bank feeds and settings stay per company. A company made under
Companies is set up by the administrator who opens it. An API token's request
names its company with `X-SlowBooks-Company`. Starting with `--serve-lan` brings
every listed company up to this version first. The desktop window still opens
one company at a time, and a PostgreSQL server still serves one database.
A company the server cannot open now (its file missing, locked or from another
version) answers with one sentence, from the gate as well as from a page, and
the sign-in screen still lists the companies so another can be chosen. The
one-click switch looks at the person as they are in the other company now:
a password changed or reset there since the sign-in, or a one-time password
waiting to be replaced, asks for that company's password instead. The setup
wizard's encrypt box on a company served with the others leaves the started
company's key alone (a served company is encrypted under the host's
`COMPANY_FILE_ENCRYPTION_SECRET`). A company taken off the served list gives
its engine up at once. Merged as contributed, with these on top.

No schema change. 586 API operations (`POST /api/auth/company`).

### v2.24.1 — Checks from the register, and a ledger export caught

**Print Check for a check written in the bank register or as an expense**
(PR #362, @ContractorKeith; discussion #354). Print Check sat on bill
payments alone. A check typed straight into the register (+ Entry, the
quick-entry row, a split) or entered as an Expense paid from a bank account
now prints from its register row and from the expense's view, on the same
3-per-page voucher as a bill payment's check: the payee from the vendor or
the entry, the reference as the check number, the entry's memo, and each
split line on the stub. A deposit, a card charge, a transfer and a void are
refused with the reason, and a bill payment's check prints from its bill.
Merged as contributed.

**A QuickBooks ledger export with an added Account column is refused, not
read as sales** (#359, PR #360, @ContractorKeith; discussion #349). A
Transaction Detail by Account export with an Account column added matched
the sales-report signature and posted sales receipts and payments instead
of ledger history. The account-grouped layout is now recognized by its
section headings before the sales check, and such a file is refused with
the sentence that says to export again with the default columns and the
All accounts filter. The default export is read exactly as before. Merged
as contributed.

No schema change. 585 API operations.

- Refuse account-grouped QuickBooks ledger CSVs with an added Account column
  before they can be mistaken for sales documents. The error explains the
  default-column export and All accounts filter (#359, discussion #349).
- Print Check for a check written straight into the bank register or
  entered as an Expense paid from a bank account, from the register row
  and the expense's view: the same 3-per-page voucher as a bill payment's
  check, each split line on the stub (`GET
  /api/checks/print?transaction_id=`). A deposit, card charge, transfer or
  void is refused with the reason (discussion #354).
### v2.24.0 — Working with your accountant

**An Accountant role** (#340). Settings → Users offers Accountant: a sign-in
that reads everything, the reports, every list and the audit log included,
posts journal entries, voids the ones it posted and attaches the support
behind one, and nothing else; every other write is refused with a sentence
that says what the role is for. Payroll and HR stay the administrator's.
Settings → Users also **invites** an accountant (#345): a one-time password
shown once with the address, each line with a Copy button of its own and
the password free of look-alike characters (no 0/O, 1/l/I), an end date if
the engagement has one, and their own password set at the first sign-in;
an ended sign-in is refused with the date, and the Users list shows each
person's last sign-in.

**Adjusting entries, marked and reported** (#341). A journal entry can be
marked as an adjusting entry (the accountant's are, always), carries who
posted it, and the Journal Entries list filters to them. Reports →
Adjusting Journal Entries lists them for a period as PDF or CSV, and the
Profit & Loss and Trial Balance run without them on request, so a
before-and-after is one checkbox.

**Closing Date Exceptions** (#342). Every change made into a closed period
with the closing-date password is written to the audit log as such, and
Reports → Closing Date Exceptions lists each use: who, when, the closing
date at the time, and every row it changed before and after, as PDF or CSV.

**The Accountant's Package** (#343). Reports → Accountant's Package is one
zip for the period: the Financial Statements Pack, the General Ledger and
Trial Balance as CSV, the A/R and A/P agings, each bank reconciliation
completed in the period, the Adjusting Journal Entries and Closing Date
Exceptions reports, and the audit log since the closing date; the dialog
lists the files before the download.

**The QuickBooks Desktop round trip, both ways** (#344). The IIF export
carries checks, card charges, transfers, bill payments and journal entries
(CHECK, CREDIT CARD, TRANSFER, BILLPMT, GENERAL JOURNAL), so the whole
ledger reaches QuickBooks Desktop; the IIF import takes the same five
blocks back as journal entries, a block already in the books posting
nothing twice, and GENERAL JOURNAL blocks post as adjusting entries on
request (tick *This is an accountant's file*). The Transaction Detail by
Account import takes an *Adjusting entries only* mode that refuses the
file whole if it holds anything but journal entries.

**SlowBooks' own Accountant's Copy** (#346). Companies → Send to accountant
writes an encrypted copy of the books (a passphrase shown once, your
sign-ins and secrets left out) with a dividing date. The accountant opens
it in their own SlowBooks Pro, where it takes journal entries dated on or
before that date and nothing else, a banner on every page saying so, and
sends one signed change file back. Apply accountant's changes shows every
entry first, posts the new ones as adjusting entries in the accountant's
name, once, and refuses a file from another company or altered on the way.
The guide is docs/working-with-your-accountant.md.

**A categorized bank sheet imports as posted transactions** (#328). The
Transaction Pro / SaasAnt layout (Bank Account, Transaction Date, Memo,
Payee, Account, Amount, by name in any order, the bank named in the
header or per row) imports under Interoperability's report upload: each
row the register entry it is, rows sharing the date, payee and memo one
split entry, a transfer when the account is another bank or card account;
the file is checked whole first, a row already in the books posts nothing
twice, and payees not on the lists are added. A switch takes sheets that
write money out as positive.

**Reclassify Transactions** (#337). Reports → Reclassify Transactions: pick
an account and a period, tick the lines to move, choose the account they
belong on and a class, preview, then post the move as one audited change
naming every line. A bill's own line follows its posting; the bank side of
an entry and a document's item lines stay put and say why; a move dated
into a closed period takes the closing-date password and shows on the
Closing Date Exceptions report. The accountant role may use it.

**Open screens** (#336). The pages, registers, documents and dialog reports
opened in a session are listed under Open at the top of the sidebar, each
a link back and each closable: a report with its period, a register by its
account, a document by its title. The one showing is marked, closing it
goes to the one before, a reload keeps the list and Close all empties it.

**Company file encryption on the desktop** (#290). Settings → Company File
Encryption → Turn on (or the box on first-run setup) makes a recovery key,
shown once with Copy and Save as a text file, encrypts the company file
under it, and wraps the key for your password in a keyring beside the
file. The company picker then unlocks the books with an administrator's
sign-in, or the recovery key; every other administrator unlocks after
their next sign-in, and one removed, demoted or reset no longer does. New
recovery key re-keys the file and retires the old one. The recovery key
opens the file and every backup of it on any machine: a restore of a
backup made under another key asks for the recovery key it was made under.
Server Edition keeps COMPANY_FILE_ENCRYPTION_SECRET; the guide is
docs/company-file-encryption.md.

**Also.** The Companies page on a server install says how a company is
switched there rather than offering the desktop's picker (#352, Docker);
an imported journal entry (the lists IIF's opening balances, a Transaction
Detail by Account journal, a migration's) voids from the page like a
hand-typed one (#355); and the IIF import's unsupported-type note names
the types it takes now.

**Fixed.** On macOS and Linux, a plain (unencrypted) company file lost the
entries made after Create Backup, or after Send to accountant, when the
app quit or switched company: the backup read the file through a second
SQLite library, which deleted the write-ahead log under the one the app
writes with. Every release from 2.23.2 to 2.23.5 had it; an encrypted
file never did. Every read of a company file goes through the one library
now. The audit log no longer records a password hash or a secret setting's
value (an UPDATE copied them before and after), and the Audit Log page,
the Accountant's Package and the Accountant's Copy redact what earlier
releases wrote. Closing Date Exceptions works on the page's clock, so an
evening override is in the day it was made and times show in local time
with the zone named; accounts on it are named, not numbered. First-run
setup refused for a company name another file already has shows that
sentence and stays on setup (it switched to a sign-in form for a company
with no password).

Schema: migration `c2d3e4f5a6b7` (an entry's adjusting flag and who posted
it, a user's one-time-password flag and end date, the accountants_copies
table). 585 API operations (the Adjusting Journal Entries, Closing Date
Exceptions and Accountant's Package reports with their files, the four IIF
exports, `POST /api/users/invite`, `POST /api/auth/password`, the seven
`/api/accountants-copy/*` calls, `/api/reclassify/lines` and `POST
/api/reclassify`, and `POST /api/company-file/encryption/recovery-key`).

### v2.23.5 — A bookkeeper's first hour

**A SimpleFIN feed that reports every sign the other way round imports
right** (PR #327, @DefiAlan). Some bank connections present a checking
account as a liability: a negative balance, deposits negative, withdrawals
positive, so withdrawals imported as deposits and nothing auto-matched.
The protocol gives no field to tell by, so the person says so: a Reverse
signs checkbox per feed on Banking's bank-feed list, kept as a setting and
applied before the rows reach matching, rules and dedup. Claim and
disconnect reset it. Lines already imported the wrong way round are not
rewritten; they dedup by their SimpleFIN id on the next sync.

**The bank register you can type into** (#329). A bank or card account's
register reads oldest to newest, as a ledger does, with the running balance
down the right, and its last row is an entry row: date, payee, memo, ref,
category, the amount out or in; Enter or Post posts it through the same
call as + Entry, and the next row is ready. The dialog stays for anyone
who prefers it.

**A register entry split across accounts** (#330). A check that pays several
things, or a loan payment that is principal and interest, is one entry
with several lines: "Split this entry…" on the dialog takes an account and
amount per line, says what is left to place, and posts one entry. On the
API, `splits` on `POST /api/banking/transactions`; the lines must add up
to the amount, take its sign, and a bank or card account is a transfer,
never a split line.

**Reconcile shows only the lines through a day** (#331). Several statements
reconciled back to back are started with the last statement's date; "Show
only lines through that date" hides the later lines while a month is worked
and says how many it hid. The session's figures are the session's; Mark
through takes the same day.

**Account numbers are plainly optional, and the seeded chart's unused
accounts go in one step** (#332). The account form says the number is
optional (it always was in the books). "Remove unused seeded accounts…" on
the Chart of Accounts lists every seeded account with no postings, no
sub-accounts, no register or setting naming it and no control role, and
removes them together; the ones that stay are named with why.

**The drill-down saves as CSV and PDF** (#333), the figures on the screen,
the account and range in the file name: what a client asks for when they
want to know what was spent on one account.

**The sidebar hides what a company doesn't use** (#334). Settings → Sidebar
lists every section and link; the ticked ones leave the menu. A hidden page
still opens by its address, and the list is on the Settings page.

**Vendors: a search box and paid-to-date** (#335). The Vendors list filters
as you type (name, company, phone, email) and says how many of how many
show. A vendor's page carries paid this year and all time, and Save CSV
lists the payments with a total, for any date range on the API.

**Time by Job by Name detail imports as QuickBooks writes it.** 2.23.4's
importer took that report with the by-Name layout's groupings swapped,
which is not how QuickBooks Desktop lays it out: a user's real file has
the customer:job as the outer heading, the service item as the inner one
and the person as a Name column in place of Item. The importer read it as
"Unrecognized report layout"; it reads both now, and the result names the
report. (The fixture for it is invented timesheets in that exact layout;
the real file stays private.)

No schema change. 561 API operations (the drill-down's CSV and PDF, the
vendor's payments CSV, the seeded chart's dry run and removal).

### v2.23.4 — Every QuickBooks Desktop transaction, as journal entries

**QuickBooks Desktop's Transaction Detail by Account imports.** The report a
bookkeeper exports for everything (Reports > Accountant & Taxes >
Transaction Detail by Account) lists every deposit, check, transfer, general
journal entry and opening balance, grouped by account, with the other side
of each in Split. Import from Report CSV refused it as an unrecognized
layout, so a Desktop company's transfers and journal entries had no way in.
It now posts each transaction as one balanced journal entry with its date,
number, name and memo, on the accounts the lists IIF made, sub-accounts
included. Before anything is written the whole file is checked: every
account in the chart, every transaction balanced, and every account's lines
adding up to the total QuickBooks printed for it; a file that fails is
refused whole, with the reason. Same-day transactions with no number are
told apart by name, and a journal entry whose number QuickBooks printed on
one line only is still one entry. A second upload posts nothing twice. A
register-style report (no account above its rows) is told which report to
export instead. Built against a real company's report, a year of a small
practice's books in which every account matched QuickBooks to the cent; the
fixture is invented books in that layout, and its sample company, Morden
Bookkeeping, is named for Kim Morden Bookkeeping, who brought the report.

**Accounts in order on the Profit & Loss and Balance Sheet** (#326,
@TigerCoder27). Both listed accounts in the order they were created (the
query grouped by account with no ORDER BY), so a chart added to after
seeding read 6000, 6200, 6600, 6900, 6250, 6410. They read by number, then
name, as the Trial Balance and General Ledger do, with an account that has
no number after the numbered ones and a sub-account right after its parent;
"Sort by" on either report lists them by name instead, and the choice rides
into the PDF, the CSV, the address and a saved report (`sort=name` on the
API). A statement row names a sub-account by its path ("Automobile:
Insurance") with its number first, so two accounts of one name tell apart
and a sub-account whose parent has no amount still says where it sits; the
Trial Balance and General Ledger put the accounts with no number last too
(they came first, in creation order). A company-wide default for the order
can follow if it is wanted.

**QuickBooks Desktop's timesheets come across as time entries** (#323,
@rcheetham). Desktop does not export timesheets to IIF, so a company has a
report: Reports > Jobs, Time & Mileage > Time by Name by Job detail (or
Time by Job by Name detail), saved as CSV or Excel, with a heading row per
person and per customer:job, one row per entry (Date, Item, Billing Status,
Duration, Notes) and QuickBooks' own Total rows. Import from Report CSV now
takes it, Excel included: each row becomes an approved time entry under its
employee, with the hours, the notes, the service item, the billing status
(not billable, unbilled, billed) and the customer or job label as QuickBooks
printed it, linked to the job when the label is one on the Jobs list. A
person not on the Employees list is added from the name and named in the
result, for their pay to be set. Imported time is history: it is marked as
QuickBooks' on HR > Time Entries, and a pay run never picks it up. Before
anything is written the whole file is checked, every group's hours against
the total QuickBooks printed for it; a file that fails is refused whole. A
second upload posts nothing twice; a row QuickBooks holds twice is two
entries. Durations read as 2.25 or 2:15. Built against a real consultancy's
half-year of timesheets (6,277 entries, every total matched); the fixture
is invented timesheets in that layout.

**The migration guide says what does not come across yet** (#323): payroll
history, estimates and purchase orders as documents, inventory on hand,
memorized transactions and attachments; each gets built around a real
export someone sends.

**From the gate's first round** (Windows W-1 to W-4; macOS NEW-122 to
NEW-124): the imported entries list on Journal Entries, and their Type reads
"QuickBooks Desktop import"; the result counts them ("Imported 8 records",
not 0); the Import from Report CSV panel names Transaction Detail by
Account; and a lists IIF's bank and credit card accounts come in as
registers, so Banking lists them (they came in as plain accounts).

**From the gate's second round** (macOS NEW-125, NEW-126): a lists IIF's
credit card accounts (CCARD) come in as liabilities; they fell back to
expense accounts, which the register flag then put on Banking as cards. A
journal entry's view no longer prints "- " before an account with no
number.

**From the gate's third round** (Windows W-5, macOS NEW-127, both older):
the lists IIF import matched an account by its leaf name alone, or by its
number alone, whatever its type, and merged in silence: an income
sub-account "Maintenance & Repairs" landed in the expense account of that
name, "Retained Earnings" (3100 in the file) in the chart's 3100 Owner's
Draw. An account is its whole path now, matched under the same parents and
of the same type; a number alone never matches, and a number the chart
already uses is dropped with a note; QuickBooks' own names the chart knows
("Inventory Asset" is 1300 Inventory) still match, named in the result; an
account of another type with the same name is created beside it, with a
note. And a second upload of the same lists posted every opening balance
again, doubling them all: a balance an earlier import posted is not posted
again, and the result says how many were left alone.

**From the gate's fourth round** (macOS NEW-128): lists first imported on
an older version, whose matching merged accounts wrongly, and imported
again on this one made the right accounts beside the wrong ones and posted
their balances a second time, the same debt twice. Opening balances come
with a company's first import of the lists; a later import posts none, and
names the accounts it created that carry a balance in the file, for the
person to enter any that are real by hand.

**From the gate's fifth round** (Windows W-6; macOS NEW-129, older): that
note names every account it created with a balance in the file, however
many (it stopped at twelve, "and 15 more", and the rest appeared nowhere);
the list of accounts matched to the chart by a name it knows is whole too.
On the dashboard's A/R Aging bar, the light theme's 31-60 slice printed its
figure in black on a bright orange, which WCAG 2's arithmetic clears and
the eye does not; the slice is a deeper orange now and its figure prints
white.

**From the gate's seventh round** (macOS NEW-130 to NEW-135; Windows W-7
to W-11): a timesheet in QuickBooks' Minutes format imports (0:20 three
times under a total of 1:00 was refused as short: totals are compared in
whole minutes now, and a decimal that is minutes shown to two places counts
as those minutes); a Total the Excel export writes as a formula reads from
the value Excel computed for it, and a Total that cannot be read refuses
the file instead of being passed over; the New Pay Run form's time column
leaves imported time out, and a run with nothing else to pay says the
approved time there came from QuickBooks; the report file input takes
.xlsx; the result names the report it read (by Name by Job, or by Job by
Name); a seam between the aging bar's slices keeps two bands of one
lightness apart; and What's new says the statements changed their order.

**From the gate's eighth round** (Windows W-12, macOS NEW-137, NEW-138):
the Trial Balance and General Ledger name a sub-account by its path and
number too, on the page, in the CSV and in the PDF (they took the
statements' order and printed "6210 Fuel" after a parent with no balance);
and a Minutes-format timesheet opened in Excel or Numbers and saved as
.xlsx, whose durations became times of day (00:20:00), imports.

Schema: five nullable columns on time entries (the import's source and
row fingerprint, billing status, service item, customer or job label),
migration `b1c2d3e4f5a6`. 556 API operations.

### v2.23.3 — Voids that always post, and imported invoices paid once

**Voiding never fails on a long line memo** (#318, PR #319, @Justin-Rezamp).
A reversal writes "VOID: " before each line's memo, so a memo of 295 to 300
characters came out over the column's 300 and PostgreSQL refused the row:
the void answered 500 and the entry could never be voided. The reversal's
copy of the memo is cut to fit (the original keeps its full text), on every
void path, and an in-kind gift's posted memo the same. A journal entry whose
reversal still cannot post is left as it was with a sentence (400 or 422),
and a value the database refuses anywhere answers 422 with a fixed sentence
instead of a 500; the driver's text goes to the log only. Merged as
contributed.

**Invoices the QuickBooks Online import counted as paid twice are
repaired** (#317, @tim-getthehayout). The connector removed in 2.23.2 set an
imported invoice's amount paid from QuickBooks Online, then its payment
import added each payment again: a paid invoice read paid twice with a
negative balance, a partly paid one owed too little, and the aging,
statements and open lists were off (the ledger was right). On the first
start, an invoice the import created whose amount paid, less credits
applied here, is exactly twice what its payments applied gets its paid
amount, balance and status back. Any other invoice is left alone.

**The Interoperability page says QuickBooks Desktop** (#316): its notes
named QuickBooks 2003 Pro, as if IIF worked with that version only.

No schema change. 556 API operations.

### v2.23.2 — QuickBooks Online without the API, and the company file encrypted

**Migrate from QuickBooks Online with its own export.** The QuickBooks
Online path needed each user's own app in Intuit's developer portal, and
keys that reach a real company sit behind Intuit's app questionnaire, an
hour of vendor questions a bookkeeper connecting their own books cannot
answer (@sutehk gave up after two, and said so; the sample company in the
tests is named for them). QuickBooks Online's Export data (the
gear, Tools, Export data) hands every user a zip of Excel workbooks, and
Migrate Data takes that zip as downloaded, or its workbooks, or those saved
as CSV, with no Intuit app at all. The chart comes from the Balance Sheet
and the Profit and Loss, typed by the section each account sits under,
sub-accounts named Parent:Child as QuickBooks writes them and placed under
their parents, banks and cards marked as such. Every transaction in the
Journal, invoices, payments, bills, checks, deposits, transfers and journal
entries alike, posts as a journal entry with its date, type, number, name
and memo, each block checked against the totals the file carries. The
Customer and Vendor lists come across with their emails, phones and
addresses. The General Ledger repeats the Journal by account and is left
alone, as is the Employee list, which the export carries without payroll.
A Trial Balance exported on the cash basis is set aside with a note rather
than read as opening balances, since the Journal is accrual; exported on
the accrual basis it verifies the import. Built against a real company's
export, twenty-four years and 9,510 transactions, every block balanced to
the cent; the repository's fixtures are invented books in that layout.

**The QuickBooks Online connector is gone.** Intuit OAuth, the import and
the export over Intuit's API, the QuickBooks Online page in the sidebar,
the Intuit app credentials under Settings, the eleven `/api/qbo` routes,
the setup guide and the two SDKs (python-quickbooks, intuit-oauth) are
removed. The connector never served an end user (the paragraph above
says why), and the product touted it as working; a dead end is not
shipped. A company file that was connected while it existed is cleaned of
the connection's credentials and tokens on the first start after
upgrading, and keeps what the import made: the documents it created still
void and edit as they did, the item a discount came in on still takes a
negative line, and the mappings table stays (no schema change). On the
Migrate Data page the journals' Type reads "QuickBooks Online export".

**Also.** Migrate Data accepts a zip or an .xlsx for every source (a sheet
is read as CSV), the migration engine reads a figure written as formula
text ("=23683.16"), and a source may name an account's bank kind and
parent. One new dependency, openpyxl.

**Company-file encryption, the plumbing** (#290, PR #311, @grungenut).
The first of the pull requests behind #290, encrypting the company file at
rest. Nothing changes for a company that does not turn it on.

- **The company file can be a SQLCipher file.** The app opens one when its
  key is in hand: the launcher has the key before the "already running"
  check, before the migrations and before the server starts, and hands it
  to each. A migration or a start without the key stops with one sentence,
  never a traceback or SQLCipher's own log lines.
- **Server Edition unlocks from an operator-set credential.** Set
  `COMPANY_FILE_ENCRYPTION_SECRET` where SlowBooks Pro starts, the way
  `PAYROLL_ENCRYPTION_SECRET` is set; the key derives from it the way the
  payroll key does, under its own salt.
- **Settings → Company File Encryption**, administrators only: whether the
  file is encrypted and where the key comes from, and the switch, which
  asks for the company's name typed before it rewrites the file in place
  (SQLCipher's own export). A PostgreSQL company is told that encryption at
  rest is the database host's job.
- **Backups of an encrypted company are encrypted** under the same key,
  and a restore leaves the books in the state they are in, whichever state
  the backup was in.
- The desktop's own key management (a key per installation, wrapped for
  each administrator and under a recovery key) is the next pull request;
  until then a desktop company turns encryption on with the same
  operator-set secret.
- `sqlcipher3>=0.6.3,<0.7` is a new dependency (Windows, macOS and Linux
  wheels, SQLCipher 4.12 linked in). Both installers' smoke tests read its
  version through the frozen bundle, then write and read back an encrypted
  scratch file.

**Also in this release.** The 2.23.1 entry below now names the compose fix
it shipped with (#307). The reader that decides whether a desktop's shared
uploads folder is still needed leaves an encrypted company file alone: it
cannot read one, and the plain-SQLite read it made would have written
sidecar files beside the encrypted file for nothing.

**From the gate's first round** (Windows W-1, W-2; macOS NEW-108 to
NEW-110): a Turn off that could not replace the company file (another
program had it open) left a plain copy beside the encrypted one; it now
tries again for a moment, then says so in one sentence and leaves nothing
behind, and the next start sweeps what an interrupted rewrite left. "The
key comes from COMPANY_FILE_ENCRYPTION_SECRET" where Settings said
"launcher". A wrong key is refused before anything opens the file (it
used to write to it first). The dates of a user's last sign-in and a
token's last use carry their time zone, so an evening in Central time is
no longer tomorrow's date.

**From the gate's second round** (Windows W-3, W-4; macOS NEW-111 to
NEW-117): the Migrate Data page counts the customers and vendors with the
accounts and journals ("Imported 13 accounts, 13 journals, 2 customers and
4 vendors"), says "1 journal" rather than "1 journals", and a dry run
counts what an import would make, so a second upload of the same export
reads "0 accounts, 0 journals, 0 customers, 0 vendors ready to import"
above the note that says why. The engine's "No trial balance file
supplied" note stays out when the dialect set a cash-basis Trial Balance
aside with its own. Chart of Accounts orders accounts without a number by
name, so a sub-account sits with its parent. The guide says how
receivables and payables cross over: the export's A/R and A/P come in as
their own accounts, and the open documents at the cut-over are entered
afterwards against them.

**From the gate's third round** (Windows W-5; macOS NEW-114, NEW-118):
the shell page still carried the connector's sidebar link, which opened
"Page not found", and its script tag, a 404 on every page load; both are
gone. The bank registers, the General Ledger's drill-down and a journal
entry's view name a posting's source in words ("QuickBooks Online
export", "Wave import") instead of its key. Journal Entries lists the
journals a migration posted, every Migrate Data source's and the IIF
opening entry; before, the 13 the export route posted were on no list,
and a drill-down's link opened one over an empty page.

**From the gate's fourth round** (the owner, NEW-119 and NEW-120): the
sidebar's "QuickBooks Interop" entry reads "Interoperability", and so do the
page's heading and its status line; the guides say the same. And the
invoices still open come across: upload QuickBooks Online's A/R Aging Detail
report (Reports → A/R Aging Detail → Export to Excel) beside the zip, and
each open invoice arrives as an invoice with its number, date, due date and
open balance, and each payment not yet applied as an unapplied payment for
what is left of it, so the A/R aging and every customer's balance are right
from the first day. Their postings move the open balance from the export's
own receivable account, where the history left it, to 1100 Accounts
Receivable, and touch no income; that account ends at zero. The report is
checked against the Journal before anything is written, and a difference is
named. Built against a real company's report, every row matched to its
Journal block; the sample's report is invented books in the same layout.
Unpaid bills are still entered after the import.

No schema change. 556 API operations (the two company-file ones added,
the eleven QuickBooks Online ones removed).

### v2.23.1 — Entities keep their class

A QuickBooks file that keeps its entities apart by class (a nonprofit and
two LLCs in one file is the usual shape) lost that coding on every
migration path, so the new books showed income under Uncategorized and
lines under another entity's class (#308, raised the morning after 2.23.0
by an accountant's advice to diff the trial balance and open AR/AP per
entity before switching).

**The IIF import carries CLASS on every block type.** It read the class
for BILL and DEPOSIT blocks only, so an invoice, sales receipt or
estimate whose rows all said North LLC arrived with no class on the
document, its lines or its posting. Every block now takes the TRNS row's
class as the document's and each split row's own class on its line and
its journal line (an estimate's lines carry none, so an estimate takes
the document's), with the header's as the fallback; a block whose lines
belong to two entities imports with each line under its own (it was
refused); and a class the file names that the list did not carry is
created on first sight with a note, as a customer or a job is.

**The report CSV import reads the Class column.** On all four reports it
takes (Transaction Detail for invoices and sales receipts, Deposit
Detail, Check Detail), the header row's class is the document's and each
line's is its own, created on first sight with a note. The column was
indexed and never read.

**The IIF export writes each line's own class.** It wrote the document's
header class on every split row, so a document with a North LLC line and
a South LLC line left with both under North LLC; line-level classes
exist since 2.22.0. The header's class is the fallback for a line without
one. Deposits too, and a deposit's MEMO goes out as it was typed,
without the "IIF Import — " an import wrote in front of its description
(each round trip added another).

**Contributed fixes** (@lEWFkRAD). Migration dry runs refuse a chart, ledger or supplied trial-balance file with no
recognised records, instead of reporting a successful empty import or skipping balance verification (PR #304).
IIF sales receipts keep the deposit account of their own allocated payment when the customer has other payments
on the same day; the latest same-day payment could supply another receipt's account (PR #305). The Sage 50 US
migration accepts the numeric account types the Chart of Accounts List export carries, checked against a Sage 50
2026 sample-company export; a real export rejected all 156 accounts (PR #306).

**Smaller things the gate found.** In the dark theme a green or red amount
read as plain text (the theme's plain-amount rule outranked the color by
loading later), and the success toast kept 2.23.0's green; both carry the
leaf green now, and so do bold and amber figures (the aging tables' totals
and 30+ and 60+ columns, the cash forecast's net). The shared per-line
Class box has a minimum width, so "North LLC" no longer reads "North LL",
and the bill form's line table, the widest, has room for Item, Account
and Cost Code: the dialog opens as wide as the window allows, like the
estimate's and the job cost entry's, so every column shows at rest where
there is room, and the table scrolls sideways in its container where
there is not. Under every scrolling line table there is room for a
classic scroll bar, so "+ Add Line" sits below the bar on a Mac rather
than half under it (the job cost entry had that since 2.18.0). The IIF
import's result ends in one sentence on a line of its own, "3 transaction
blocks in the file: 3 imported, 0 already here, 0 not imported, 0 failed"
(as a label beside a count it wrapped, the count reading as a superscript),
and its toast counts what the panel counts, "Imported 1 class and 3
transactions", rather than a total the panel never shows. The migration dry
run no longer says a ledger had "no records recognised" when its rows
were read and refused one by one for accounts an empty chart does not
list; that sentence names a file only when its parser read nothing. And
docker-compose.prod.yml parses again under Compose 2.40 (#307,
@bracycpa): its two required-secret lines carried ": " inside unquoted
messages, which that Compose read as a mapping; they are quoted, with the
colon gone, and a test parses every compose file in the repo. The
Windows CI skip budget counts the bill form's browser measurement (118).

**A leaf green of our own.** The green that amounts, import results and
the success toast use was the teal-leaning one the QuickBooks palette gave
it, named for that heritage; it is a leaf green now (#257321 in the light
theme, #6cc46a in the dark), named SlowBooks' own, at 5.91:1 on white,
4.86 on a hovered totals row and 7.54 on the dark panel, white reading on
it at 5.91 for the toast.

No schema change. 565 API operations.

### v2.23.0 — Both ways with QuickBooks

Every issue that was open after 2.22.3, in one release.

**Invoices from a QuickBooks Desktop report** (#291). Desktop's own IIF
export is lists only, so a Desktop user's invoices never arrived by IIF,
and the report-CSV path took sales receipts, deposits and checks but not
invoices. The same Transaction Detail report filtered to Invoice now
imports each invoice with its lines (item, quantity, price, tax), its
Customer:Job and its number; open, partly paid or paid by the report's
Open Balance column, with a payment for what was paid; without that column
every invoice comes in open and the import says how many did, and
uploading the report again with the column marks the open ones here paid or partly paid
from it. An invoice is already here when it is the same customer's under
the report's number, as it was numbered here or as the import renumbered
it when that number was taken (QB-1031) — not when any invoice here
carries the number. An invoice's header row posts to Accounts Receivable
and a receipt's to the deposit account, so one file can hold both.

**The IIF export keeps an invoice's job, items and quantities** (#199).
It wrote the customer without the job and split rows with no item,
quantity or price. Per Intuit's own sample import files: the TRNS row
names the full Customer:Job; INVITEM, QNTY, PRICE and TAXABLE sit on the
split rows only, the quantity negative and the price positive on a sale;
the import reads TAXABLE back. On a document in another currency PRICE
is the line's booked home-currency amount divided by its quantity, to the
places the quantity needs, so QNTY × PRICE gives the file's AMOUNT to the
cent at any quantity. Invoices and sales receipts.

**Quantities keep four decimal places.** Every sale and purchase line's
quantity was stored to two, so the IIF import and the report import kept
2.125 as 2.12 (or 2.13), the edit form showed the rounded quantity with a
total cents short, and the export wrote it beside the line's real amount.
Invoice, estimate, credit memo, recurring invoice, bill, purchase order
and vendor credit lines now hold four places (migration e8f9a0b1c2d3), as
unit prices have since 2.17.3; the API and the documents show a quantity
as entered (2.125; 3.00 as before), the forms take four places, a finer
one is refused, and the imports round one with a note, setting its unit
price so that quantity × price still gives the line's amount. **The IIF import names what it does not
take** (#288): a GENERAL JOURNAL, CHECK or other block outside the
dispatch was skipped without a word; Validate now lists each with its
number, type, date, document number and name, the import counts them,
and every parsed block is reported as imported, already here, not
imported or failed.

**Retry-safe payment recording** (#292). A POST that commits and then
loses its response was retried and booked twice. An Idempotency-Key
header on POST /api/payments or /api/bill-payments names the intended
payment: the same key with the same body answers with the first
response, the same key with another body is refused (bodies compared by
their values, so 100 and 100.00 are one amount), a first delivery still
running is refused until it finishes, and every keyed answer names its
key in an Idempotency-Key header. The Receive Payment and Pay Bills
forms send one per submit. One new table, request_keys (migration
d6f7a8b9c0e1).

**Line replacement is audited per line** (#289). Editing a posted bill's
or invoice's lines removed the old ones past the audit hooks; every
replacement now writes a DELETE event for each old bill line, invoice
line and journal line, with its account and amounts, in the same
transaction as the edit — the QuickBooks Online re-import of a changed
sale and an estimate edit included — and each replaced row leaves the
session as it goes.

**Two things said plainly.** The invoice form says that creating an
invoice posts it to the books, Draft meaning not yet marked sent, and the
Create button names that note for a screen reader (#293).
The AI guide on the site, the README and the docs say what stays on your
machine — the company file and the API — and what a cloud-backed CLI's
model sees (#294).

No new API operations: 565. Two migrations (request_keys; line quantities to four places).

### v2.22.3 — The ledger behind the dashboard

Two gaps from a user bookkeeping a bank-fed, journal-entry-heavy company
(#281, @sgwyther-gif).

**Analytics and the AI brief read the ledger.** Expenses by category
summed bill lines on paid bills, and the revenue trend paid invoices, so a
company that reconciles through a bank feed and records the rest as
journal entries saw an empty doughnut and an AI Insights brief with nothing
in it — silently wrong, not merely incomplete. Both now read the ledger:
everything posted to expense and cost-of-goods accounts, and to income
accounts, in the period — bills when dated (paid or not), expenses,
register entries, card charges, payroll and journal entries — as the Profit
& Loss counts them; a voided posting and its reversal net to zero. The AI
tool behind "expenses by category" questions uses the same query. Revenue
by customer stays what it was, invoices and sales receipts dated in the
period and paid in full, because ledger lines carry no customer; the
screen, the PDF and the KPI labels say which basis is which.

**One basis for the headline figures.** The four KPI cards, the PDF's and
the AI brief's revenue, net income and margin are the ledger's for the
period — the Profit & Loss's figures — so the margin is net income over
revenue (the gate found it dividing paid-invoice revenue into ledger
expenses: a company with journal-entry income and no invoices read "Margin
0.0%" and a loss in a profitable month). The margin shows a dash when there
is no revenue. The dashboard payload carries `totals` (`revenue`,
`expenses`, `net_income`, `margin_pct`, `basis`), the CSV export too.
Expense categories carry the account's name, "6100 - Auto & Truck Expense",
on the page, the PDF, the CSV, in the brief and in the AI tool (it was the
number alone). The AI dropdown's **Expenses by category** says its figures
are the ledger's and sits under Financial Reports (it said "vendor bill
expenses"). The PDF heads the revenue trend "Revenue (ledger)". A chart's
figure is drawn on a slice or segment only where ink or white reaches
4.5:1; where neither does, the table has it (the doughnut's red, blue and
purple drew figures at 4.2–4.4:1).

Also from the gate: revenue by customer counts invoices and sales receipts
before sales tax, in home currency — what the ledger booked to income for
each (it included the tax, so it could exceed the ledger's revenue);
DSO is a dash, "n/a" in the brief, when no invoice or sales receipt dated
in the last 30 days has been paid in full — the card's hover and the
brief say exactly that, since a payment received today on an older
invoice is not in the figure (0.0 read as instant collection beside open
invoices); an expense
account that nets to a credit for the period (a refund larger than the
spending) keeps its row and its place in the totals but gets no slice,
which Chart.js would have sized by the absolute value; the revenue trend's
card has a month-by-month table, and a point on the chart's edge or top
keeps its figure, sliding in from the edge or going below the point — and
never on its own line: a figure its line would run through moves to a
corner on its own side, beside the point, or to the other side, and one
with no such place is left off, the table having it.

**A source run's server stops when the launcher is quit** (#283,
@jacilynh). Quitting the desktop app run from source (`python
desktop_launcher.py`) with Command-Q left its server running: the fix for
#52 gave the installed apps' server a watch on the window that started
it, but a source run started its server another way, without that watch,
and the next launch was refused as "already running" until the leftover
process was ended by hand. A source run now starts its server the same way
the installed apps do. And on Windows the server watches its launcher too
(the gate's W-7): a launcher ended from Task Manager, or crashed, left the
server on its port, since the watcher ran on macOS and Linux only and the
window-close cleanup never saw it go; the server now holds a handle on
its launcher and leaves with it, installed or from source.

**Four findings from a static review of the source** (#284–#287,
@johncarterlives), each reproduced in a test before it was fixed. A bill
payment that names no bank now resolves Checking (1000) before anything
is written — a chart without it gets a 409 naming the account, with no
payment, allocations or bill balances left behind (the default lookup
answered None and the payment committed without a journal). A/P aging as
of a date leaves out bills dated after it, as A/R aging always did; a bill
paid since that date is not rebuilt as owed on it — the report is the
current ledger aged, not a reconstruction. A manual journal takes cents:
the API refuses a sub-cent amount, and the posting service rounds every
line to cents before it checks the balance, so a journal that balanced on
paper and not in the ledger's two decimals is refused rather than stored
a cent out. The 1099 summary and the 1099-NEC / 1096 totals leave voided
bill payments out, as the A/P aging already did.

**A receipt attaches to a journal entry.** `/api/attachments` whitelisted
eight record types and not `journal_entry`, though a journal entry is
sometimes the only right record of a real transaction — an owner paying a
business expense personally, credited to equity, which an Expense cannot be
(it is paid from an asset or liability). The journal entry's view carries
the same Attachments block as an expense's.

No schema change. 565 API operations.

### v2.22.2 — Thirteen quick wins

Thirteen enhancements from Grok's feature exploration of 2.22.1 on
2026-10-11 — read-only, against the code and a sandbox company — filed
as #254–#266 and built one branch and PR each. A patch, not a minor: each
is a small turn on something already there.

**AI Insights lists each provider's models from the provider** (#254). The
app no longer carries a list of models to keep current: with a key
entered, the picker asks the provider (Anthropic, OpenAI, Groq, Gemini,
xAI, Cloudflare, a worker or a custom endpoint) and offers what it
answers, chat models only; Refresh models asks again, and a model is
kept with the key it was chosen for. A request with no model chosen says
so rather than guessing one.

**Write off small balances** (#255). On the A/R Aging report, "Write off
balances under…" lists the open invoices whose balance is under an amount
as of the report's date; one click writes them all off, each to its own
credit memo, and says which were skipped and why (void, already paid, the
balance changed since it was listed). Write Off on an invoice — in its
row and its view — no longer needs a setting.

**The credit limit holds through the API** (#256). An invoice, or an
estimate converted to one, that would take a customer past the limit is
refused with a 409 naming the limit and what would be owed, as the screen
already did; the same request sent again with `allow_over_credit_limit`
goes through, and the forms do that after asking. A sales receipt is paid
on the spot and never refused. An edit is checked only when it raises
what is owed or changes the customer.

**W-9 on file** (#257). A vendor says whether its W-9 is on file; the
vendor's page shows it, the 1099 report carries a column and names the
vendors still missing one.

**Reconcile faster** (#258). Mark all, Mark through a date and Clear all
tick or untick every line of a reconciliation at once, lines after the
statement date never among them. **A rule from a statement line**
(#259): on a line in To review, Rule… opens the bank-rule form with the
payee as the pattern and the chosen category filled in; saved, the rules
run over the queue.

**A deposit slip** (#260). Save PDF and Print on a deposit: the account,
the date, each payment with who it was from and its check number, and
the total; a void deposit's slip says VOID, and a void deposit's view no
longer offers one. **Items to reorder** (#261): a filter on the Items page
showing what is at or under its reorder point, with the reorder point
and how short.

**Cancel a time-off request** (#262). A pending or approved request can
be cancelled from the HR page; an approved one puts back exactly what the
approval took — the hours that were in the bank (an approval can overdraw
it to zero) and the relief's dollars, through a reversing journal — and
stays on the list as cancelled. A request whose dates have passed asks
first. The approval now records what it drew (`hours_drawn`,
`dollars_relieved`); a request approved by an earlier build has neither,
and its cancel assumes the request's own hours. On the portal an employee
withdraws their own request while it is still pending; an approved one is
the employer's to cancel, and the page says so.

**Form history** (#263). Tax Forms gains a history of every W-2, W-3, 940
and 941 generated — what, when, by whom, its hash. Check re-figures the
form from today's books through the same hash the form wrote and answers
in a sentence: still matches, or no longer matches because the pay runs
behind it changed; a voided pay run in its period is said. A W-2 whose
employee is gone stays listed and says so. The hash printed in a form's
footer can be looked up. `document_audits` records who generated a form
from here on; `/api/document-audits` is admin-only, like the rest of
payroll.

**Alt+B for a bill, Alt+E for an expense** (#264), under the rules the
other shortcuts follow — by the key's place, so Option-B works on a Mac
though it types "∫"; never while typing in a field or over a form being
filled in. The toolbar button each entry shortcut stands for announces
it: "Enter Bill (Alt+B)" on hover, "(⌥B)" on a Mac, and
`aria-keyshortcuts` for a screen reader.

**The figure on the bar** (#265). Every bar, slice and point on the
dashboard's and Analytics' charts carries its figure as text on or beside
the mark — past a bar's end, in a slice, above a line's point — so the
color is not the only way from a mark to its amount; a label that would
land on another is left off, and the table under each chart has every
figure. The dashboard's own aging bar and monthly revenue bars say theirs
too.

**Landmarks and skip links** (#266). The invoice, bill and journal-entry
forms are form landmarks named by the dialog's title, each opening with
"Skip to the line items" as its first stop, which lands the keyboard on
the first line with the focus ring showing; a dialog still opens on its
first field, never on Void or Delete. The chart of accounts is a
navigation landmark with "Skip to the account filter" first. The
accessibility statement's open list is down to one item.

Two schema migrations: `b4d6f8a0c2e4` (the PTO request's `cancelled`
status and the draw columns) and `c5e7a9b1d3f5` (`document_audits.username`).
The Windows CI skip budget counts the deposit slip's real-PDF test (116).

### v2.22.1 — Claude's current models

**Claude's request follows Anthropic's current API** (#251). The request
SlowBooks sent carried a temperature of 0.3, and Anthropic's Claude Sonnet
5.5 migration guide says "on Claude Sonnet 5.5, a non-default value returns
a 400 error". Sonnet 5.5 has been SlowBooks' default Claude model since
2.18.2 and Claude the default provider, so on that model every Claude
request was refused, the Test button's included. Claude requests now send
no temperature. Claude from the 5 line on thinks before it answers, out of the
answer's token budget, so those models get the 8,192-token ceiling OpenAI's
reasoning models have, billed only as used, and any model that thinks first
gets three minutes to answer instead of one. A reply that stops at the limit
says so, and a refusal says the model declined. In a tool-calling analysis,
Claude's turn goes back exactly as it came, its thinking included, and every
tool call is answered by the id Claude gave it.

Run against a live key on the release build: Claude Fable 5.1, Opus 5.5,
Sonnet 5.5 and Haiku 5.5, Anthropic's current models and now the four the
menu offers, each pass the Test button and AI Insights, as does the legacy
Haiku 4.5, and on Sonnet 5.5 a predefined analysis and a tool-calling
question answer correctly. The request 2.22.0 sent is refused by Sonnet 5.5
with "`temperature` is deprecated for this model".

**A bill's class, job, tax rate, vendor, number or currency can be changed on
its own** (#250). `PUT /api/bills/{id}` with only those fields, such as
`{"class_id": 3}`, failed with a 500: an edit that re-posts the journal
without resending the lines handed the stored lines to code that reads
request lines. The stored lines now re-post as they are, each keeping its
fund's default function or its own. The Mac QA agent found it tagging
existing bills to a class through the API.

**Docs** (#252). `docs/features.md` says which AI providers have run against
a live key: Groq at v2.0.0; OpenAI corrected in v2.17.1; Claude brought up to
date and run live here; the others built to each vendor's API and
unit-tested. It replaces a "verified April 2026" that meant the endpoints
were looked up, not run.
Expenses are void-only by design, voided and entered again, and the docs now
say so beside Bills, with the Expenses API.

**From the release gate**, five older things the Mac QA agent found:

- **A saved AI key goes only to the provider it was entered for** (NEW-46).
  One key was stored whatever the provider, so picking another provider and
  pressing Test sent the first provider's key to the second: OpenAI was sent
  an Anthropic key. The key now carries its provider; another provider has
  no key until one is entered for it, and switching back finds the saved key
  again. A key saved before 2.22.1 belongs to the provider that was chosen
  when it was saved, read from the audit log, so a key the old behavior
  left under another provider is not sent there either. Where the log has
  no such save, a vendor's own key prefix (sk-ant-, xai-, gsk_, AIza) says
  whose it is; failing that, the key goes to no provider and Settings asks
  for it once. AI Insights and the analyses now say which provider has no
  key, as Test does, and Test's save updates the page's "(saved ✓)" at
  once (the gate's second round).
- **Edit Bill shows a taxed bill's tax and its own total** (NEW-47): a
  $35.42 bill ($33.73 + 5% tax) opened as $33.72.
- **The purchase forms round a half cent up**, as the server does
  (NEW-48): 2.5 × $13.37 showed $33.42 and saved $33.43. Bills, purchase
  orders and vendor credits.
- **Claude's menu offers Anthropic's current models** (NEW-49): Fable 5.1,
  Opus 5.5, Sonnet 5.5 and Haiku 5.5, in place of the legacy Haiku 4.5.
  Sonnet 5.5 stays the default; a saved Haiku 4.5 is kept, shown as Custom.
- **A green amount passes AA on every row** (NEW-50): Analytics' A/P aging
  TOTAL was 4.36:1 on the totals row's tint in the light theme.

No schema change. 555 operations.

### v2.22.0 — Connected

The last three releases each built one edge of the same graph — classes,
reports, drill-downs and the pages behind them — and left the rest of it
unbuilt. A survey of the code found fourteen missing links; this release
builds them all, deep links first.

**Every report view has an address** (#237). `#/reports/profit-loss?start_date=…&end_date=…`,
`#/reports/account-transactions?account_id=…&class_id=…&from=general-ledger`,
a class's own P&L, the by-class grid: a reload, a bookmark or Back
reproduces the view with its period and filters. A change inside a view
(period, filter) rewrites the address in place; opening another view (a
drill-down, a class column, a document from a drill-down) adds a history
entry. Browser Back returns to the view left and closes the one being
left; every "Back to …" button goes back through history when that is where
it came from, however deep the chain (each pushed entry records where it
was pushed from), and otherwise opens the view. A drill-down from a class's
P&L says "Back to Profit & Loss — <class>". The dashboard's "Full P&L" and
"Full Balance Sheet" open the dated report; saved reports open through the
same addresses. A date or period in a pasted address that isn't one is
ignored and said so; names `Object.prototype` has aren't reports.
`docs/dev/report-views.md` says how a view gets an address.

**P&L by Class you can scroll, jump, choose, save and export** (#231, #232,
#233). The grid opens in the wide dialog and scrolls sideways with the
Account column and the header frozen; "Go to class" (type to find it),
‹ Prev / Next ›, ←/→, Home/End and Enter move through the columns, and a
live status line names the column. It saves as PDF (landscape, paged past
eight classes) and CSV (the grid, or one row per account and class for a
pivot) and as a saved report; the Profit & Loss PDF and CSV take `class_id`.
`class_ids`, `show=active` and `include_empty` choose the columns; a subset
says "Filtered: n of m classes shown — these totals are for the classes
shown, not the company", with the company's Net Income beside it, and a
subset that names no column says so with "Show every class".

**A class's P&L is a report** (#235): period picker, a class picker with
‹ Prev / Next › that walk the grid's columns for the dates, Save and export,
"Back to P&L by Class" on the report's period; its drill-downs come back to
it. The by-class subtotal cells open it. A "P&L Unclassified" card on the
Report Center is this report pointed at Uncategorized.

**P&L by Job** (#242). `GET /api/reports/profit-loss-by-job` (+ PDF, CSV):
every P&L account down the side, a column per job with "No job" first,
`customer_id` to narrow to one customer's jobs, the same chooser and the
same filtered contract; column totals equal the plain P&L. An amount opens
the lines behind it (the drill-down and the register take `job_id`, 0 = no
job); a job's heading opens the job page on the report's dates with a way
back. Job Profitability's rows do the same now, and its "No job" row opens
P&L by Job on that column (#245).

**Classes have a page** (#234). `#/classes` lists every class with its
income, cost of goods, expenses and net for a period (Active / Archived /
All; every class together is the P&L, and a filtered list says what it
totals). `#/classes/<id>`: Overview with the class's P&L account by account,
its net income and share of the company's, and links into its P&L and into
the by-class grid landing on its column; Transactions with every posted line
tagged to the class across every account, each opening its document; the
fund fields in nonprofit mode. Uncategorized and archived classes have
pages; rename and archive stay in Settings. Classes are in the global
search. New: `GET /api/classes/activity`, `/api/classes/{id}`,
`/{id}/summary`, `/{id}/transactions`.

**Class on the General Ledger and the register** (#236). The ledger shows
the Class column its CSV already had and takes Account and Class pickers;
`class_id` on the route applies to the lines and to the balance brought
forward under the same test, on the CSV and PDF, the drill-down and saved
reports; a filtered ledger says so. The bank and card register takes
`start_date`, `end_date` and `class_id`, shows the balance brought forward
when dated, and keeps the account's whole balance beside a class-filtered
running balance.

**The Chart of Accounts opens the register** (#240): bank and card
accounts to their register, every other account to its drill-down for this
year; a filter box on the chart (its count announced); accounts in the
global search by number or name.

**Every report row goes somewhere** (#239). A/R Aging, Income by Customer
and the Job Profitability customer cell open the customer's page; A/P Aging
and the 1099 Summary open the vendor's; Trial Balance and Cash Flow accounts
open the drill-down for the report's dates; a Fund Balances row opens the
fund's own P&L. The drill-down says "Back to <report>" for every report that
opened it, and Back puts the keyboard back on the row it left.

**Entity pages open their reports** (#238). The customer page gets a
Reports row — Statement (PDF) in business mode, Income by Customer, A/R
Aging, Job Profitability for that customer's jobs — and the vendor page A/P
Aging, the 1099 Summary (for a 1099 vendor) and the default expense
account's register, each on this year to date with the row picked out. Job
Profitability for one customer says so and labels its total as that
customer's. The customer page's invoice rows open the invoice (they opened
the Invoices list). The customer and vendor pages have addresses,
`#/customers/<id>` and `#/vendors/<id>`, so Back from one of those reports
returns to the page.

**A drill-down you can re-date and re-scope** (#241). It runs through the
period shell: dates change in place, a Class and an Account select in its
toolbar, Previous / Next through the accounts of the report it came from;
Payee, the void badge, cleared (✓) and reconciled (R), a "Balance brought
forward" line and a period total; a line with no document opens its journal
entry; "Add to Saved Reports…" works. Every `source_type` the app posts
links to its document — job costs, pay runs, credit memos, in-kind gifts,
releases, allocations, the void and edit postings, adjustments,
depreciation — and a test enumerates the posting sites so a new one can't
ship unlinked.

**Class on every line, and a warning** (#243). The per-line Class cell is
drawn for every company that has a class of its own (it was nonprofit-only),
and invoice lines get it in both modes, so one bill can split across two
classes. A company setting, *Warn when a transaction is saved without a
class* (`class_warn_blank`, off by default): on, every document form with a
class picker starts with no class chosen and asks before saving with none
on the header or a line.

**Not built, by decision: a Balance Sheet by Class.** Customer payments,
bill payments, transfers, payroll runs, sales-tax payments and opening
balances carry no class, so every balance-sheet column but a class's own
net income would read Uncategorized and the report would mislead, as
QuickBooks' does. The class page's net income is the honest figure;
nonprofit mode's Fund Balances already covers funds. In the same spirit,
`BillPaymentCreate` no longer accepts `class_id` or `job_id`: both were
accepted and silently dropped (a bill payment has no class column and Pay
Bills offers none); a body carrying them is refused.

**Also:** "Job Cost Entry" is "Grant Cost Entry" in nonprofit mode (the
new route's label); a job in the by-job chooser, picker and headings has one
name; every amount in the plain and per-class P&L CSVs has two decimals.

**From the release gate's first round** (macOS NEW-23–NEW-41, Windows W-1, W-2
— every one fixed, the older ones included):

- **Back, within the app** (NEW-30). The desktop window has no Back of
  its own, and some hops (a report's row to a customer's page, a class's
  page to its P&L, the chart to a register) have no "Back to …" button. A
  ← button in the toolbar, with ⌘[ on a Mac and Alt+← elsewhere, goes back
  through the app's history, and is lit only while an app page is behind
  (the router's own record, not `history.length`). Over a plain form (New
  Invoice, Edit Customer) it is inert, so no half-typed form is lost to
  one key; over a report, a document or a page it is live.
- **Dialogs and the keyboard** (NEW-25, NEW-32, NEW-33). Tab inside a
  dialog reaches every control, buttons and links included, on every
  browser and whatever the Mac's keyboard setting: the dialog moves focus
  itself in the order the browser would. Escape in a date field leaves the
  field (after its calendar), and the next Escape closes the dialog, so an
  unsaved invoice is not lost to one key (on Chromium and Windows the
  native picker swallows the first Escape, so a date field takes two). No
  dialog opens with focus on Void or Delete; one whose first control undoes
  something takes focus itself and reads its title.
- **The Alt shortcuts work from a Mac keyboard** (NEW-41; W-6 from the
  second round): Option-D, N, P, Q and H go by the key, not the "∂", "˜",
  "œ", "˙" Option types — and no Alt letter fires while typing in a field,
  on any computer (on Windows the plain letter was let through, and Alt+N in
  a bill's Description opened New Invoice in its place), nor do N, P, Q and
  H over a form being filled in, from any of its controls, so a half-typed
  bill stays; ⌘K finds, as Ctrl+K does, from the search box too.
- **A closed report gives its address back** (NEW-23). Closing a report
  (Close, ×, Escape) leaves the page under it on the bar, so the app's
  refreshes, a reload or Back no longer reopen it; the same for a
  customer's or vendor's page. The app's own moves keep the address: a
  customer's page comes back after an edit or a new invoice from it, and
  an invoice opened by its address comes back marked sent.
- **Dates in an address** (NEW-24, NEW-35; W-3, W-4, W-5 from the second
  round). A date that is not one shows the date the report used in its box,
  and a day the month does not have (2026-02-30) is not one; From after To,
  typed or in an address, is refused with a note and the dates before it are
  kept — typed into the Classes list, a class page, a register or the job
  page as into a report ("From (…) is after To (…) — kept …", the boxes put
  back, the address untouched); a register's and a job page's address drop a
  refused date, and a job opened from the list starts on Job to date, not on
  the last job's period.
- **The grid's chooser** (NEW-26, NEW-28, W-1). A chosen class or job with
  no activity in the period is no longer drawn as a column of zeros unless
  "Show … with no activity" is on; when nothing chosen has activity the
  grid says so, with "Show every class"; the note names the empty chosen
  ones (a few, then "and n more") and the chooser's count is of its ticks.
- **Saved Reports** (NEW-27) lists each report by its own title and the
  class, job or account it was saved on.
- **The exports say what they are** (NEW-29, NEW-34): a class's P&L CSV
  reads "Class: X only, not the company total", and a class's General
  Ledger CSV names the class on its preamble and its brought-forward rows.
- **A class's share** (NEW-31) is a percentage only when both nets are in
  the black; otherwise the company's figure is said beside the class's.
- **Drill-down lines** (NEW-40) read "Expense #2220", "Bill payment #3",
  "Journal entry #2224": the app's words, numbered by the document the
  link opens, not by its vendor.
- **Named for its line** (NEW-37): a line's Class (and a nonprofit's
  Function) cell is "Class, line 2", as the cells beside it. **Reachable
  rows** (NEW-38): the customer page's invoice numbers and payment dates,
  and the vendor page's bills and payments, are links. **Announced**
  (NEW-39): the drill-down's "3 of 23: 1000 - Checking" is a status.
- **A job is its customer's** (NEW-36, older than this release). The Job
  picker narrowed its list only when the hidden select got focus, which
  the type-ahead never gives it, so an invoice could carry another
  customer's job and P&L by Job counted it there. The picker lists the
  customer's jobs the moment the customer is chosen and clears a job that
  stops matching; the API refuses another customer's job on every customer
  document (invoice, sales receipt, credit memo, estimate, recurring
  schedule, in-kind gift; the header's and each line's) with 400 "Job X
  belongs to a different customer than this invoice — clear the Job field
  or pick one of this customer's", and a job that does not exist with 404;
  an edit that touches neither customer, job nor lines saves as it is, so
  old books are not blocked; a copy (convert, duplicate, a recurring run)
  carries only the customer's jobs and says what it left off; a job
  carried by documents can't move to another customer; a converted
  estimate posts each line's job as create does. The QA fixture seeds each
  invoice's job from its own customer's.
- Tests: the bakery's books fixture lives in `conftest.py`, so the six
  report-link tests run on Windows and macOS CI (W-2).

**From the gate's second round** (macOS NEW-42–NEW-44, Windows W-3–W-7; the
dates and shortcuts ones are in the lines above):

- **Back looks like a button** (NEW-42). The toolbar's ← was a bare gray
  glyph that got its border on hover alone, and dimmed it looked the same, so
  with a card open it read as unusable. It is a bordered gold button reading
  "← Back" in both themes while there is somewhere to go, muted and
  borderless when there is not; its edge clears 3:1 against the bar.
- **The keyboard's place is visible** (NEW-43). Links and buttons had no
  focus style of their own, and WebKit draws none on a link with the Mac's
  keyboard navigation off. Every link, button, checkbox, radio and file
  picker draws a 2px gold ring on keyboard focus, in both themes, the gold on
  a halo of the theme's own ground so it clears 3:1 against whatever it meets
  — the toolbar (where the gold is deeper and clears the bar by itself), a
  dialog's title bar, a table's header row, a line of running text — read off
  the screen as the macOS gate reads it; a mouse click draws none. A sidebar
  link draws it inside its edge; a table's last row draws it whole; the
  grid's and the search results' own rings win; the P&L by Class grid brings a
  cell out from under its frozen header and Account column; Settings scrolls
  a control clear of its save bar; the skip link moves focus to the page's
  content instead of showing "Page not found". A dialog's title bar is 4px
  taller, to give the × room (WCAG 2.4.7, 1.4.11).
- **Every field keeps a field's own focus style.** A list's search box and
  filters, a line item, a type-ahead box, Budgets' cells, Settings' lists, a
  page's Notes and a report's pickers and dates look and focus like a form's
  fields, in both themes: none is white in the dark theme, none draws the
  browser's ring, a dark date field's calendar icon is light, and with the
  system's high-contrast colors a focused field draws the system highlight.
- **Cards open from the keyboard.** The Report Center's cards, Banking's
  account cards and the dashboard's bank cards were a click alone; each is
  a link now: Tab reaches it, Enter or Space opens it, and Back returns to it.
- **A page's Notes box saves only a change** (NEW-44). The customer's and
  the vendor's Notes saved on every blur, so a Tab through the page wrote the
  company file and an audit entry each time and turned a note never written
  into "". Only a change is saved, once — leaving the box again before the
  save is back sends nothing more; a space added alone is no change, and a
  note of spaces is none.
- **Back puts focus back on the row left** (W-7). Chart of Accounts → a
  register or a drill-down, a drill-down's line → its document, every report
  or page row that opens something, and a customer's or vendor's report links
  come back with the keyboard on the row or link left — after a mouse click
  too, which on a Mac does not focus a link; a ⌘/Ctrl-click that opens a new
  tab notes nothing.
- **Wide tables scroll sideways** in their box instead of being cut off (at
  the desktop app's 900px minimum a list's last column could hide its
  buttons); every table, the line-item tables and the pay run included, has
  8px of room below it (and at its right end where it scrolls) for a
  focused control's ring; a wide table with no controls in it (Benefits'
  rates) is a Tab stop the arrow keys scroll.

**From the gate's third round** (macOS NEW-43 again, NEW-45):

- **The ring shows on a Mac after a click too** (NEW-43). WebKit counts
  focus moved in script as the keyboard's — and draws the ring — only when
  the focus before it was the keyboard's, and a dialog's Tab is moved in
  script; so in a dialog opened with a click, Tab moved with no ring to
  see. Focus the app moves because of the keyboard now asks for the ring
  outright: Tab inside a dialog, Back's return to the row left, a disabled
  Previous/Next handing over.
- **⌘K waits for the dialog** (NEW-45). Over an open dialog, ⌘K (Ctrl+K)
  moved focus to the search box under its overlay, and the hits opened
  behind the dialog where they could be neither read nor clicked. Over a
  dialog it does nothing now; close it, then search.

No schema migration. 555 operations.

### v2.21.0 — Three things you'd reach for

A user who knows QuickBooks clicked a vendor, an account in the General
Ledger and a past bill, and nothing happened. None of the three was broken;
none of the three existed. Now they do.

**A vendor's own page** (#223). Click a vendor in the Vendors list for the
mirror of a customer's page: contact, terms, 1099 status, the default
expense or COGS account, notes you can edit in place, what's owed, its bills
with status and balance, its bill payments, and any credits not yet applied.
A bill, payment or credit opens from it; Enter Bill, Pay Bills and Edit are
on it. The row's own Edit and Make Inactive keep working. Nothing new on the
server: the page reads what the API already served.

**Edit a posted bill** (#225), the way an invoice is edited: the header
(vendor, dates, terms, number, memo) and the lines (item, account,
description, quantity, rate, job, class, cost code, billable). The journal
keeps its identity and is re-posted, so Accounts Payable, the vendor's
balance, the aging and the trial balance follow. The rules: a bill can't be
edited below what's already been paid (void the payment first); a voided
bill can't be edited; the closing date applies; a posting in a completed
reconciliation takes words but not amounts. An inventory line's receipt is
reversed at its original cost and the new quantity received, so stock on
hand and average cost stay right. `PUT /api/bills/{id}` is the 546th
operation. Edit is on the bill's row and in its view, not on voided bills.

**The General Ledger drills down** (#224). An account's name in the report
opens that account's register for the report's dates, as the P&L and
Balance Sheet already did, with a way back to the ledger.

**Also:** a contrast-sweep fixture dated a permit to 2026-10-06 so it would
read "Expires soon"; from 2026-10-07 it read "Expired" and the sweep failed
on main. The date is worked out from today now (#229).

No schema change. 546 operations.

### v2.20.1 — A quieter start

Both from @stevenmirabito.

**The release notes show once per version** (#220). The start-up splash
opened on every page load: the licence terms recorded their acknowledgement,
once per licence version per browser, but the what's-new panel never did, so
the whole splash came back each time, with "OK" instead of "I understand".
The notes now record the version they showed, the same way the terms do, and
the splash opens at start only while something on it is new. With both seen
it's hidden before first paint. About still shows the whole splash any time.
Nothing moves to the server and the licence's acknowledgement is untouched.
Steven reported it, reproduced it on Server Edition and mapped out the fix;
this is his "keep localStorage, add a second key" alternative.

**The sign-in and setup screens no longer link to each other** (#219, by
Steven). The app already opens the right one from the server's own status,
and each link only led somewhere that bounced straight back: the sign-in
screen's "First time? Set up Slowbooks" opened a wizard whose only possible
answer was "Setup is already complete on this server", and the wizard's
"Already set up? Sign in" wanted a password that does not exist yet. Each
screen's 409 already hands the reader over to the other when it turns out
they belong there.

No schema change. 545 operations.

### v2.20.0 — Tidy lists, classes in detail

**Inactive records out of the way** (#210, asked for by Ryan of Cimarron Site
Services). Customers, Vendors, Items & Services, Employees and Jobs showed
every record, inactive ones dimmed, so a list was just as long after a
cleanup, and making a record inactive meant Edit, untick, Save.
- Each list has **Show: Active / Inactive / All**, Active by default, and
  remembers the choice.
- **Make Inactive / Make Active** sits beside Edit on every row. An inactive
  record keeps its history and leaves the pickers, as before.
- It asks first where hiding could hide money: a customer or vendor with an
  open balance (it names the amount), or an employee, who isn't included
  in new pay runs while inactive.
- A read-only sign-in doesn't get the buttons; the employee ones are the
  administrator's. On Jobs, Status now covers job status only.
- API: `inactive_only=true` on the five list endpoints.

**P&L by Class in detail** (#213). It was one row per class with five
totals, and you couldn't see what made them up.
- It now lists every income, COGS and expense account down the side with a
  column per class and a total, and still ties to the plain P&L.
- Click an amount for the transactions behind it, in that class; click a
  class's heading for its own Profit & Loss. Both have a way back.
- API: `class_id` on the P&L and on the account drill-down; P&L by Class
  adds `accounts`. The General Ledger carries each line's class, and its CSV
  gains a Class column, last.

**Expense or COGS** (#214, from D#212). The vendor's "Default Expense
Account" read as expense-only, though it has taken cost of goods accounts
since 2.18.0. The vendor's and item's fields now say "Expense or COGS", and
every purchase account list groups Cost of Goods Sold first, then Expenses.

No schema change. 545 operations.

### v2.19.0 — Type to find it

**The pickers search as you type**, as QuickBooks' do. Type part of a name
into a customer, vendor, item, account, employee, job, class or fund picker,
or any list of 15 or more, and the list narrows to what matches: "harb"
finds Harbor Light Bakery, "6500" finds 6500 Rent or Lease. Every word typed
has to appear in the name; names that start with it come first, and the
matching part is in bold. Enter, Tab or a click takes the highlighted name,
Escape backs out, and a name typed in full is taken when you leave the box
(#207).
- "+ New Customer" and "+ New Vendor" stay in the list. Chosen after typing
  a name that isn't there, the quick add opens with that name filled in.
- A required picker left empty stops the save with "Choose one from the
  list." A read-only sign-in sees the pickers locked, as before.
- Screen readers hear each picker by its label (#198), how many names match
  as you type, and the highlighted one. The list follows the WAI-ARIA 1.2
  combobox pattern, and its text meets AA contrast in both themes.
- Behind the box the picker is still the same `<select>`: every form reads it
  as before, and whatever changes it shows in the box.

**Windows builds pin pythonnet 3.2.0** (#208), the library pywebview's window
runs on. pywebview asks for it unpinned, so 2.18.1 was built on 3.1.0 and
2.18.2 on 3.2.0; every build now gets the version the gate ran.

No schema change. 545 operations.

### v2.18.2 — Every field says its name

**A screen reader says what each field is.** Most forms put a label beside its
field without tying the two, so a screen reader said "combo box" where it
should have said "Customer", and a grid of inputs (a budget, a batch of
payments, opening balances) had no names at all: in 2.18.1, 495 fields on 22
of 53 pages and 625 in 91 of 125 dialogs had no name a screen reader could
say (#198). Every field has one now, wherever a page or dialog draws it:
- a form's label is tied to its field, so clicking the label also puts the
  cursor in the field, and a required field is read as required rather than
  as "star";
- a label written just before its field ("Deposit To:", From and To) is tied
  to it;
- a field in a table is named from its column and its row: the row's
  first words where it has some ("Jan, 6500 Rent or Lease", "Payment,
  1001"), else its line ("Qty, line 2");
- a checkbox that starts a row says what ticking it does ("Pay invoice
  1001", "Pay Lena Ortiz", and on the reconcile screen "Cleared", with the
  line's date, payee and amount);
- fields with the same label in different parts of a screen are in groups
  named after their headings, so a screen reader can tell them apart: New
  Customer's Billing Address and Shipping Address, each Settings section
  (PayPal, Square and QuickBooks Online each have an Environment), and the
  four tax forms' Year;
- the few fields with nothing beside them to borrow from (the status and
  other filters, file choosers, the job page's period) are named where
  they're drawn;
- a field whose only words are its placeholder, like the search boxes and
  a quick add's Email and Phone, takes them as its name. Chromium read
  placeholders as names already, but WebKit, and so VoiceOver on the Mac,
  doesn't.

A browser test sweeps every page, every dialog, the reconcile screen and a
nonprofit's own pages for a field with no name, a field named only by its
placeholder, and two fields with one name in one group.

**An import that hit errors says so.** The QuickBooks Interop page ended every
import with a green "Imported 0 records" and "Import complete", even when the
only result was an error in the red box below. An import that comes back
with errors now shows a red "Imported N records, M errors: see the list
below", and the status bar says "Import finished with errors" (#197). The
report-CSV import on the same page did the same, and is fixed too.

**Claude and Grok come first in the AI provider list** (Settings → AI
Insights) and in the sentence above it, side by side, as the docs and the
website list them (#200). An install that hasn't chosen a provider starts on
Claude; a saved choice is kept. Claude's models move to the current
generation: Opus 5.5, Sonnet 5.5 and Haiku 4.5, with Sonnet 5.5 the default
(it was Sonnet 4.6). A model you saved before is kept, shown as Custom.

**Docs.** The accessibility statement (`docs/accessibility.md`) describes
2.18's contrast work and how it's checked; `docs/development.md` counts the
app's 64 page routes.

No schema change. 545 operations.

### v2.18.1 — Names from QuickBooks come across clean

**A name QuickBooks had put in quotes kept them.** QuickBooks writes a field
that holds a comma inside double quotes (`"JONES, BOB"`, `"99,250.02"`) and
a quote mark within one twice. The IIF import kept the quotes as part of the
value, so a customer or vendor whose name has a comma was listed with quote
marks around it. They come off now (#195, @TheLocalW).

**ALL-CAPS names can come in as normal capitalization.** Many QuickBooks
users typed every name in capitals. When a file has names in ALL CAPS,
**Validate** now shows a few of them as they would import and offers
**Change ALL-CAPS names to normal capitalization**: `BOB JONES` becomes
`Bob Jones` and `ACME TOOLING, INC.` becomes `ACME Tooling, Inc.`, with
initials, legal forms and web addresses kept as they are written
(`CVS Pharmacy`, `Wells Fargo Bank, N.A.`, `Amazon.com`). It is off unless
you tick it, because no word list knows every initialism a business uses,
and the examples are your own names, so you can see first. It covers
customer, vendor and account names; item names are kept as typed, since
they are often part numbers, and nothing already in your books is renamed.
From @TheLocalW (#195), who also added `tools/clean_iif.py`: for source
installs, it writes a cleaned copy of an export with the same rules.

Fixed in review, before it shipped:

- The renaming reached the list rows but not the transactions that name
  them: a bill for `ACME TOOLING, INC.` could not find the vendor imported as
  `ACME Tooling, Inc.`, and an invoice or payment for `BOB JONES` made a
  second customer. A name is now rewritten everywhere the file uses it.
- Re-importing a list that an earlier version had imported made a second copy
  of every ALL-CAPS name. **A name in a file now matches the customer, vendor
  or account already in your books whatever its case**, as QuickBooks treats
  names, box ticked or not; `ACME CO` beside an existing `Acme Co` used to
  make a second one. So a transactions file imported after its lists finds
  every name, however it spells it. Item names still match exactly.
- The list of initials held ordinary words ("BANK OF AMERICA" read "BANK of
  America", "NEW YORK LIFE" read "New YORK Life") and read a bank's `NA`
  (National Association) as "N/A". Initials beside a full stop, `&` or `/`
  keep their capitals (`N.A.`, `AT&T`, `A/R`), and `MCDONALD'S` reads
  `McDonald's`.
- `tools/clean_iif.py` keeps a file's Windows line endings and a Windows-1252
  file's encoding.

**A line posted to a sub-account imports.** QuickBooks names a sub-account
by its path (`Automobile Expense:Gasoline`) on a transaction, while the list
import keeps it under its own name with its parent linked, and the path was
never looked up: every bill, invoice or deposit line posted to a sub-account
was refused as "account ... not found". The path finds it now, in any case.
One under a different parent is not taken: a line for `Automobile:Gas` is
still refused rather than posted to `Utilities:Gas`. Re-importing a list also
counted each job already there as a customer imported; it doesn't. Both
turned up while testing the samples for this release, and predate it.

**A second import says what it skipped.** Importing the same file twice adds
nothing, rightly, but the result counted only the bills, deposits and sales
receipts it skipped, and labelled the count "imported": "Duplicates skipped:
1 imported" for a bill, an invoice and a payment (both QA agents, 2.18.1
gate). Every document type counts what it skips now, shown as "Already here,
skipped". A payment for a customer who isn't in the books, and an invoice or
estimate with no customer name, vanished without a word; each is an error
naming the document now.

**The permit form's format note covered the boxes above it** (#194,
@cnbarry1). On Add Reseller Permit, the state's note under State and Permit
number (for Washington, "9 digits…") was drawn over both boxes, and a click
on their lower part landed on the note. It has a row of its own now, and a
longer note wraps within it.

**API.** `POST /api/iif/import` takes a form field `retitle_names` (default
false). `POST /api/iif/validate` reports `caps_names` and up to six
`caps_name_examples` (`{name, becomes}`), and the import result reports
`names_changed`. 545 operations, unchanged.

No schema change.

### v2.18.0 — Around the ledger

Two of the QA agents each started a brand-new company and ran it for a day
as its owner would, through the screens: skytech on Windows (a sign shop,
771 recorded steps) and macbase1 on macOS (a bakery). Every figure was
checked by hand against the ledger. The ledger held — every trial balance
balanced and every account they rebuilt matched to the cent. What they found
was around it: figures that were never kept up to date, postings a person
couldn't see, flows that couldn't be finished from the screen, and tax forms
mapped wrong. Seventy-four findings between them, sixty-eight once the
overlaps were merged, and this release fixes every one — along with
twenty-nine more that fixing them turned up. The release gate's own run
found more, fixed here too — the largest, that companies on one desktop
shared their uploaded files. And @Sciumo's QuickBooks Online work (#192)
and a longer reach for SimpleFIN bank feeds are in it.

#### Money that was wrong

**Pay Sales Tax never worked.** Every attempt was refused with "date: Input
should be None" — a field named `date` hid the date type. It records the
payment now, and only from a bank or credit card account (the list used to
offer Accounts Receivable and Inventory).

**Tax paid to a supplier reduced the sales tax owed to the state.** A
purchase order started at the company's *selling* tax rate, and turning it
into a bill debited that tax to Sales Tax Payable, netting it against the
tax collected from customers. macbase1's bakery collected $59.57 and Pay
Sales Tax offered $0.33. Tax on a purchase is now part of what the purchase
cost: it is spread over the bill's lines, to the cent, and posts with them.
Purchase orders start at no tax. *If your books were entered on an earlier
version,* the Sales Tax report now names the supplier tax sitting in Sales
Tax Payable and gives the one journal entry that moves it.

**Purchases with no account were booked as advertising.** A bill line with
no account fell back to account 6000, which the standard chart names
Advertising & Marketing — a bakery's flour and a sign shop's panels. A line
now posts where someone said: the account on the line, the item's, or the
vendor's default; a line none of them names is refused with a sentence
saying what to choose. Enter Bill has an Account column, To Bill asks for an
account per line, and cost-of-goods accounts can be chosen for vendors,
expenses and card charges.

**Schedule C counted expenses as income.** Lines 10, 13, 15, 17 and 18
contain "Line 1", and a substring test moved office expense, depreciation,
insurance and more into gross income. Lines are matched exactly now, the
mapping follows the standard chart, and cost of goods lands on line 4. Net
profit equals the P&L.

**Customer and vendor balances always read $0.00** — on the Customer Center,
the customer page, the Vendor list and both CSV exports. They are worked out
from the open documents and unapplied credits whenever they're shown.

**Money a customer paid could disappear from view.** Receive Payment didn't
apply a payment to anything unless each amount was typed by hand, and the
leftover could never be applied later; A/R Aging ignored it and disagreed
with the balance sheet. Typing the amount now fills the invoices oldest
first; leaving money unapplied is a choice with its own box; a customer's
credits are listed on Receive Payment, the customer page and the payment,
with Apply; and A/R Aging, Income by Customer and the dashboard all tie to
account 1100. Foreign-currency invoices count at the amount the ledger
booked.

**Foreign-currency money is counted at what the ledger booked.** A/R Aging,
A/P Aging, customer and vendor balances, statements, Income by Customer, the
analytics charts and the assistant all count a EUR invoice at its booked
dollars, and every aging report now equals its control account. A
foreign-currency invoice can be paid from Receive Payment, which offers the
currency and asks for the rate on the payment date (it could only be paid
through the API).

**A deposited payment could be voided out from under its deposit,** driving
Undeposited Funds negative — even after the deposit was reconciled. A
deposit now records the payments it took; a payment in a deposit can't be
voided until the deposit is, and never once it is reconciled. Deposits can
be voided from Make Deposits.

**Adding a bank feed could count the opening balance twice.** The statement
balance was posted even when the account already had it. It is now compared
with the books: equal posts nothing, different asks before posting only the
difference.

**Email All Overdue said "Sent 2 statements" when nothing went out,** and
counted draft invoices as overdue. It counts what was sent and names who
didn't get one. Collection letters had the same fault.

**Time tracking couldn't be used.** Entries showed 0.00 hours, saving landed
on "Page not found", draft entries could never be approved, and a pay run
from approved time paid an hourly employee $0.00 without a word. All fixed;
a pay run that would pay someone nothing is refused and names them, and the
W-3, 940 and 941 count only employees who were paid.

**The Cash Flow statement put customer receipts under Investing** and
supplier and payroll payments under Financing. It is built the standard way
now, from net income, and its net change equals the change in cash.

**A pay stub didn't add up.** An Oregon employee's stub listed the state
income tax twice, the company's own share of some state premiums appeared
as the employee's deductions, and the year-to-date column was guessed from
the labels: Total Deductions read $548.53 where $404.06 was withheld. Every
line now adds up to what was withheld, each line has its own year to date,
and the stub says "OR Income Tax".

**A typed exchange rate could be replaced.** Choosing a currency looks up
the day's rate; a rate typed before that answer arrived was overwritten a
few seconds later, and the invoice booked at the looked-up rate without a
word (850 EUR at a typed 1.10 posted as $968.80). A typed rate is kept.

**Tax forms produced nothing in the Mac app.** W-2, W-3, 940, 941 and the
New-Hire Report open in the viewer as invoices do. The 941 works lines 5a–5d
from the rates and puts the rounding difference on line 7.

#### Each company's files, in its own company file

**Companies on one desktop shared their files.** Every company wrote its
logo, attachments, employee documents and waiting receipt scans into one
folder, and nothing in a file's name said whose it was. A second company's
logo printed on the first company's invoices; its invoice 1 "receipt.pdf"
replaced the first company's, and deleting it left the first with nothing;
its employee #1's W-4 opened from the first company's employee #1; an
updated W-4.pdf replaced the original; a deleted document stayed on disk;
every company's dashboard listed every company's pending scans; and a
backup carried none of it. A company's files are now kept in its own
database: a backup carries them, a second file with the same name is a
second document, and deleting one deletes its bytes (overwritten, not left
in the file's free space).

- Upgrading copies each company's files in from the shared folder the first
  time the company opens on 2.18. Nothing there recorded whose a file was,
  so a copied logo or attachment says it came from the folder earlier
  versions shared (upload it again if it isn't yours), and a file that
  wasn't there is named, without a download or a size. The shared folder
  is left where it was until every company on the install has been opened
  on 2.18; then an administrator can remove it from Settings → Files from
  earlier versions, and a document deleted in the app leaves no old copy
  behind.
- **Security.** The shared folder was published at `/static/uploads/`,
  which needs no sign-in: on a Server Edition, `--serve-lan` or Docker
  install, anyone who could reach the server could fetch a company's logo,
  attachments and employee documents (W-4s, I-9s) at addresses that were
  easy to guess. Nothing is served from it now; a company's files come
  from signed-in routes. A read-only sign-in could also download an
  employee's documents through the attachment routes, and a bookkeeper
  could delete one; employee documents are now reached only through the HR
  routes, which are the administrator's. And any sign-in could download a
  backup, which is the whole company, sign-in password hashes included:
  only an administrator can now.
- **Employees' portal links** were kept in the company file as issued, so a
  copy of it, or a backup, held every employee's working link, and a link
  signs in as that employee, the bank account their pay goes to included.
  A link is now kept as a digest the portal checks and a copy encrypted
  with the payroll key, which is kept outside the company file. Links
  already sent keep working, and Copy Link still shows them.

#### Purchases

- Bills and purchase orders have Save PDF and Print; purchase orders have a
  View; a bill lists its payments, each with View, Print Check and Void.
- A bill takes its vendor's terms and a due date from them; bills made from
  a PO before this release get the due date their terms give.
- The PO, bill and vendor credit forms show line amounts and totals as you
  type, fill an item's cost when it's picked, and won't save at $0.00.
- Prices to four places on bills, purchase orders, vendor credits and items
  ($0.045 a box).
- A vendor can be made inactive. An expense, a bill payment or a pay run
  that would overdraw a bank account asks first.
- A/P Aging is in home currency, nets vendor credits and bill-payment money
  not yet applied, and equals account 2000.

#### Sales documents

- Credit memos and recurring schedules fill an item's price and show a
  total; credit memos start at the company's tax rate (or the credited
  invoice's) and have View, Save PDF and Print.
- A document that adds up to $0.00 asks before it saves, and a no-charge
  invoice starts Paid (a recurring schedule for $0.00 is refused).
- Duplicating an invoice keeps its currency, rate and job; changing an
  invoice's or estimate's customer or rate re-totals its tax.
- Foreign-currency invoices say which currency they're in, on screen, in
  lists and on the PDF.
- Settings' invoice prefix, next invoice number and invoice footer are used.
- Converting an estimate makes today's invoice, due by the customer's terms,
  addressed to the customer.
- Addresses print without a dangling comma, and with the country abroad; the
  invoice header no longer wraps dates and terms, a statement's dates and
  totals stay on one line, and a negative amount prints "-$10.00", not
  "$-10.00".
- Email Invoice fills in the customer's email and thanks them once.
- A due date before the invoice date, or a schedule ending before it starts,
  is refused.
- A counter sale needs no customer (Walk-in Customer). Unit prices take four
  decimal places. Saving past a customer's credit limit asks first.
- **Tax rates take four decimal places** — New York City's 8.875%, or
  7.0625% — on every document and in Settings, and are kept exactly: the
  forms took two, and a rate was stored to four places of the fraction, so
  8.875% became 8.88% ($88.80 on $1,000 instead of $88.75). The forms now
  work tax out to the cent exactly as the server saves it (a purchase
  order at 8.25% on $102.00 showed $8.41 and saved $8.42), and a purchase
  order whose only change is its rate re-totals. A default saved earlier
  with more decimals shows rounded to four instead of holding back Save
  Settings.

#### Customers, payments and statements

- Receive Payment lists draft invoices too, and no longer offers Print Check
  for money received. An invoice shows the customer's credit with Apply
  Credit.
- The customer statement is one list in date order, each line describing its
  document.
- Income by Customer shows sales before tax, with tax in its own column.
- Customers get the company's default terms, a Tax exempt box and an Active
  box; a negative credit limit is refused.
- Make Deposits names each sales receipt and check.
- Batch Payments, Receive Payment, Pay Bills, the credit screens and the
  credit-limit check see every open invoice and bill; they read only the
  newest 500, so once a company had more, an older unpaid one never
  appeared (#191). Every list page that shows only the newest (Invoices,
  Bills, Estimates, Sales Receipts, Credit Memos, Purchase Orders,
  Payments, Vendor Credits, Payroll) says so and offers Show all, and a
  bank account's review queue shows every line waiting.
- Receive Payment and Apply Credit name an Apply amount that is more than
  its invoice's balance, instead of reading "Fully allocated" while the
  save is refused.
- The dashboard's A/R Aging card shows the report's own figures — the
  buckets, credits not yet applied, and a total equal to Total Receivables
  — and an invoice counts as overdue only while something is owed on it.

#### Banking and the books

- Reconciliations go forward only; Finish says what's out of balance; a
  completed reconciliation has a report and PDF.
- A category picked in the bank review list is kept; Add all categorised
  uses it.
- Bank CSV import reads any file with a date, a description and an amount,
  and asks which column is which when it can't tell.
- The register shows bill payments' check numbers, keeps its place on
  refresh, and every line opens its document (deposits and bill payments
  have views of their own).
- Registering a fixed asset posts its purchase (paid from an account, on a
  bill already entered, or owned before the books began); salvage above cost
  is refused.
- An unbalanced journal entry says by how much, in dollars, and a journal
  entry can no longer be voided twice.

#### Payroll and tax forms

- Each employee on a pay run has a Stub PDF naming the company and the
  employee; the Employee column stays in view while the table scrolls, and
  an Other column makes every row add up to Net.
- Tax forms, pay stubs and the New-Hire Report save under names that say
  what they are and whose (W-2_2026_Lena-Ortiz.pdf, 941_2026_Q3.pdf,
  Pay-Stub_2026-10-01_Lena-Ortiz.pdf). Onboarding offers the New-Hire
  Report as its PDF, not raw data.
- A vendor marked "1099 Vendor: Yes" reaches the 1099-NEC and 1096, which
  the Tax Forms page now prints.
- The Sales Tax report nets credit memos and checks itself against Sales Tax
  Payable, and says how much old supplier tax lowered that balance.
- SSN last 4, pay rate and work state are checked, in words.
- A garnishment order is ended, not deleted: End order stops it being
  withheld and keeps its record.

#### Settings, sign-in and backups

- Settings refuses a tax rate outside 0–100%, a next number that isn't a
  whole number, and the like, in words; Save Settings stays in reach and
  leaving with unsaved changes asks first; the closing date shows whether
  one is set, clears in one click (on the Mac too), and says what is saved
  rather than what is typed.
- The closing-date override password is asked for and works; five wrong
  passwords lock it for ten minutes, and the fifth answer says so.
- A new company opens on setup with its name filled in; the unlock screen
  names the company and, in the desktop app, offers "Choose a different
  company →" from the moment the app starts (the Mac app's first screen
  never had it).
- Backups are named for their company, listed per company, and can be
  restored from Settings — with a safety copy first and a second question
  for another company's backup. After a rename, Restore names the company
  as it is now, and restoring an older backup renames the company list's
  entry at once.
- An opt-in setting asks for the password each time SlowBooks Pro starts.
- A sign-in belongs to the company it was made in. A session signed in to
  one company opened another signed in, that company's own password never
  asked, when the app was pointed at it from outside or a Switch company…
  failed to sign out; it now asks for that company's password, and Switch
  company… stops if signing out fails.
- A refused form says what to fix in a sentence, not validator text, and a
  message stays long enough to read (three seconds for a few words, more
  for more, at least six for an error; hovering holds it, a click closes
  it).
- A read-only sign-in isn't offered what it can't do. Edit, Mark Sent,
  Void, Duplicate, file choosers and every other write are hidden on pages
  and in dialogs, where the server refused them after the form was filled
  in; Settings, Quick Entry and Batch Payments show locked, with a sentence
  saying why; Payroll and HR opened by their address say they are the
  administrator's, and the Audit Log that it isn't open to a read-only
  sign-in; Alt+N, Alt+P and Alt+Q say it is read-only. It can read
  an invoice's payment link but no longer makes one, and leaves Settings
  without being asked to save.
- The company logo is the administrator's to change, like every other
  setting, and Settings can remove it.
- A bookkeeper isn't offered the administrator's controls either, which
  the server refused after the form was filled in: Settings shows the
  company settings locked, with "Company settings are changed by an
  administrator."; backups, new company files, and connecting to,
  importing from and disconnecting from QuickBooks Online say they are the
  administrator's; Migrate Data says so from the sidebar on. The AI
  Insights settings are the administrator's now too: the key is a
  company-wide credential, and the endpoint receives the dashboard's
  figures.
- Opening an email template in Settings no longer saves the whole page:
  its Edit button submitted the Settings form, saving an administrator's
  unfinished edits behind the editor.
- **Docker: saved passwords survive an upgrade.** With no settings key
  configured, the key for saved passwords and API keys lived inside the
  container, so recreating it for an upgrade made a new one: every saved
  secret stopped decrypting, and every page that reads the settings failed.
  The key now comes from `PAYROLL_ENCRYPTION_SECRET`, which a Docker install
  keeps in `.env`. A secret that can't be decrypted reads as not set (what
  uses it stops, and nothing is let through without it), and Settings names
  each one and where to enter it again.
- **Docker: Create Backup works.** Every backup on a Docker install failed
  with "Permission denied", and so did every logo and attachment upload,
  since 2.0: the volumes docker compose mounts were created owned by root,
  and the app runs as a user of its own. The image now gives them to that
  user, and an existing install's volumes, left empty by those failures,
  take the right owner when 2.18 starts.
- A disabled button looks disabled (it drew at full color and did
  nothing), and the QuickBooks Online page says why Import is unavailable.

#### Import, export, lists and search

- Every CSV export opens correctly in Excel (UTF-8 byte-order mark) and
  writes money to the cent ("-20.00", not "-20.0"); the IIF export is
  written for QuickBooks (Windows-1252), at home-currency amounts, a sales
  receipt goes across once, and a blank state or ZIP is left out rather
  than written as "None".
- Re-importing our own export no longer creates `'=HYPERLINK…` duplicates; a
  CSV row is checked like the form, and blank terms take the company
  default.
- One active item per name; items can be made inactive; the item form offers
  only income accounts, and no nonprofit accounts in a business company —
  whose chart no longer starts with 4400 In-Kind Contributions (it is added
  when a company becomes a nonprofit).
- Account numbers are digits. Search finds documents by amount. Read-only
  sign-ins see no "+ New" buttons.
- Report PDFs print the company name as written; Save PDF files documents
  under Documents and reports under Reports, named once, and a download
  named after a customer keeps its accents.
- The toolbar's Home, Quick Entry and Reports move the address with the
  page, so Back and the sidebar link of the page you left work; a form
  dialog keeps every field in view beside a very long customer name, and
  the Estimate form's line table fits the dialog at 1280 wide.
- Desktop app: the PDF window has **Open in** your PDF app and **Show in
  folder**; the IIF export and file attachments save instead of failing or
  opening as text, and an attachment you open is saved with the documents,
  not the reports; upload and import refusals read as sentences.

#### QuickBooks Online (#192, @Sciumo)

- **Journal entries and posted ledger activity import.** Import from QBO
  now brings journal entries, and the posted activity of QBO's accrual
  General Ledger (purchases, deposits, transfers, invoices, payments and
  journals), each validated as a balanced entry before a batch posts and
  rolled back whole if any fails. The two paths share their mappings, so
  nothing posts twice, and an invoice or payment that is already a posted
  SlowBooks document is not posted again. A foreign-currency journal
  balances in its own currency and converts the way the rest of the books
  do. Imported journals are listed on Journal Entries and linked from the
  bank registers. Sales receipts keep each line's item, quantity and rate
  (they arrived as one amount at rate 0.00, in 2.17 too), and invoices and
  receipts bring QBO's sales tax: each line's taxable flag and the rate, or
  QBO's tax amount where no single rate reproduces it, kept through an
  edit.
- **Changes on either side.** Anything the import brought in voids and edits
  here like any other document: SlowBooks reverses the import's entry, an
  edited invoice posts its own (and brings its imported payments with it),
  and a later import leaves it as it is here. A transaction edited or voided
  in QuickBooks Online (or a journal deleted there) is brought up to date on
  the next import; one that can't be — a closed period, a reconciled line,
  an invoice paid here past QBO's new total — is named in the log and
  skipped, and never stops the rest.
- **A live import log.** An import runs in the background with a log under
  the controls — every query, check, posting, skip and error, with the
  document and account it concerns, an Errors filter, elapsed time and
  counts — that survives leaving the page. One import runs per company;
  a restore waits for it; the books stay writable between its steps; and
  it works when the Docker image runs several worker processes. An idle
  page with no import reads as ready, not "Connection interrupted".
- **Connecting from the desktop app** opens Intuit's sign-in in your
  browser. **When the redirect can't reach SlowBooks,** an administrator
  can complete the connection by pasting Intuit's callback address (or the
  code and Realm ID from Intuit's OAuth Playground). Starting an import or
  a connection is administrator-only.
- **Discounts and bundles.** A QBO discount comes across on its invoice or
  sales receipt as a line on a Discount item that posts to QBO's discount
  account, with tax worked out before or after it as QBO had it; a bundle
  comes across as the lines of its items. Exporting such a document back
  sends QBO a discount, not a negative sale, and a Discount item's line
  takes a negative price on the invoice form.
- **Exporting keeps QuickBooks Online up to date.** A document sent from
  here that changes here is updated in QBO on the next export, and one
  voided here is voided there; sales receipts go as QBO sales receipts;
  each line carries its tax code, and several discounts go as QBO's one
  discount with a note. Export no longer sends back QBO's own documents
  (after an import it sent QBO's sales receipts back as new invoices and
  payments, counting each sale twice) or anything voided here before it
  went. Records an earlier release sent are left as they went.
- **Paging and inactive accounts.** Every entity imports all its pages;
  inactive QBO accounts come in inactive; QBO bank and card accounts get a
  Banking identity; a subcustomer mapped to a job resolves through its
  parent.

#### Invoices and bank feeds

- **Show company logo on invoices** — in Settings and on the invoice form,
  on by default; it governs the invoice PDF, Print and the emailed PDF
  alike (#192). Only an administrator can change it.
- **Fetch older history** reaches a SimpleFIN feed back 3, 6 or 12 months —
  as far as the provider keeps (the SimpleFIN Bridge about 90 days,
  BankSync a year) — in 85-day slices the Bridge accepts, skipping what is
  already imported (#181, tested with BankSync by @cnbarry1).
- The update notice stays on for desktop installs; `SLOWBOOKS_UPDATE_CHECK=0`
  in `.env` turns it off. Stripe's own SDK telemetry is off.

#### Accessibility

- Text meets WCAG AA contrast in both themes everywhere it is drawn: every
  page, 142 dialogs, the sign-in and setup screens, pop-up messages and the
  PDF window. Muted text, the status bar, buttons, badges, notes and the
  colors pages wrote in by hand now come from theme colors that pass; the
  look is the same, a shade darker or lighter only as far as AA needs.
  Semi-transparent text is measured as it is painted, and charts' lines,
  bars and color keys meet 3:1 in both themes (the light theme had the dark
  theme's bright colors, as faint as 1.5:1). This clears the contrast list
  the macOS release gate had carried for several releases.

#### For API clients and agents

- `POST /api/bills`, `POST /api/vendor-credits` and PO convert-to-bill: a
  line with an amount and no account (none on the line, the item or the
  vendor) is a 400; convert-to-bill takes an optional `lines: [{line_id,
  account_id}]`.
- Tax on a bill, PO→bill or vendor credit no longer touches 2200.
- An invoice, credit memo, duplicate or estimate conversion that adds up to
  $0.00 is a 409 (`code: zero_total`) unless the request sends
  `allow_zero_total: true`; a recurring template for $0.00 is a 400.
- 422 responses carry a plain `message` on each error.
- A payment, batch line or credit-memo application reaches only its own
  customer's invoices; a batch payment is in the home currency.
- New: `GET /api/bills/{id}/pdf`, `/api/purchase-orders/{id}/pdf`,
  `/api/credit-memos/{id}/pdf` (and `/print-preview`); `POST
  /api/payments/{id}/apply`; `GET /api/customers/{id}/credits`; `GET
  /api/deposits`, `POST /api/deposits/{id}/void`; `GET
  /api/banking/ledger-balance`; `PATCH /api/banking/transactions/{id}`;
  `POST /api/fixed-assets/{id}/post-purchase`; `GET
  /api/banking/reconciliations/{id}/report` (and `/pdf`); `GET
  /api/deposits/{id}`, `GET /api/bill-payments/{id}`; `POST
  /api/backups/restore` now reachable from Settings; `GET` on the
  W-2/W-3/940/941 PDFs; `POST /api/deductions/garnishments/{id}/end` (DELETE
  is a 405); `POST /api/qbo/import-runs`, `GET
  /api/qbo/import-runs/latest`, `POST /api/qbo/connect-manual`
  (administrators); `POST /api/simplefin/sync` takes an optional
  `{"history_months": 1-24}`; `GET` and `DELETE /api/uploads/logo`, `GET
  /api/uploads/logo/{id}`, `GET /portal/logo`, `GET
  /api/settings/unreadable-secrets`, `GET`/`DELETE /api/uploads/legacy`.
  545 operations.
- A company's files are served from its database: an attachment's
  `file_path` is `stored_files/<id>`, attachments and employee documents
  carry `from_shared_folder` and `missing`, and `POST /api/uploads/logo`
  answers with the logo's address (`/api/uploads/logo/<id>`).
  `/static/uploads/` is a 404. The generic attachment routes answer 404 for
  an employee document and refuse a record type that takes no attachments.
- Administrator-only (403 otherwise): downloading a backup, uploading or
  removing the logo, `PUT /api/analytics/ai-config` and its `/test`, and
  `POST /api/qbo/disconnect`. `GET /api/payments/payment-link/{id}` from a
  read-only sign-in is a 403 for an invoice with no payment link yet.
- A session signed in to another company is a 401 (`/api/auth/status`
  answers `authenticated: false`); sign in to this one. An attachment or
  employee document the upgrade found missing has `file_size: null`.
- New: `GET /api/settings/unreadable-secrets` names the saved secrets no
  key on the install decrypts. `GET /api/uploads/legacy` (administrators)
  says what the folder earlier versions shared still holds and which
  companies still need it; `DELETE /api/uploads/legacy` removes its files,
  or answers 409 naming those companies. `GET
  /api/employees/{id}/portal-token` answers `portal_token: null` with a
  `note` when the link's stored copy can't be decrypted (the link still
  works).
- Income by Customer `total_sales` excludes tax (new `total_tax`);
  `/api/checks/print` takes `bill_payment_id` only.
- A document `tax_rate` is a fraction kept to six places (8.875% is
  0.08875) and comes back that way; a NaN or Infinity anywhere in a request
  is a 422, not a 500.
- `GET /api/invoices` and `GET /api/bills` take `open_only=true` (what can
  still be paid or credited, filtered on the server; page with `skip`);
  items carry `is_discount`.
- `GET /api/auth/status` has `desktop`; `GET /api/system` has
  `update_check_enabled`; CSV money columns are written to the cent;
  tax-form, pay-stub and New-Hire Report PDFs have descriptive file names.
- The QBO per-entity import routes (`POST /api/qbo/import`,
  `/api/qbo/import/{entity}`) are for API clients; the page uses the
  background import.

#### What you'll notice after upgrading

- A bill line with no account (and none on its item or vendor) is refused
  instead of booked to Advertising — give your vendors a default expense
  account.
- A pay run that would pay someone $0.00 is refused and names them; approve
  their time or leave them off.
- Account numbers are digits; a customer CSV's terms must be ones the form
  offers.
- **If your books were entered on an earlier version:** the Sales Tax report
  shows any supplier tax an older release posted to Sales Tax Payable, and
  the entry that corrects it; bills made from a purchase order get their due
  dates; deposits made earlier are matched to the oldest waiting payments,
  so Make Deposits may list different waiting lines for a company with a
  partly deposited batch.
- Total Receivables on the dashboard is the A/R Aging total as of today, so
  an invoice dated in the future isn't in it until its date.
- A tax rate with more than two decimals sent through the API before 2.18
  was stored rounded to four places of the fraction on PostgreSQL; those
  documents keep the rounded rate (SQLite files kept the full rate, and it
  now reads back as sent).
- A company's logo, attachments and employee documents move into its
  company file the first time it opens on 2.18, so the file and its backups
  grow by their size. A logo or attachment marked as copied from the shared
  folder may be another company's: upload yours again. A receipt scan
  waiting to be attached when you upgrade isn't carried over (scans expire
  after a day); scan it again.
- **Docker:** keep both volumes mounted when 2.18 first starts. Any files
  in `slowbooks_uploads` are copied into the database (your database
  backups carry them from then on), and `slowbooks_backups` becomes
  writable, so Create Backup works. If you saved an email password, payment
  keys, a QuickBooks Online connection or a bank feed, copy the settings key
  out of the running container before upgrading
  (`docker compose exec slowbooks cat /app/.slowbooks-master.key`) and put
  it in `.env` as `SETTINGS_ENCRYPTION_KEY=...`; otherwise Settings asks for
  them again after the upgrade.
- A bookkeeper can no longer change the logo or the AI Insights settings,
  disconnect QuickBooks Online, or download a backup.

#### For developers

- The test suite runs in a data folder of its own: it never reads the
  machine's companies or the checkout's `.env`, and writes nothing into
  `app/static`. #192's node test suites run under pytest.
- A browser test signs in read-only and visits every page and dialog
  beside an administrator; any write it is offered fails the test.
- A write control a read-only sign-in can't use is marked `data-write`
  where it is built.
- `python -m app.services.encryption rewrap` also re-encrypts the saved
  settings when their key is derived from `PAYROLL_ENCRYPTION_SECRET`.

#### Schema

Six migrations: sales line prices to four places, deposits remember their
payments, purchase and item prices to four places (which also gives old
PO-made bills their due dates), document tax rates to four places of a
percent, each company's files in its own database, and employees' portal
links kept as a digest and an encrypted copy. An existing company file
upgrades when it opens.

### v2.17.3 — Payments land on the right account

**Pay Bills paid one vendor's bills with another vendor's payment.** The
screen lists every vendor's open bills, and sent all the ticked bills as one
payment to the first bill's vendor. On the QA company, ticking a CPA's bill
and a supplier's recorded one 5,638.26 payment to the CPA that also marked
the supplier's bill paid; the vendor balances, the check register and the
1099 figures were all wrong from then on. Pay Bills now makes one payment
per vendor, and asks you to pay one vendor at a time when you enter a check
number, since one check cannot pay two vendors.

**A payment pays down its own customer's or vendor's documents only.** A
customer payment could be applied to another customer's invoice (#189,
@Bit-Sage), and the same was true of applying a credit memo, a batch payment
line, and a bill payment to another vendor's bill. Each returned success and
reduced the other party's balance. All four now refuse with a message naming
the document and write nothing; a batch with one wrong line is refused whole.
Vendor credits already checked this.

If you paid several vendors at once from Pay Bills in an earlier version,
look at those bill payments themselves (Vendor Balances look right, because
every bill was marked paid): a payment to the first vendor may cover bills
that belonged to others. Void it and pay each vendor separately.

No schema change.

### v2.17.2 — Editing an invoice keeps its job costing

**Saving an invoice from the edit screen stripped its job costing.** An edit
rebuilt the invoice's ledger entry by a separate route from creating one,
and that route dropped the job, class and cost code from every line of the
entry; the invoice form, which has no cells for them, never sent the
per-line values back either. Revenue quietly left the job-cost reports each
time an invoice was saved. On the QA company, re-saving all 960 invoices
unchanged took their ledger lines from 565 job and 875 cost-code tags to
none. Both halves are fixed: an edit now posts through the same code as a
new invoice (#187, @Bit-Sage), and the form sends each line's job, class
and cost code back. The same 960 re-saves now keep all 565 and 875, and the
trial balance does not move.

Where it showed: **Job Cost Detail**, which splits a job's revenue by cost
code — one of the QA company's jobs went from seven cost codes to a single
*uncoded* line on 2.17.1. Job Profitability, which files a line under the
invoice's own job when the line has none, kept reading correctly for
invoices that carry their job on the header, which is why the loss was easy
to miss.

**An edited invoice posts the way a new one does** (#187). A foreign-currency
invoice's edit posts at its exchange rate — it posted document-currency
amounts to the home ledger before; changing the invoice date moves its
ledger entry with it, subject to the closing date; and a total can no
longer be edited below what has already been paid. Paid and partly-paid
follow the payments.

**API.** `PUT /api/invoices/{id}` with `status: "void"` is refused with a
message naming `POST /api/invoices/{id}/void`; an empty `status` is refused;
a requested `paid` or `partial` on an invoice whose payments say otherwise
is not applied.

No schema change.

### v2.17.1 — OpenAI works again

**AI analysis with OpenAI failed on current models** (#185, @Sciumo). OpenAI's
reasoning models — the gpt-5 line, including SlowBooks' default
`gpt-5.4-mini`, and the o-series — refuse `max_tokens` and any temperature
but their default, so the request was rejected before it ran, the Test button
included. OpenAI is now sent `max_completion_tokens`, and no temperature for
its reasoning models. Grok, Groq, Cloudflare and custom endpoints send what
they always sent.

**Room to think.** A reasoning model spends hidden reasoning out of the same
token budget as its answer, so the 1,024 tokens that suit every other
provider could run out before the answer began. OpenAI's reasoning models get
a ceiling of 8,192 — billed only as used — and a reply that stops at the limit
with nothing written now says so, instead of "empty response (body shape
unexpected)".

No schema change.

### v2.17.0 — Your ledger, in a spreadsheet

**Trial Balance and General Ledger save as a spreadsheet and a printable
file** (#179, @cnbarry1); Profit & Loss and Balance Sheet, which already
printed, gain the spreadsheet. Each report has *Save CSV* and *Save PDF*
buttons. The files hold the figures on the screen: the trial
balance with debit, credit and net per account and totals that agree; the
general ledger with every posted line, a balance brought forward, a running
balance, the kind of document each line came from, and a period total per
account whose net equals that account's trial balance line. Balances read
in each account's natural sign, the way the balance sheet shows them: an
asset or expense is debit minus credit, a liability, equity or income account
credit minus debit, so a payable you owe and income you earned read positive.
Amounts are
written as plain numbers, so a spreadsheet sums them without a conversion
step; text cells keep the formula guard every other export has. The on-screen
general ledger gains the same running balance and brought-forward row.
Exporting reads the books and writes nothing.

**Bank feeds from any SimpleFIN provider** (#181, @cnbarry1). SlowBooks has
always followed the claim URL inside a setup token, wherever it points, as
long as it is HTTPS and not a private or local address; the Banking page and
the setup guide named only bridge.simplefin.org. They now say any SimpleFIN
provider works.

No schema change. An existing company file opens with no upgrade step.

### v2.16.3 — The Docker image starts again

**A freshly built Docker image failed to start.** SQLAlchemy 2.1.0, released
this week, makes a plain `postgresql://` address use the psycopg 3 driver; the
image installs psycopg2, so the app could not import and the container exited.
Anyone building the server or Docker install from scratch since the release
was affected, on 2.16.1 and 2.16.2 alike. SQLAlchemy is pinned below 2.1, the
version every release has been tested on; moving to 2.1 will be its own
release. v2.16.2 was tagged past the red check that showed this — a miss in
the release process, and the Linux QA lane now builds the image from nothing
every time.

The desktop apps use SQLite and are unaffected by the Docker fault.

**The What's New box on the splash reads in the dark theme.** It had the
light panel the licence block had before 2.15.0 and was never given a dark
one: 2.34 : 1 in dark, now 11.95 to 15.23, measured in a rendered browser.
Found by the macOS lane and reproduced at the window by the owner.

No schema change.

### v2.16.2 — Tax-exempt customers, wider amounts, and two forms put right

**The estimate's line items line up with their headings** (#176, @cnbarry1).
The header read Item, Description, Cost code, Cost, Qty while the cells
underneath ran Qty, Cost code, Cost — so the quantity sat under *Cost code*
and the cost code under *Cost*. The cells follow the header now; picking an
item fills its standard cost as the line's cost, blank if it has none and
yours to overwrite; the item select keeps a readable width; and the form
opens wide, its table scrolling sideways when the window is narrower still.

**The Job Cost Entry dialog shows all of its cost lines** (#174, @cnbarry1).
Eleven columns in a 700-pixel dialog whose table hid its overflow: the
Bill? column and the remove button were cut off with no way to reach them,
and the selects had shrunk to a few characters. The dialog opens as wide as
the window allows, the table scrolls sideways when that is still not enough,
and every control keeps a readable width. Any dialog with a wide table can
ask for the same with `openModal(title, html, { wide: true })`.

**Hosting your own books on a cloud server has a guide**, `docs/cloud-hosting.md`
— one VPS, Docker, a proxy with a real certificate, backups off the box, and
what the setup does and does not give you. On the way, the production
compose file now passes `TRUST_PROXY_HEADERS` into the container, so the
proxy trust the TLS guide describes takes effect under Docker.

**A customer marked non-taxable pays no sales tax on any line.** The
exemption only filled lines that left their tax flag unset, and every sales
form sends each line's Tax box, defaulted from the item — so a reseller or
exempt customer billed from the window was charged tax. Invoices,
estimates, recurring templates and sales receipts all honor the customer
now, and the forms clear and disable the Tax boxes and say why. Found by
the Windows lane on this release's gate. Documents already saved keep the
tax they were saved with; check any open invoice to a reseller.

**A new document built from an old one gets the customer's current tax.**
Converting an estimate, duplicating an invoice and running a recurring
template copied the source's stored tax, so a reseller estimate saved before
this release became a new invoice billing tax and crediting Sales Tax
Payable. All three now compute the tax from the customer as they stand
today. Found by the Windows lane on this release's gate, on an upgraded file.

**The estimate screen shows the tax it will charge.** It taxed the subtotal
on screen instead of the ticked lines, so an unticked Tax box — for any
customer — still showed tax before saving; the saved estimate was always
right. It reads the same as the invoice screen now (macOS lane, this gate).

**The licence link on the splash reads at AA in the light theme** (4.29 : 1
before, 5.44 now, measured in a rendered browser). The dark theme's licence
block, fixed in 2.15.0, measures 7.23 to 15.23.

**Money columns hold up to 9,999,999,999,999.99** (#173, @6lb). Every
amount column widens from 12 to 15 digits, for currencies whose everyday
amounts are large — 9,999,999,999.99 dong is about US$400,000. Rates,
quantities and exchange rates are unchanged.

**Schema change:** one migration widens the money columns. The desktop app
and the Docker image apply it when a company file opens; a self-managed
server runs `alembic upgrade head`. Nothing is converted — the stored
amounts are the same numbers in a wider column.

### v2.16.1 — Wave's full export imports its journals

**Wave's full export imports its journals** (#169, @rcavatar1-debug). Wave's
"Get all transactions" file heads its sides *Debit Amount (Two Column
Approach)* and *Credit Amount (Two Column Approach)*; neither was recognised,
so every line read 0.00, the dry run said "14,372 journals ready to import",
and the import wrote none of them. The same file's *Amount (One column)* is
signed by what it does to the account, not by side, and is no longer read as
"positive = debit" when the file has its own debit and credit columns.

**A ledger whose amounts all read zero is refused, by name.** 0 = 0
balances, so an unrecognised amount column passed the dry run and imported
nothing — the hole behind this report and behind 2.11.1's Wave fix before it,
which fixed the headers and not the hole. The dry run now fails with the
file's own header row in the message, for every migration source; a few
amount-less journals among real ones are a warning and are counted as
skipped in the import result.

**A second click on Import does not double the books.** Nothing stopped a
repeat import from posting every journal again. A journal whose transaction
id an earlier import from the same source already posted is skipped; the dry
run says how many, the result carries `duplicate_journals`, and a later
export with new transactions imports only the new ones. The synthesized
opening-balance journal is likewise posted once.

No schema change. An existing company file opens with no upgrade step.

### v2.16.0 — The year at a glance

**Two new overview cards, both opt-in** (#166, @jarvis4openclaw): *P&L: Year to
Date* — income, expenses and net for the year with cumulative net by month —
and *Balance Sheet Trend* — assets, liabilities and equity at each of the
last twelve month-ends, the current month to date, as a line chart. The trend
folds current net income into equity the way the Balance Sheet report does,
so it balances at every point and its latest point equals the report. Pick
them under Customize; neither is in a default layout. A nonprofit sees
Activities, Statement of Financial Position and Net Assets.

**The chart import dialog offers a CSV template** (#164), the same file the
site hands out, served by the app so an offline install has it.

**A lower-case word takes a wholly lower-case phrase.** A nonprofit's card
description read "liabilities and net Assets": the vocabulary swap lowered only
the first letter of a multi-word replacement. Found on this release's gate; the
server's swap and the page's carry the same rule.

**A theme toggle redraws the charts on screen.** Canvas ink is painted with the
theme that was active when the chart was made, so toggling the theme with the
Balance Sheet Trend on screen left light-mode axis text on a dark panel
(1.06 : 1) until the next visit; the Analytics page had carried the same flaw
since it shipped. Found by the Windows lane on this release's gate.

No schema change. An existing company file opens with no upgrade step.

### v2.15.0 — Your chart, from your file

**Import a chart of accounts** (#139, #161, @tresero). Chart of Accounts →
Import… reads a CSV in the columns the export writes, any spreadsheet with
Number / Name / Type in its header row, or hledger's account list — the real
output of `hledger accounts`, `accounts --types` and `balance -O csv`, which
the tests run against files hledger 1.30.1 wrote. The first pass is a dry
run: every row's fate with a reason, nothing written; the second applies
that plan. Accounts you already have are matched by number, then by name,
and renamed to the file's names; when the file names one of the fifteen
control accounts (Receivable, Payable, Checking, Sales tax payable, a credit
card under liabilities, ...) that control account takes the file's name
instead of gaining a twin, so your chart replaces ours and every document
still finds its posting account. hledger paths keep their hierarchy and
their full path as the description; rows without a number get the next free
one in their type's range. *Replace the seeded chart* deactivates every
unused account the file does not name — control accounts and accounts with
history stay.

**Found by the gate before the tag:** a parent segment the file never lists
as a row (`assets:inventory`, `liabilities:credit card`) was being created
as a second, active *Inventory* beside control 1300 — and again on every
re-import (skytech, Windows lane). A parent named like a control account is
now that account, the user's tree hangs from the one the ledger posts to,
and a re-import of the same file is a no-op.

**Why this took two releases.** #139 asked for exactly this on September 11.
2.12.0 shipped delete / deactivate / rename of the seeded chart and the issue
was closed as released, while docs/features.md claimed a chart CSV import
that did not exist. The reporter came back on the 16th. The docs line is
now true, and the CSV page's result line no longer says "Imported undefined"
(it read a field the import never returned).

### v2.14.0 — In and out of a company, and the terms once

**Opening the app lands in your last company, with the picker one click
away.** The window opens straight to that company's sign-in screen, which
offers *Choose a different company*; the picker itself appears when there is
no last company, or whenever you ask for it.

**Sign out goes back to the company picker.** It used to reload the same
company's password prompt; to open another company, or even to see who the
users were, you closed SlowBooks and opened it again — and the Companies page
said so. In the desktop window, Sign out and the new **Switch company** button
on the Companies page stop that company's server and return to the picker;
the sign-in screen offers *Choose a different company* too. On a multi-user
install the sign-in screen lists the users, so a person picks their name and
types only their own password; names only, never roles, and only before
sign-in.

**The first launch shows the terms.** The splash that already opens on
every launch shows the short form of the license once per install — free
forever for what shipped, the forms are aids and the filer is responsible,
no warranty and no obligation to maintain, Illinois law — and the button
reads *I understand* until it has been pressed for that license version.
After that it is the splash it always was. The Windows installer shows the
full license with an accept step and leaves a copy beside the program. The
license itself moved to version 2.0 at the same time; every earlier release
keeps the license it shipped with.

No schema change. An existing company file opens with no upgrade step.

### v2.13.1 — The words the server sends

**Every sentence the server sends now follows the company type.** The
page's labels went through the terminology dictionary; the sentences the
server sent back never did, so a nonprofit's Pledge screen said "Invoice not
found" under it — 42 such sentences across the routes, three files wrapping
any. Found by walking a running server in both company types, an
instrument that measures the output the page-side guards cannot see (it is
checked in under `scripts/audit/`). Rather than 42 edits, the swap happens
once, at the boundary every HTTP error crosses; the missing-control-account
message goes the same way. Three surfaces that are not errors are wrapped
where they are built: the control-account purpose on the chart, the AI
analysis labels, and the "No job" bucket in job profitability. The analytics
empty state, which the 2.9.1 sweep missed because it is lower-case, is
wrapped on the page and in the PDF. And an all-caps dictionary key was being
treated as a shouted sentence: "P&L analysis" came out "ACTIVITIES analysis".

**What a posting writes for itself is in the document's own words.** Twenty-two
sites composed "Invoice #1081 - Boise Neon Supply" into stored ledger
descriptions, the inventory memo, the void reversal, the late fee, the
write-off, the recurring run, the provider payment record, and the line item
a payer sees on the Stripe, Square or PayPal page. They now say what the
document itself is — the same rule the printed page and the covering email
already used: a flagged pledge posts as "Pledge #1081", a nonprofit's
program-fee invoice stays "Invoice #1081", and the ledger, the email and the
printed document agree. The first cut of this swapped every invoice to Pledge
and the donor's PDF disagreed with the ledger; the macOS QA lane found it.
**History is never rewritten** — the words are chosen once, at posting time.
The integrations never keyed on those words: Stripe resolves by metadata,
PayPal by its custom id, Square by the order id, and the tests pin that every
id, amount and URL is byte-identical while only the text differs. QuickBooks
import keeps QuickBooks' words; a vendor's invoice on a printed check stays an
invoice; CSV export headers are unchanged.

**Default email templates name the document through `{{ doc_label }}`.** One
saved template reads Invoice for an invoice and Pledge for a pledge, instead of
opening with a fixed word; the variable was already in the editor's list. A
template you have already saved is yours and is not touched.

**Connecting QuickBooks Online works again.** Contributed by
@CimarronSiteServices (#151, root cause in #152). Intuit's consent screen
sends the browser back to the app as a cross-site navigation, and a
`SameSite=Strict` session cookie is never attached to one of those — so the
callback answered "Not authenticated" before the token exchange ever ran, on
every attempt, on every install. The callback is now exempt from the session
check the way the Stripe webhook is, and for the same reason: it carries its
own proof. The random `state` token stored when the connection starts must
match, exactly, or the callback is refused.

No schema change. An existing company file opens with no upgrade step.

### v2.13.0 — Bank of America, in a file the bank produced

**Bank of America detail CSV import.** Checking and savings detail exports
with the bank's statement-summary preamble now import into the review queue.
The statement's beginning-balance metadata is skipped because opening balances
are posted separately through the linked ledger account. Contributed by
@Lazyjimpressions, and parked for a day for one reason: no file a bank had
produced. He opened two real exports, reported what they contain, and then
committed a fixture derived from them with its byte shape pinned — CRLF, the
six-row preamble, minus-sign debits, a blank amount on the balance row, a
quoted comma in a description, a thousands separator. Every unknown the park
recorded is answered by that file. The one gap left, a check-number column
neither export has, is carried as a missing field rather than a wrong number.

**Only a sentence written for the user leaves the process.** Four code-scanning
alerts, open since August on the CSV, IIF and QuickBooks Online import routes,
all said the same thing: a caught exception's text reaches a response. The
sites already answered through the shared helper, and the scanner was still
right — for a ValueError it returned the exception's own text, and nothing
told "Missing customer NAME" apart from "invalid literal for int() with base
10: 'abc'". "In our own words" meant "is a ValueError", a convention nobody
could check. The marker is explicit now: a data problem carries the sentence
it was raised with, the helper passes that on and nothing else, and Python's
own wording is logged with its value and answered generically. A missing
control account, which an import used to swallow into "unexpected error",
tells the operator which account to restore. The query run locally against
this tree reports no such sinks; the previous tree reported five.

**A Windows machine without the WebView2 runtime is told what it can do.** The
portable zip carries no runtime installer (the installer does), and the
launcher's check for the runtime already existed. What was wrong was what it
said: the installed application was told to run a Python command it has no
way to run — no Python, no such file — the sixth appearance this month of an
error telling somebody to do something they cannot do. The installed build is
now told the two things it can do, and on Windows is offered the one path that
works without the runtime: the app in the system browser, held open by a box
the user closes to stop it. The tests execute that path against stubs and read
the installer's name out of the packaging script rather than from memory. Not
covered anywhere: the end-to-end on a machine with the runtime genuinely
absent, which needs a scratch machine. Recorded as such rather than claimed.

**A 1 ms timer for the Windows server, available and off.** Issue #107 measured
about half of all requests waiting exactly one 15.625 ms scheduler tick on
2.9.3. The server can now ask Windows for a 1 ms timer while it serves — and
first tell Windows 11 not to ignore that request from a process with no
window, which the server is — logging the resolution before and after. It is
**off unless `SLOWBOOKS_TIMER_RESOLUTION_MS` is set**, because the gate put a
Windows 11 box back at the true default and measured the unfixed build: a
median under 2 ms and not one sample in the tick band. The symptom does not
reproduce there, and a permanent 1 ms timer in a background process costs
power, so it is not imposed on every install for a benefit nobody has
measured. The switch and the log line are the instrument for anyone who does
see the tick.

**The bank-import dialog says it is working, and names Bank of America.** The
preview pane stayed empty for the whole round trip and the button stayed live,
so a second click put a second parse in flight; found by the owner on a
382-byte file. It shows *Reading the file…* first and takes the button away
until the answer is back, and the import button does the same. The file
picker's own label listed Chase and PayPal and not Bank of America — the one
place a user is actually choosing a file described a different product than
the one shipped.

**The test suite builds its database once.** Every test used to build its own
engine and schema; now the schema exists once and each test runs in a
transaction that is rolled back. Peak memory 795 → 606 MB and wall time 6:43
→ 4:00 on the same machine, with 2,199 tests passing in shuffled order. A
sentinel asserts five tables empty at the start of every test, so a test that
ever commits outside its transaction fails the next test by name. Found on
the way: the async library's per-run registry kept every closed event loop
alive through its own root task, one per request the test client made; those
are released after each test now. Memory still climbs across a run, about
170 KB per test from a source not yet named, so the issue stays open with
the measurement rather than closing on the improvement.

No schema change. An existing company file opens with no upgrade step.

### v2.12.1 — See an email template before you save it

**Preview an email template edit against a real invoice, before saving it.**
Contributed by @mdornich. v2.12.0 added a preview to the Email Invoice
dialog; this is the other half of the same idea. An operator editing the
invoice email under Settings still had no way to see an edit except by
saving over a working template and mailing a real customer to find out.

`POST /api/email-templates/preview` renders the text currently in the editor
against an invoice you pick. Nothing saved, nothing sent — asserted by
counting rows either side rather than claimed. The preview and the mail share
one template environment, because a preview rendering under different rules
than the mail is the same class of problem as the template and the send
disagreeing, which is what the previous release was about.

Credentials stay redacted in the preview by construction rather than by
remembering: it builds its context through the same helper the send does, so
the protection added in 2.12.0 covers this endpoint without anyone having to
notice it needed to.

Two things he deliberately left out, both correctly. Validating a template at
save time would mean a bad expression can stop an invoice going out, and
degrading to the built-in body is the better behavior — the preview is where
an operator should find out instead. And this is its own endpoint rather than
an option on the send preview, because widening a request model that a
sending route shares is how a surface grows a capability nobody audited.

**The refusal to open an older company file now names a command that runs.**
Found by inspecting the published 2.12.0 artifact rather than the source: the
message named `scripts/repair-schema.py`, and that file was not in the
installed application. Files are bundled selectively, and the repair script
was not among them — so the operator most likely to read that message was the
one least likely to have the file. It ships now on both platforms — and,
more to the point, an installed application is told to use its own
`--_repair-schema` option rather than a separate Python command it has no way
to run. Both QA agents found the first attempt at this: the file was in the
bundle and nothing on the machine could execute it, because the program code
lives inside the executable rather than beside it.

That was the fourth time one mistake has appeared in this product — an error
telling somebody to do something they cannot do. The test that was supposed
to close it checked that the named file existed, which is exactly the check
that passes while the instruction still fails. It now takes the command out
of the message and runs it.

**And it tells the two kinds of blank apart.** Something no email template
can ever use is reported differently from something that is available and
simply not set for this invoice. The first version called both "not available
to an email template" — which was wrong about the payment link, and
contradicted the list of usable variables printed two inches above it. Raised
by the Windows QA agent as a suggestion rather than a finding; taken because
one message disagreeing with another message on the same screen is the defect
this release spent its whole review closing.

**A template preview says what came out blank, and the editor's own list of
what you can use is now accurate.** The hint under the editor offered
`{{ amount }}`, which does not exist and rendered as nothing, and offered
`{{ pay_url }}` without saying it is only set when a payment provider is
enabled — where a template using it bare would put the word "None" into a
customer's email. It no longer can: that name is simply absent when there is
no link, so it renders as nothing and is reported like anything else. The
list also now mentions the one variable that makes a single template read
correctly as both an invoice and a sales receipt, which it never advertised.

**A template preview says what came out blank.** Some things an operator
might type — `{{ config }}`, `{{ request }}`, anything the template sandbox
refuses — are simply not available to an email template, so they render as
nothing. The preview showed a working template with a hole in it and no
reason for the hole, which is the one outcome that tells the author nothing
at all.

The preview now lists what resolved to nothing, beside the rendered output.
The output itself is unchanged and still byte-identical to what would be
sent, because a preview that renders under different rules is not a preview.
Raised by the macOS QA agent, who noticed it while running a battery of
deliberately hostile template input and pointed out that silently-empty
deserved a decision rather than being inherited.

**And a repair that cannot finish no longer starts.** The repair used to
clear the tables in its way and only then discover whether it could run the
upgrade at all — so on an installed application, where it could not, the file
was left with nothing to clear and the same problem, and the next attempt
offered a different instruction that also could not work. A loop entered by
following the instructions. It now loads what it needs first and, if that
cannot work, says so while the file is still untouched.

The reason it could not work on an installed application was that the repair
ran before the application had worked out which company file it was talking
about, so it fell back to looking for a database server that is not there.
Found by the Windows QA agent, who first reported a different cause, tested
it, and withdrew that half of their own report.

**Repairing a damaged file no longer gets slower the more tables are
involved.** Each attempt restarted the whole upgrade, so the work doubled
with every table in the way: three tables took seven passes, and five would
have exceeded the limit and given up. Everything blocking is now cleared in
one pass, so the cost is one step per table. Measured by the Windows QA
agent, who noticed the comment in the code claimed one pass per table and the
behavior did not.

**You can see a template edit before you save it.** Editing `invoice_email`
under Settings -> Email Templates still meant saving over a working template
and mailing a real customer to find out what it looked like. The editor now
renders what you have typed against an invoice you pick — no save, no send,
no record written. It renders through the same sandboxed environment the send
uses, so a preview cannot follow different rules than the mail it previews.

### v2.12.0 — Your chart, your templates, your clipboard

Five reader-reported defects and one privately reported security issue,
closed together. Two of them had been breaking something on every install.

**Security: an editable email template could read stored credentials**
(GHSA-c3v4-f43f-4wqm, reported privately). The settings dictionary handed to
an email template was the decrypted one, so a template containing
`{{ company.smtp_password }}` rendered the live password, and `{{ company }}`
dumped every credential at once — into an email addressed to whoever sent it.
The settings screen has always shown these as asterisks to every role
including the administrator, so the intent was never in doubt; the template
simply walked around it.

It is a privilege escalation: a bookkeeper cannot read or write those values
through the settings API, but could edit a template and send.

Every credential is now replaced before a template ever sees it, at the point
the context is built rather than at each place that sends, so a renderer
added later inherits the protection instead of repeating the mistake. The two
lists of which settings are secret — one used for encryption, one for the
settings screen — were identical and are now literally the same list, because
a credential added to one and not the other would be encrypted at rest and
printed in plaintext by an email.

**This release found the wider half of it.** The acknowledgment letter has
been affected since v2.9.0 on nonprofit installs. Making the invoice template
render, below, would have taken that to every install sending an invoice.
Caught before release; both paths are closed and both have tests.

**A new company arrives with 57 accounts, and not one of them could be
removed or hidden** (#139, @tresero, coming from hledger with a chart of his
own). Delete refused every seeded account, because all 57 are flagged as
created by the software and the rule rejected anything with that flag —
permanently, even on a company with no transactions. Deactivate was not on
the page at all, and our own delete error told people to "deactivate it
instead", which the interface could not do. The only thing an operator could
do to our chart was rename it.

That is the same wrong flag 2.10.2 found hiding the Edit button, in a second
place. The gate is the control-account registry now: fifteen numbers the
posting code resolves literally, where a document that cannot find one is
issue #119. Those rename and deactivate but never delete. The other
forty-two go when you say so.

Deactivate, Reactivate and Delete are on the page, with a button to show
inactive accounts — hiding something with no way back to it is a trap.
Delete is not offered on a control account at all, rather than offered and
refused. And a blocked delete now names what is in the way and how many,
rather than "referenced by other records", which told the operator nothing
about where to go and undo it.

**The email template you save is now the email that gets sent** (#140,
@mdornich). Editing `invoice_email` under Settings saved correctly and
changed nothing: the invoice email was always built from a fixed layout, and
the machinery for rendering a saved template existed with exactly one caller,
the donor acknowledgment. Four releases of a settings page that did nothing.

The template is found by name and never by the document's face — selecting on
the label would have skipped the saved template for every sales receipt,
which is ordinary businesses and not only nonprofit installs. A template with
a mistake in it falls through to the built-in body rather than stopping the
mail.

**There is a preview in the Email Invoice dialog**, rendered by the same
server code that sends, so what an operator reads is what a customer
receives. An operator editing a template previously had no way to see the
result short of mailing a real customer.

**And emailing an invoice failed on every install.** The dialog posts a
`message` field; the route accepted `recipient` and `subject` and rejected
anything else, so every send failed validation before reaching the sending
code. The Message box did not get ignored — it broke the button it sat on.
Nothing caught it because every test called that endpoint with a payload the
endpoint accepts rather than the payload the page sends, which is the shape
of 2.10.3's unreachable attachment route.

The message now appears as a paragraph at the top of the email, always,
rather than as something a saved template has to remember to include. A
template that forgot would have dropped it silently, which is the same defect
wearing a different hat.

**Copy buttons worked on the machine running SlowBooks and silently failed
everywhere else** (#137). Copying to the clipboard requires a secure
connection, and the desktop app gets one only because a loopback address
counts as secure. Anyone reaching SlowBooks over a network address — Server
Edition, Docker on a host address, a tablet on the Wi-Fi — got a button that
appeared to do nothing.

Nobody who could reproduce that was in a position to see it: a developer runs
on loopback, and so does every test machine. It was found by measuring why
the clipboard was permitted rather than being satisfied that it was.

All four copy buttons go through one helper now. It names the cause when it
knows it, and leaves the text selected so recovery is one keystroke. Two of
the four had no fallback at all — the payment link reported a clipboard
refusal as a server error.

**The app refuses to start against a company file older than itself** (#132).
It used to create the new tables without altering the existing ones and
without recording the upgrade, after which the file could never be migrated
again. The damage was silent when it happened and surfaced much later as a
start failure with no obvious cause. Neither the desktop app nor the Docker
image could reach it; a self-managed deployment could.

**And a file it has already happened to can now be repaired.** Refusing to
start protects files going forward and does nothing for one already damaged,
where the ordinary upgrade command fails on a table that already exists —
so the refusal was printing advice that could not work for exactly the
people who hit it. `scripts/repair-schema.py` drops the empty tables left
behind and then upgrades. It will not touch a table with anything in it: the
mechanism that causes this only ever creates, so what it left behind is
empty, and a table with rows was made by something else. The startup message
now tells the two situations apart and names the right remedy for each.

**One HarfBuzz in the macOS bundle** (#141, @mdornich). Two copies of the
same text-shaping library were being collected under one name, so whichever
loaded first won for the whole process — and the pieces did not match, which
killed the first PDF render on a locally built app. The module that brings
the second copy is excluded, and the build now fails loudly if a bundle ever
contains anything other than exactly one.

The first attempt at this removed the duplicate library after it had been
collected, which was wrong in two ways that only appear on a machine that has
the problem. On its own it left no usable copy at all, so an affected builder
could not build. Repairing that produced a bundle that looked complete,
signed and notarized, and still died at the first PDF. Both were found by
deliberately reproducing the fault on a machine that did not have it, rather
than by a build passing.

### v2.11.1 — Wave imports work, and you can copy an API token

Both fixes in this release came from @rchanks, and both were found the way
we most want things found: against a real file and a real workflow.

**Importing from Wave brought in nothing and said it had worked.** Wave's
**Account Transactions** report — the plain export any Wave user can pull,
with no plan restrictions — failed on two independent faults at once.

`parse_gl()` looked for `Account Name`, `Debit Amount` and `Credit Amount`.
The report's real headers are `ACCOUNT NUMBER`, `DEBIT (In Business
Currency)` and `CREDIT (In Business Currency)`. None matched, so every row
parsed as an empty account with zero on both sides — and the dry run then
reported the file **balanced**, because zero equals zero. It failed once, on
a deduplicated message about an account named `''` that never changed no
matter how the source file was reshaped, because the parser had never read
the file's amounts or account names to begin with.

A dry run that passes because everything is zero is worse than one that
fails, and that lesson is not specific to Wave.

The second fault was the filename. The bundle classifier checked the
fragment `account` before `transaction`, and Wave's own export is named
`Account Transactions.csv` — so an unambiguously-ledger file was always
taken for the chart of accounts and collided with the real chart upload.
Ledger fragments are checked first now.

That reorder was measured rather than assumed. Across realistic export
filenames from the four sources that share the classifier, fourteen classify
identically and nine move, **eight of the nine from wrong to right** — so it
corrects files beyond Wave. The ninth, a chart of accounts named something
like `General Account List.csv`, would now be read as a ledger. That is
inherent to first-match-wins rather than to the new order, which is right far
more often than the old one, and it is recorded so the trade stays
deliberate.

Found while migrating a real business's several years of Wave history: a
six-year, 2000-transaction export that now imports with a zero-difference
trial balance.

**An API token is shown exactly once, and had to be copied by hand.** It sat
in a styled block with no button and no shortcut, so getting it meant
triple-clicking and hoping — which failed often enough that one person
recovered their token by screenshotting it. A secret ending up in a camera
roll is a security outcome, not an inconvenience. There is a Copy button now,
with a clear message to fall back on if the browser refuses.

### v2.11.0 — Record a credit from a supplier

**A supplier credit had nowhere correct to go.** Reported by
@CimarronSiteServices (issue #129) while evaluating SlowBooks against
QuickBooks Online. A vendor issues a credit for returned or short-shipped
materials; a bill with a negative line is refused, an expense with a
negative amount is refused, and both refusals point at credit memos — which
only accept a customer. The reporter went looking through bills, expenses,
credit memos, card charges and journal entries, and was right that none of
them was the answer.

**Vendor Credits are the missing document.** A bill posts DR Expense / CR
Accounts Payable; a vendor credit is its mirror. It reduces what you owe
that vendor the moment it is entered, and you apply it to a bill afterwards
— or leave it on the vendor's account until there is a bill to settle.
Applying posts nothing at all, because A/P already moved when the credit was
issued; applying only decides which bill it pays down.

The reporter also named why a manual journal entry against A/P was not good
enough, and he was right: a journal entry moves the general ledger without
moving the vendor sub-ledger, so A/P aging and the vendor's balance stop
agreeing with account 2000. That is the same split as #119, and it is why
this is a document rather than a shortcut.

**Returning stock takes it off the shelf.** A bill receives inventory into
the Inventory asset rather than an expense; a credit for returned goods
takes it back out of Inventory, records a `return_out` movement, and drops
the quantity on hand. Anything else would leave an asset on the balance
sheet for goods that are no longer in the building. A credit for an
inventory item with no asset account is refused rather than posted to an
expense — the same refusal `create_bill` already makes, for the same reason.

**Both aging reports were hiding credits, and now show them.** Found while
building this, and confirmed before it was fixed: an unapplied credit memo
credits A/R at the moment it is issued, but A/R aging summed only invoice
balances. A customer with a 1,000 invoice and a 300 credit showed a ledger
balance of 700 and an aging total of 1,000. The report overstated what
customers owed by every credit not yet applied, and the sub-ledger did not
tie to account 1100. The payable side would have inherited exactly the same
hole, so both are fixed together, and both reports now carry an
`unapplied_credits` column — because "you owe 700" and "you owe 1,000 and
hold a 300 credit" are different facts to someone about to pay a vendor.

`CONTROL` on the badge vocabulary: `.badge-issued` and `.badge-applied` had
no CSS rule and never have. Credit memos have rendered an unstyled badge
since the day they shipped. Vendor credits use the same two words, so both
documents are styled now.

### v2.10.3 — You can see when there is a new version

**The update notice was in the last place anyone would look.** It sat at the
bottom of the sidebar, under every menu item, so it was found only by
someone who scrolled the whole list — which meant people stayed on old
versions without knowing there was a newer one. It is at the **top** of the
sidebar now, directly under the edition line, visible the moment the app
opens. Deliberately a quiet banner rather than a dialog: it never blocks
anything, and it occupies no space at all when you are up to date. The
version you are running is shown beside the edition too, because knowing
that is half of knowing whether there is a newer one.

**Clicking an attachment returned nothing at all.** `GET
/api/attachments/download/{id}` was declared *after*
`GET /{entity_type}/{entity_id}`, and FastAPI matches in declaration order —
so `/download/2` bound the first route as entity type "download", entity 2,
and answered an empty list. The download route was never reached. You could
attach a file and never get it back, and no test caught it because every one
called the handler rather than the URL. Found by macbase1 during the gate
and reproduced by skytech; the route is reordered, a test now walks the URL
a browser walks, and a second test checks **every** route in the application
for the same shadowing, so the class is closed rather than the instance.

**The search results panel never closed.** Not on clicking away, not on
clearing the box, not on changing page — it stayed until a reload. At rest
it painted a two-pixel sliver under the toolbar in every session, which is
the gray edge along the top of the desktop screenshots taken for every
release. The JS was right all along: it adds a `hidden` class in ten places,
and **there was no rule that hid anything**, only two element-specific ones
for the modal and the splash. The generic rule the code has always assumed
now exists.

**The Quick Entry log was unreadable in dark theme** — near-white text on a
hardcoded white block, about 1.1:1 in a product that documents WCAG AA
conformance. Quick Entry exists to enter a batch and read the log back, so
the confirmation was the thing you could not see. It follows the theme now.

Both CSS defects were found by the marketing agent building the training
videos against the installed bundle, by reading what the browser computed
rather than what the stylesheet said.

**An attachment added on Windows could not be found when the same company
file was opened on a Mac or Linux.** `app/routes/attachments.py` stored the
path with the platform's own separator, so a file uploaded on Windows went
into the database as `uploads\attachments\invoice\42\report.pdf`, which
every other platform reads as a single filename. Company files move between
machines routinely — that is the point of a file you own — so this was
reachable rather than theoretical. Stored in portable form now, and read
tolerantly so rows an existing Windows install already wrote keep resolving.

It surfaced as a failing test on Windows that looked like a hardcoded slash
in an assertion. It was the product hardcoding the platform.

**The suite runs on Windows in CI** (issue #121). It ran on Linux only and
the Windows build workflow never ran it at all, which is how a Windows-only
encoding failure reached 2.10.0 with nothing able to catch it — a reader
found it, not us. No extra system libraries were needed once WeasyPrint's
import went lazy in 2.10.2, and the job enforces a skip budget, because a
portability job's worst failure is staying green while covering less.

Getting it green found **eight** Windows-only defects, seven in the tests:
two macOS-only modules needing a platform guard, a literal path compared
against one built with `Path()`, two fixtures writing a shell-script stub
Windows cannot execute, one test measuring the OCR engine check rather than
the PDF path it was written for, and — reached only once the first seven
were fixed — a test that **terminated the test runner**, because
`os.kill(pid, 0)` is a harmless existence check on POSIX and a process kill
on Windows. The launcher itself was already correct.

**A host-dependent test on macOS**, reported by @ContractorKeith in his
v2.10.2 review: the stock-install fallback test emptied `PATH` but left the
real stock locations enabled, so on a Mac with Homebrew Tesseract the
resolver correctly found `/opt/homebrew/bin/tesseract` and the assertion
failed. Same class as the Windows findings — a test that only passed where
the thing was absent. His isolation fix, applied with thanks.

**Test suite memory** (issue #124): peak 1202 MB → 698 MB and 20% faster, by
rebinding one session factory per test instead of building two fresh ones
that each registered an audit listener, and by not running the application's
startup events 2,030 times for something no route reads.

### v2.10.2 — You can edit your chart of accounts again

**2.10.1 told operators "You can rename it", and through the interface they
could not rename anything at all.** Found by skytech at the GUI while
confirming 2.10.1's control-account guard. The Chart of Accounts rendered
its Edit button only for accounts that are not system accounts, and *every*
one of the 57 accounts a new company is seeded with is a system account — so
the Actions column was empty for every row on the page. The release notes,
the changelog and the docs all promised a rename the product did not offer.

The gating predates 2.10.1 and is not a regression from it. What 2.10.1 did
was make the gap visible by publishing the promise.

**Every account has an Edit button now, and the API is the authority on what
may change.** Hiding the control pre-emptively was a reasonable belt when the
API had no opinion; it has a good one since 2.10.1, and it refuses the number
and the type of a control account with a message naming the account and its
purpose. So the button is there, renaming works, and the fifteen ordinary
seeded accounts nobody considers structural are editable again too.

**Control accounts are marked and explained.** A `CONTROL` badge on the row,
and an edit form that says which account it is, what the software posts to it,
that the number and type are fixed because a document that could not find it
would have nowhere to post — and that you can rename it. The number and type
fields are disabled rather than absent, so the reason is visible at the point
of the restriction. `GET /api/accounts` carries `is_control` and
`control_purpose`, derived from the registry, so the page cannot drift from
what the posting code actually reads.

Also resolved: a dead ternary on the accounts row (`is_system ? '' : ''`,
both branches empty) that had been standing in for the badge.

**The test suite runs without WeasyPrint's native stack** (issue #121).
Importing the app pulled in pango/cairo/gobject at module scope, so the suite
could not even be collected on a machine without them — which is how a
Windows-only failure reached 2.10.0: CI runs pytest on Linux only, the
Windows workflow never runs the suite, and the one box that would have caught
it could not import the app. WeasyPrint is imported lazily now; 1,988 of
2,025 tests run with nothing installed and the 37 that genuinely render skip
cleanly. A test skips exactly when it reached for the missing library, so
there is no marker list to forget. Both PyInstaller specs name WeasyPrint
explicitly, because a lazily imported PDF engine is not something to leave to
the scanner's discretion.

### v2.10.1 — A document is never accepted without its journal entry

**A saved invoice that never reached the books is worse than a rejected
one.** wilsons043 reported (issue #119, against the signed 2.10.0 Windows
release) that renumbering Accounts Receivable away from 1100 made every
later invoice, payment, credit memo and estimate post *no journal entry* —
while still returning success and still appearing in the A/R aging. The same
thing happened on the payables side with Accounts Payable and 2000. The
sub-ledger and the general ledger drifted apart with nothing shown to the
operator.

Two independent faults produced it, and both are fixed.

**The chart no longer lets you renumber an account the software posts to.**
Fifteen account numbers are resolved by literal value somewhere in the
code — not the six in the original report, which is why the fix is a
registry rather than a patch at one site. Changing the number or the type of
one of those is refused with a message naming the account and what it is
used for. **Renaming stays allowed**, because only the number is
load-bearing: an accountant relabelling 1100 as "Trade Debtors" was never
the problem. The guard is deliberately *not* keyed on the system-account
flag, since every seeded account carries it and renumbering an ordinary
expense account is a reasonable request.

**A posting that cannot resolve its account now stops.** The resolvers
returned `None` on a miss and their callers read that as "skip the journal
entry" — twenty places did this, covering both receivables and payables and
both manual entry and import. They raise now, and the request answers **409**
naming the missing account, with nothing written. This is the half that
matters: renumbering was only the easiest way to reach a fail-open that the
recurring-invoice and unattended import paths could also have hit.

**Opening a company file now says if its chart is incomplete**, rather than
waiting for the first document to fail. That also closes a second route the
reporter found: a company bootstrapped outside the normal path has no chart
at all and used to accept documents that posted nothing.

*Why nothing caught this.* Through all of it the trial balance **balanced** —
debits equalled credits to the cent, because the ledger stayed internally
consistent and was simply missing an entry. Our three-platform release gate
compares trial balances every release and would have passed this every time.
Only tying a control account to its sub-ledger finds it. The regression test
asserts that tie-out, not the balance.

Thanks to wilsons043 for a report that included a clean reproduction, the
root cause, and the sixteen call sites they had read but not run.

### v2.10.0 — The bank register is the ledger

**A register entry moves the general ledger, and the register shows what the
ledger has.** Discussion #112 (a QuickBooks user) asked why a −500 entered in
the checking register left account 1000 untouched; the answer was that the
register had been a side ledger since day one — its own rows, its own stored
balance, imports that never posted, documents that never appeared in it,
reconciliation ticking rows the ledger had never seen. From 2.10 the ledger
is the only ledger (issue #114).

**What a bank account is now.** A chart account flagged `bank` or
`credit_card` (Checking, Savings and Credit Card come flagged; Chart of
Accounts can flag others). Every "paid from", "deposit to" and "pay from"
picker lists exactly those, and the register, transfers and reconciliation
are keyed by the ledger account. A bank feed (SimpleFIN, OFX/QFX, CSV) is the
account's statement identity and must link to a ledger account.

**One sign rule.** An amount above zero goes into the account (a deposit, a
card payment), below zero comes out (a payment, a card charge) — the same on
a bank and on a card; a card's register shows the amount owed as a positive
number. Statement lines already arrive that way, so nothing is flipped.

**Register entries post** (DR category / CR account for money out, the
reverse for money in; a bank or card category makes it a transfer). **Transfers**
are a document: paying a card is a transfer from the bank to the card. Credit
card charges pick the card (default 2100) and can be voided; so can register
entries and transfers. A void refuses an entry a completed reconciliation
holds and hands any matched statement lines back to the review queue.

**Statement lines are a review queue.** On import each line looks for the one
posting the ledger already has for it (same amount, same side, within five
days; a check number narrows it; two equal candidates stay unmatched — no
guessing). Bank rules suggest a category and never post. What is left waits in
*To review* on the account: **Add** posts it with the category, **Match** links
it to something already entered, **Exclude** drops it, **Add all categorised**
posts the rule-suggested lines in one click that says what it skipped.

**Reconciliation runs over the ledger's lines**: the prior statement's balance
is the beginning balance, ticks clear ledger lines, matched statement lines
arrive cleared, and completing locks the lines. One open reconciliation per
account; Abandon keeps the ticks.

**Upgrading.** The old register balance is not posted for you — a migration
must not write ledger lines you have not reviewed. The Banking page shows the
number once, with **Post as opening balance** (against 3900 Opening Balance
Equity, created on demand) or **Dismiss**. Feeds that were never linked get a
bank account created and linked. Rows ticked in the old reconciliations are
excluded from the queue (Restore brings one back). API changes: `POST
/api/banking/accounts` needs `account_id` and takes `opening_balance` (the old
`balance` is a 422); `POST /api/banking/transactions` needs
`category_account_id` and returns the journal entry; `GET
/api/banking/transactions` lists statement lines only; reconciliations take
`account_id`. The Check Register page is the Banking register (old bookmarks
redirect).

**QA baseline.** The shared NEONpulse fixture posts its bank account's 42,500
opening balance now, so the cross-platform trial balance moves from
3,316,390.46 to 3,358,890.46 — deliberately, once.

**Also in 2.10.0 — PDF receipts scan on Windows and macOS with nothing to
install (issue #116).** Scanning an image on the desktop apps has used the OS
engine since 2.9, but a PDF first has to become an image and only poppler's
`pdftoppm` did that — a tool the installers do not ship, so a PDF on Windows
answered "PDF scanning requires poppler-utils". The Windows app now renders
page 1 with Windows.Data.Pdf and the macOS app with Quartz, both already in
the bundle; poppler-utils stays the Linux path and the fallback anywhere it is
on PATH. When nothing can render, the message names the fix for the platform
you are on. `GET /api/ocr/status` reports `pdf` (`windows` | `macos` |
`poppler` | null) and the Settings OCR row shows it. A renderer's own error text
(a WinRT HRESULT, a Quartz message) stays in the log; the response says the PDF
could not be read.

**Dependency: WeasyPrint 69.0 → 70.0** (CVE-2026-55073, GHSA-jf6q-chmf-3h3v: two
`write_pdf()` channels ignored a document's `url_fetcher`). The app's fetcher
was already data-URI-only and the templates never pass those channels, so no
SlowBooks PDF was exposed; the pin moves because the scanner flags 69.0 and
because 70.0 made the fetcher a class the library enforces everywhere
(`allowed_protocols`). A regression test renders `file://` images, stylesheets
and `@import`s and asserts the file's bytes never reach the PDF.

**Three Windows/launcher gaps from the 2.9.x gates closed.** The Windows exe now
carries a version resource (FileVersion, ProductVersion, ProductName from the
app version — Properties → Details and inventory tools can read it; the build
fails if it is missing; issue #106). A headless `--serve-lan` / `--no-window`
run no longer rewrites the desktop app's `.env` DATABASE_URL or last-opened
company, so it cannot repoint the next windowed launch (issue #110). Two
error strings that interpolated another library's exception text (the stored
scan image reader, the custom AI worker URL parser) now say the problem in the
app's own words (issue #111).

**macOS release tooling (testing-repo #28, macbase1).** `release.py` retries a
codesign step up to three times when Apple's timestamp service answers
"A timestamp was expected but was not found" — that failure alone; any other
signing error stops the run on the first try. The app bundle's
`CFBundleVersion` is now `<version>+<12-char git SHA>` so two builds of one
release can be told apart from the bundle itself (the Windows exe got the same
treatment in #106); the macOS workflow refuses a bundle without it.

**Cash flow statement follows the cash** (PR #117, @jsonmez). The report used to
sum the net change of every account — both sides of every journal, non-cash
accruals such as an unpaid bill, and opening-balance carry-forwards — and could
overstate the period's cash change several times over. It now reads only the
non-cash side of journals that touch a bank account (the chart's `bank` kind),
classifies each cash movement once, and leaves opening-balance entries out;
transfers between bank accounts net to nothing. Investing shows a purchase as
an outflow directly, so the old sign flip is gone.

### v2.9.4 — The company logo on every document; exception text stays in the log

**Every PDF now carries the company logo when one is set.** The logo
helper fed only the analytics PDF and the new-hire report; invoices,
estimates, statements, collection letters, donor acknowledgments, giving
statements and the financial reports never received it, though the
features list said they did (discussion #108). The render helper attaches
it to every document and each header shows it. (The estimate and report
templates now also receive the vocabulary dictionary the other documents had;
nothing in them uses it yet.) Checks print on pre-printed stock and stay
logo-free on purpose.

**Exception text stays in the server log.** The QuickBooks Online import,
export and OAuth callback, the IIF import and the QuickBooks report CSV
importer answered failures with the exception's own words, which can carry
paths and provider responses (CodeQL stack-trace exposure, five alerts).
They now log the traceback and say only that the step failed; data problems
in the CSV importer keep their wording. The donor acknowledgment preview's
reason is a fixed phrase off a typed exception, as it always meant to be.

### v2.9.3 — SimpleFIN request pinned to the address the guard approved

**One security fix, right behind 2.9.2.** The SimpleFIN SSRF guard resolved
the bridge hostname and refused private addresses, then the HTTP client
resolved the name again to connect — a second DNS answer could steer the
socket at a private service (DNS rebinding; CodeQL py/full-ssrf, #104,
raised on the 2.9.2 pull request and wrongly dismissed as guarded). The
request now connects to the address the guard checked, with the hostname
kept for the Host header and TLS (the certificate is still verified against
the hostname), and a response from a non-global peer is discarded.

### v2.9.2 — Security: HR and payroll are admin-only; payment row locks; Server Edition CSP; SimpleFIN on PostgreSQL

**Security (Server Edition).** Four private reports arrived on the same
morning, three from @hongshengy and one from @furkan-arslan-sec, and all four
were right. The role gate treated everything outside six admin prefixes as
"daily books", so a bookkeeper could mint any employee's self-service portal
token (a full login as that employee: W-4, bank accounts, pay stubs), rewrite
any employee's direct-deposit account and export the NACHA file, and a
read-only user could download pay stubs, W-2s and I-9 paperwork. The docs
said HR and payroll were admin functions; the code now agrees: payroll,
tax forms, benefits, garnishments, onboarding, and the credential-bearing
parts of an employee record (portal token, bank accounts, documents,
E-Verify, year-to-date) are refused to bookkeeper and read-only roles for
every method; creating or editing an employee is an admin write; the
employee list stays readable as a directory with pay, tax and address fields
blanked for non-admins. The SPA hides those pages for non-admins. Separately,
batch payments and bill payments now take the same row lock on the invoice
or bill that single payments already did, so two concurrent requests on
PostgreSQL cannot both pass the balance check and over-apply; an
over-application that slips past the check is refused with 409 instead of a
negative balance. Advisories GHSA-rh68-48w8-pj8r, GHSA-rh75-6834-f66j,
GHSA-pwj7-6qq3-h4fj, GHSA-rm5h-555g-vpjj; fixed in 2.9.2.

**Server Edition no longer serves the desktop's relaxed script policy to
LAN browsers.** The launcher marks every server it starts as "desktop",
including headless `--serve-lan`, so the `'unsafe-eval'` allowance the
native web view needs went to the whole office (found by Keith in the
post-release macOS review). The policy is now decided per request: relaxed
only when the launcher flag is set *and* the request arrived over
loopback, which is the only way the web view ever connects. **SimpleFIN
settings on PostgreSQL** — the settings table was created with a 500-
character value column that SQLite ignores and PostgreSQL enforces, and a
bank feed's access URL is longer than that; the column is now text
(contributed by @kycrna). **Bank feeds can target a liability account**,
so a credit card feed lands where the card lives (also @kycrna).

### v2.9.1 — Post-release tidy from the 2.9.0 gate

**A stored AI provider key can be removed.** `PUT /api/analytics/ai-config`
with `"api_key": ""` clears it (omit the field to keep it; a value replaces
it), the spec says so, and the Settings page has a Remove button beside the
saved-key mark — it no longer round-trips a blank field. **Windows releases
publish `SHA256SUMS.windows`** beside the installer and zip, the same
format as the macOS file, so a download can be checked without trusting
the transport. **The migrations now create every table** (`api_tokens` was
the last one only app startup made), so `alembic upgrade head` alone yields
the complete schema. Two nonprofit vocabulary leaks closed: the
Contributions by Donor card described "sales totals", and the analytics
receivables aging header said "Customer". The macOS maintainer runbook
describes the staple-before-DMG order that has shipped since 2.9.0, and the
install guide's table and account counts are current.

### v2.9.0 — Nonprofit mode

**A nonprofit sees its own words in the first minute.** Settings → Company
Type → Nonprofit swaps the vocabulary everywhere it shows: Customer → Donor,
Invoice → Pledge, Sales Receipt → Donation, Class → Fund, Job → Grant, Profit
& Loss → Statement of Activities, Balance Sheet → Statement of Financial
Position, Equity → Net Assets. One dictionary, applied at render, on screens,
in report titles, in PDF filenames and on the dashboard; nothing in the API
or the database changes name, and a business file renders exactly what it
did before. Printed documents are literal, not vocabulary: a donation prints
as DONATION RECEIPT, a pledge as PLEDGE, a program fee still as INVOICE.

**Net assets by restriction, without a closing entry.** A class is a fund
with a restriction (without / with donor restrictions, purpose or permanent)
and a default function. When a restricted fund spends for its purpose, a
**Release from Restriction** moves that much to net assets without donor
restrictions — one document, DR 3400 / CR 3300 tagged to the fund, with the
amount suggested from the fund's unreleased spending. The **Statement of
Financial Position** splits the change in net assets by restriction at
report time, the way the balance sheet already synthesizes net income, so
the two net-asset lines always add up to the balance sheet's equity; the
**Statement of Activities** shows revenue and expenses in two columns with
releases between them and its change in net assets is the P&L net income;
**Fund Balances** shows each restricted fund's beginning, contributions,
spending, releases, ending and unreleased. P&L by Class now groups on the
line's class first (a bill with three line classes and a blank header used
to land whole in Uncategorized), and every void reverses with job, class,
cost code and function carried.

**Every expense knows its function.** Posted lines carry program /
management / fundraising, defaulted from the fund. Shared costs — rent, the
office manager's wages — are posted unassigned and divided by a saved
**allocation rule** (percent, square feet, or hours on grants), either with
**Split** on the entry line or as a month-end **Functional Allocation** that
reclasses whatever is still unassigned on the rule's source account without
moving the P&L by a cent; running a month twice finds nothing to move. The
**Statement of Functional Expenses** puts every expense account in Form 990
Part IX columns, with the program-by-program breakout, as PDF and CSV.

**Donor documents.** A donation receipt prints the IRS Publication 1771
acknowledgment — the date, the amount, and either "no goods or services were
provided" or the fair value of the gala dinner with the deductible portion.
Every gift gets an **acknowledgment letter** (PDF and email) worded by the
editable `donation_acknowledgment` template with `{{ irs.text }}` supplied.
**In-kind gifts** are their own two-sided document (the piano to Musical
Instruments, the credit to In-Kind Contributions) acknowledged without a
stated value. **Year-end giving statements** list every cash gift with the
deductible portion and non-cash gifts without amounts — one donor, every
donor in one PDF with a page break each, or emailed to everyone who has not
opted out. The **pledge report** reads promised, invoiced, received, written
off and outstanding off recurring pledges and their installments (generated
invoices now remember their template and carry its grant), and a pledge that
will never be paid is **written off** through a credit memo to Bad Debt
Expense — credit memos gained the void they never had, which is also the
undo.

**Reports you can find and compare.** In the desktop app, Save PDF now
writes the report to Documents → SlowBooks Pro → Reports (period-stamped, never
overwritten), opens it, and says where it went with a Show-in-folder button —
it used to land in a temp folder. Saved report definitions are a collapsible
list at the top of the Report Center instead of a growing wall of cards. The
Statement of Activities and the Statement of Functional Expenses gained
"Compare to prior year": the same dates a year earlier as two more columns,
on screen, in the PDF and in the CSV.

**Riverbend Community Arts.** The stage's acceptance test is a seeded
nonprofit year — a grant, an endowment, a gala, pledgers, a piano, rent
split 70/20/10, a June release — driven entirely through the API with scoped
tokens the way a bring-your-own-AI agent would, checking that every
statement reconciles to the cent and that a readonly agent cannot write.
Design notes: [docs/design/nonprofit.md](docs/design/nonprofit.md); user
guide: [docs/nonprofit-module.md](docs/nonprofit-module.md).

**A custom AI provider** (contributed by @jarvis4openclaw): an eighth AI
Insights provider that points at any OpenAI-compatible chat endpoint on the
public internet, HTTPS-only and behind the same address guard as the Worker
gateway, with the model ID yours to type. Along the way it fixed the
self-hosted Cloudflare Worker gateway, whose replies had been parsed to an
empty string.

**From the release gate (SlowBooks-Pro-Testing, 2.9.0).** The macOS app is
now notarized and stapled *before* the disk image is built, so the copy a
user drags to Applications carries its own ticket and launches offline;
the bundle declares why it writes to Documents and Downloads, and a refused
folder is explained (the file goes to the app's data folder and the notice
says so) instead of failing like a crash. For agents driving the API: an
unknown request field is a 422 naming the field, never silently dropped;
`tax_rate` is documented as a fraction and a percent-looking value is
rejected with the unit in the message; `pto_type` and `accrual_method` are
enums in the spec; an empty pay run is refused with the roster named;
`DELETE` on a posted document names the `/void` route; a fresh company has
6810 Depreciation Expense and a default Equipment asset type so depreciation
runs first time; a missing `companies.json` is logged with the data
directory that was searched.

**Round 3 of the gate found the macOS desktop bridge dead — since v2.1.0.**
Save PDF, print preview, Save backup, Show in folder and the company picker
all rely on pywebview's `window.pywebview.api`, which pywebview builds with
`new Function`; the app's Content-Security-Policy had no `'unsafe-eval'`,
WebKit enforces that inside the page, and the bridge stayed empty on every
Mac while Chromium on Windows let it through. The policy now allows eval
only under the desktop launcher (a browser install keeps the strict one).
The shell also stops failing in silence: a missing bridge is reported on the
first click and checked at startup, Save CSV goes through the bridge to the
same Reports folder as Save PDF, and every export a desktop fetch receives
is served inline so neither webview swallows it as a download. Two more
from the same round: first-run setup on a file that already holds books now
says whose books they are and prefills the name, and the company name in
Settings keeps the manifest (the picker's name) in step so the two can no
longer diverge; the Windows installer clears `_internal` before an upgrade
so stale package metadata from earlier builds no longer ships.
Round 4 closed the loop on the name reconciliation itself: two company files
can never end up with one name — renaming a company (in Settings or in
first-run setup) to a name another file already carries is refused with the
file named, the same rule creating a company has always applied.
The Linux gate then found that `docker compose up` had been broken since
v2.8.0: no migration ever created the `users` table (the app made it at
startup), and the v2.8.0 preferences migration referenced it, which SQLite
tolerates and PostgreSQL refuses. A migration now creates `users` ahead of
that reference, a test walks the migrated schema for any foreign key whose
target no migration creates, and under PostgreSQL the company list flags
the database the server is connected to as current so an agent can tell
which books it reached.
Behind that lay an older one: the production guards that demand a TLS
database connection and an HTTPS redirect refused the compose stack's own
plaintext bridge-network URL, so the documented one-command install had not
started since those guards landed in v2.1. The compose file now declares
`SLOWBOOKS_PRIVATE_NETWORK=1`, which relaxes exactly those two transport
checks with a logged warning and nothing else; the encryption-key guards are
never relaxed, and the install guide says what to change before exposing
the stack beyond the host.
And a third, once the stack ran: with two uvicorn workers, both raced to
create the tables the migrations do not cover, one lost on a Postgres enum
type, and the container crashed and restarted on every first boot. Table
creation now takes a Postgres advisory lock so the second worker waits.

### v2.8.0 — Benefits, all-state payroll, and an overview you can arrange

### Export parity with import (#70)

**What comes in from QuickBooks can go back out.** IIF export now writes
everything the importer reads: the `!CLASS` list (names verbatim, archived
as HIDDEN=Y), a `CLASS` column on every transaction block so a tag never
falls off on the way out, jobs as `Customer:Job` rows, and three block
types that were import-only since they were added — **bills**, **deposits**
and **sales receipts** (`CASH SALE`). A full export re-imports into the same
books with no errors and no duplicates. CSV export gained bills, deposits,
sales receipts, classes and jobs, with class, job and cost code on every
line. The IIF and Import/Export pages carry buttons for all of it.

### Accessibility

**Striving toward WCAG 2.1 AA.** The audit's six app findings are fixed:
every table header declares its scope, icon-only remove and close buttons
carry labels, toast notifications announce through a live region, modals
are real dialogs (focus moves in, Tab stays inside, Escape closes, focus
returns to what opened them), the reconciliation difference says
"Balanced" or "Out of balance" in words rather than color alone, and the
muted text color now clears the AA contrast ratio in both themes. The
bigger gap was PDFs: every PDF the app produces — invoices, statements,
pay stubs, W-2s, 1099s, 940/941, reports — is now **tagged (PDF/UA-1)** with
a declared language and title, so a screen reader gets headings, tables
and reading order instead of a picture of text. See
[docs/accessibility.md](docs/accessibility.md) for the statement and the
contact path; this is a commitment, not a compliance claim.

### Sales tax per line

**A labor line and a taxed part can share one invoice.** The invoice's tax
rate used to apply to the whole subtotal, even though items already carried
a taxable flag. Now every line on an invoice, estimate, sales receipt and
recurring invoice has a **Tax** checkbox: it starts from the item's flag
(and turns off for every line when the customer is marked non-taxable), you
can flip it per line, the totals only tax the checked lines, the flag rides
from an estimate into the invoice it becomes and from a recurring template
onto every invoice it generates, the Sales Tax report's taxable base counts
only taxed lines, and the PDF marks non-taxable lines when the document
carries tax. Field report from an IT shop that repairs customer-owned
devices (untaxed labor) and sells the part with install (taxed) on the
same invoice.

### Customizable overview

**The Company Snapshot is yours to arrange.** A **Customize** button on the
overview lets you hide any card, move cards up or down, and add cards from
a catalog; **Save layout** remembers it for your login (each user on a
Server Edition company gets their own; the single-password operator gets
one shared layout), and **Reset** brings back the standard overview. The
classic cards are all there — receivables, overdue invoices, active
customers, payables, bank balances, A/R aging, monthly revenue, recent
invoices and payments — and five new ones join the catalog:

- **P&L: This Month vs Last** — income, expenses and net side by side.
- **Cash Position** — cash on hand plus a 30-day forecast from receivables
  and payables coming due (assumes customers pay on the due date).
- **Open Purchase Orders** — committed but not yet billed, with the job.
- **Receipts to Review** — scanned receipts waiting to become a bill or
  expense, and how long before they expire.
- **Jobs: Budget vs Actual** — active jobs ranked by projected variance,
  each a click from its job page.

Every card loads independently, so one card with a problem shows its
error in place instead of taking the page down. The overdue-invoices card
now names who owes what and by how many days.

### Benefits engine

**A benefit is a code with a rule.** Payroll evaluates whatever codes are
attached to an employee: kind (deduction, benefit, both), calculation
method, which wage bases the pre-tax side reduces, an explicit sequence
(pre-tax codes apply in order and each changes the taxable base for the
next), and three separate limits — per period, annual, and a wage-base
ceiling. Rates are effective-dated and resolve against the pay-period end
date; processed runs snapshot the rules they used so a later change never
rewrites history. The employer side has its own rate and method including
tiered 401(k) matching, an expense and liability account per code, and a
remittance vendor — the Remittance tab totals what is owed and creates the
vendor bill. Employee groups are templates; an enrollment overrides them.
Loan-style codes carry a balance and stop at zero. PTO banks now carry
dollars and can post the accrued liability. The Deductions page became
Benefits; garnishments have their own page. Existing deduction types and
elections migrate onto codes and enrollments.

### Actual labor burden on jobs

Set the Labor cost type's burden method to **payroll** and the pay run
distributes real employer taxes plus job-routed benefit codes across the
jobs each employee's time entries hit, by hours, P&L-neutral. Time entries
then post base labor only. Replaces the flat percent from v2.7.0.

### State withholding for all 50 states and DC

Every state resolves to a payroll engine (Washington, California, New York
and Oregon keep their dedicated ones). The figures are the 2026 published
values with the source named per state in `docs/state-withholding.md`.
Employees gain the state W-4 inputs: allowances, extra state withholding,
an elected rate (Arizona), and a flat local rate for county and city taxes.
Verify against your state before filing; the table is re-checked every
January.

### Employee portal link

On the desktop the link now opens in the employee's browser instead of
inside SlowBooks, and Copy Link / Email to Employee give a full address.
The Details view says where that address is reachable from.

### Small things

- `GET /api/sales-receipts` lists receipts for API clients.
- The Company Snapshot is titled with your company name, which also sits
  in the toolbar and the window title.
- The splash shows what's new in the version you're running.

### Benefits engine — from the first macOS lap

- A post-tax deduction larger than the check used to leave a negative net
  pay on the stub and an unbalanced payroll entry on processing. Post-tax
  codes now take what is left after taxes and garnishments, in sequence,
  with the shortfall noted on the stub; net pay never goes below zero.
- The remittance report and bill follow a code's current vendor when the
  run was processed before the vendor was assigned.

### v2.7.0 — Jobs, job costing, and receipt intake

The two most-requested features since Server Edition, each field-tested on
Windows (SkyTech / VonHolten308) and macOS (Keith's laps on #73 and #86).
#### Jobs — QuickBooks-style Customer:Job / Projects (milestone 1)

**Every posted line can now carry a job (and a class).** A job is a
customer's project — "Smith: Kitchen Remodel" — and the unit of job
costing. Invoices, bills, expenses, card charges, journal entries, sales
receipts and estimates take a Job on the header; invoice, bill and journal
lines can set their own job and class, and a line without one inherits the
header's. The ledger line is the source of truth, so the new **Jobs** page
(Customers & Sales) and the **Job Profitability** report show income,
costs, net and margin per job straight from posted activity — the "No job"
row holds everything untagged, so the report's totals equal the Profit &
Loss for the same period, the same reconciliation promise P&L by Class
makes. Job detail lists every posted line attributed to it (the job cost
detail). The Customer Center lists a customer's jobs and can create one.

Jobs carry what a contractor tracks: status (pending, awarded, in progress,
closed, not awarded), job number, type, dates, site address and contract
amount, so the detail can show billed-vs-contract. A job with posted
activity is never deleted — mark it inactive and it leaves the pickers.

**The cost model: drill-down, every kind of cost, burden, budgets and
variance (milestone 3).** Feedback from the first lap was that jobs
existed but there was no way to drill down or to get the extra and
edge-case costs onto them. Now:

- **Cost codes nest** (division › code › sub-code, any depth) with roll-ups
  at every level, your own numbering, and a CSV import
  (`code,name,cost_type,parent_code`). **Cost types are yours to edit** —
  add permits, bonding, warranty, split labor — each with a burden % and
  the accounts it posts through.
- **Job Cost Entry**, a new document for costs that aren't a bill:
  internal labor at an employee's loaded rate, owned-equipment hours from
  an Equipment list, mileage, small tools, burden, corrections. It debits
  job cost (tagged to job, code and type) and credits an offset account
  (applied labor, applied equipment, applied overhead — all contra-expense
  accounts on the P&L) — the applied-cost pattern, so the company P&L is
  unchanged while every job carries its share. Settings → Cost Types →
  **Create default offset accounts** sets all of that up in one click,
  pointing each cost type at the chart's own COGS account (Materials,
  Labor, Subcontractor) so the P&L keeps its cost categories. **Allocate a Cost** spreads one amount
  across jobs by labor hours, revenue, costs, equally, or by weights.
- **Time entries post to jobs.** Employees get a job cost rate and a burden
  %; approved time tagged to a job posts as labor cost at that rate
  (overtime at 1.5×, double-time at 2×) with the burden as its own line,
  one click from the time list or the job's Time tab.
- **Budgets and variance.** Each job carries a budget per cost code (or
  per type, or whole-job), seeded from an estimate — estimate lines gained
  a cost code and a unit cost, so cost = qty × unit cost and revenue = the
  line amount — or typed in. The job page shows, at every level, the
  columns contractors read weekly: Original, Changes, Budget, Committed,
  Actual, Projected (actual + committed), Variance (budget − projected),
  % Used, and estimated vs actual revenue.
- **The job page** replaces the modal: Overview (headline figures and a
  by-type table), Cost Detail (the expandable tree — type › division ›
  code › sub-code › posted lines, each line opening its bill, invoice,
  expense, journal entry or job cost), Budget, Transactions and Time tabs,
  with a period filter and a job-to-date default. A **Job Budget vs
  Actual** report lists every job's headline figures.
- Also fixed on the way: the Time Entry form was sending hours under the
  wrong field names, so every entry saved with zero hours.
- From the first macOS lap: the labor offset was a balance-sheet account,
  so labor landed on the P&L twice once payroll ran — it is a P&L contra
  now, like the other offsets. Rejecting a time entry that was already
  posted to a job voids that job cost. Re-seeding a budget from an
  estimate leaves hand-edited rows alone, and an estimate line with no
  unit cost budgets zero cost (unknown) rather than the sale price.

**Cost codes, billable costs and committed cost (milestone 2).** Settings
gained a **Cost Codes** chart — which part of a job a cost belongs to ("03
Concrete", "26 Electrical"), each with a cost type (labor, material,
subcontract, equipment, other) and an optional default account — with a
one-click load of the standard divisions. Bill lines, journal
lines, purchase-order lines and expenses take a cost code, and bill lines
and expenses can be marked **billable** to the job's customer (the
unbilled-costs-to-invoice step arrives with progress billing). The job
detail rolls costs up by code and type, and shows **committed cost**: the
value of sent, partially received and received purchase orders tagged to
the job that has not yet become a bill. Purchase orders take a Job on the
header (and per line); converting one to a bill carries job and cost code
onto every bill line.

**QuickBooks migration keeps the hierarchy.** IIF imports split
`Customer:Job` names into the customer and a job under it (customer list
rows and every invoice, sales receipt and estimate); QBO imports turn
sub-customers ("Projects") into jobs under their parent. A flat customer
that already carries the colon from an earlier import keeps matching, so
re-imports are stable.

The estimate form also gained the Class field that was computed but never
rendered. Design and the rest of the plan (cost codes, committed cost,
change orders, progress billing, time and burden, WIP):
[docs/design/projects.md](docs/design/projects.md).

#### Receipt intake — scan a receipt into the Sales Receipt / Bill form

A new **Scan Receipt** button on both the Enter Sales Receipt and Enter
Bill forms uploads a receipt image or PDF, runs it through local OCR
(Tesseract), and pre-fills the form: date, merchant/vendor hint, and the
grand total as a single line (Qty 1 × Rate = total), with detected tax
split out on the Sales Receipt form (tax rate field) and noted in Bill
Notes (bills have no tax field). The operator always reviews before
saving, and the source image/PDF attaches to the saved document so every
scanned entry keeps its evidence.

Per the design notes, this is **zero new Python dependencies** —
tesseract and poppler-utils are called directly via subprocess and stay
the user's install (never bundled into the signed installers); the
Docker image installs both system packages. When the binary is absent,
the feature degrades gracefully: the button is disabled and the Settings
page shows "install Tesseract to enable scanning." Parsing is
deterministic (regex/anchor extraction for date, total, tax, merchant) —
no AI, no bundled models. Design + API contract:
[docs/design/receipt-intake-spec.md](docs/design/receipt-intake-spec.md).

**Expenses — the form most receipts actually belong on.** A receipt for
something already paid (card, cash, check) is neither a bill (money
still owed) nor a sales receipt (money taken in); entering one used to
mean a bill plus a payment, or a journal entry. The new **Expenses**
page (Vendors & Payables) records it in one step — vendor, expense
account, the bank or credit-card account it was paid from, amount — as
a single balanced posting (DR expense, CR paid-from), with the Scan
Receipt button, box-to-fix canvas, and attachment on save, exactly like
bills. Paid From lists bank/cash assets and credit-card liabilities,
defaulting to Checking.

**Vendor quick-add on the Bill and Expense forms.** A scanned merchant
the books don't know yet no longer dead-ends the form: the vendor
picker gained "+ New Vendor" with an inline name box; a scan that
doesn't match an existing vendor pre-fills it, and the vendor is
created on save (a near-duplicate name resolves to the existing
record instead of a twin).

**Box-to-fix canvas hardening**, from the first hands-on hardware lap:
a box dragged over two figures (tax + tip) is refused with the numbers
it saw rather than silently taking the first; any refused read — no
value, two values, or a value the form won't accept (a "tax" larger
than the subtotal) — leaves no box on the scan and no stale value on
the field buttons, so the next drag starts clean. Field buttons moved
below the canvas, a drag paints immediately, and a box recolors the
moment it's labeled instead of after the read comes back.

**Highlights land on the right words.** The colored boxes the scan
draws over the image are placed by matching the parsed values back to
the recognized words; a receipt that prints the same figure twice (a
line-item price and the grand total, or "CASH" repeating the total)
used to get the box on the first hit, and the Date box went to the
first thing with a slash or dash in it (an invoice number). The boxes
now go to the word on the labeled line — lowest one for totals — and
to the word that actually prints the parsed date in whatever order the
receipt used. The values on the form were already right; only the
highlight moved.

**Merchant template memory** no longer anchors a remembered box on a
word that repeats on the page when a unique label is on the same line
("Inclusive" over "GST"), records which occurrence it meant when every
label repeats, and fails closed — canvas takes over — when a rescan
doesn't repeat the anchor the same way. A remembered amount or date box
that reads only a bare digit run on a new print (a template that landed
on a tax-ID number) is discarded instead of filling the form with it.

**Windows: the second scan of a session no longer crashes the app.** On
Windows the built-in text recognizer was driven from a throwaway thread
per scan; when that thread exited, Windows tore down the component
runtime the recognizer had been created in, and the next scan jumped
through a stale handle — the server process died and the window
reported "SlowBooks isn't responding (network error)" right after the
first bill or expense was saved from a receipt. All recognizer work now
runs on one thread that lives as long as the app does.

**The merchant name gets a highlight box too.** The scan now boxes the
run of words on the image that spells the parsed merchant name (pink),
alongside the totals and date, so it can be corrected by tapping like
the others; a name recalled from a remembered layout that isn't printed
on the page draws nothing.

**Bill numbers come off the receipt, and never block the entry.** The
Bill # is the vendor's own invoice number — that is what stops the same
invoice being entered twice (the check is per vendor, so two vendors
can both send invoice 111). The scan now reads it from the receipt
("Invoice No", "Receipt #", "Check", "Trans No" …) into Bill # and the
expense Reference; a receipt that prints none can be saved with the
field blank and gets `<date>-<vendor initials>` (suffixed if that vendor
already has one that day).

**Expenses can be voided.** A recorded expense booked to the wrong
account (checking instead of the credit card) now has a Void button on
the list and in its detail; like bills and journal entries it posts the
mirror-image reversing entry, keeps the original in the ledger, respects
the closing date, and shows the row as void. Enter it again to correct.

**Scan Receipt field buttons are readable in dark mode.** The Total /
Tax / Subtotal / Date / Merchant buttons under the receipt used pale
fills with dark text regardless of theme — near-invisible on the dark
theme. Dark mode now uses deep opaque fills with light text (8–10:1
contrast); light mode keeps the pale fills with darker text.

**Invoice / Ref # has its own box on the scan.** The picker under the
receipt gained an **Invoice / Ref #** button (teal): draw it around the
vendor's document number and it lands in Bill Number (bills) or
Reference (expenses); the auto-parse also outlines the number it found,
and a taught box is remembered per merchant like the others. The
auto-parse no longer skips an invoice line because a "Pax"/"Table"/"Tel"
word sits after the number on the same line.

**Day-first dates parse.** `14-02-2018`, `14/02/2018`, `14.02.18` — any
numeric date whose US reading is impossible — now resolves day-first
(US ordering still wins when both readings are valid, so `12/02/17` is
December 2), and month-name dates accept a two-digit year or dashes
(`28 Mar 18`, `05-JAN-2017`). A date box that reads something the parser cannot turn into
a date no longer reports "applied to the form" while the date input
stays empty; it says what it read and asks for a redraw or a manual
entry.

**US register tape parses (Walmart, Whole Foods, Costco phone photos).**
`TAX 1 7.000 %` is a tax *rate* line, not a 7.00 tax — a third decimal
or a trailing % never reads as money. A return-policy or promotion line
("purchases made on or after 9/15/2020") can no longer supply the
transaction date. Walmart's `TC#` is the receipt number; the `REF #`
printed beside APPR CODE / NETWORK ID / TERMINAL # is the card
authorization and is ignored. The Invoice / Ref # button is present on
the picker under the receipt (build 47 drew the box but had no button
to assign it to).

**Tilted photos read the right rows.** On a phone photo taken a couple of
degrees off square, the amounts down the right edge of a 2000-pixel
receipt sit a full line below the labels they belong to, and the row
builder for the native engines put them on the neighbouring row — total
survived but subtotal and tax silently took the wrong values (found on
the macOS hardware pass). The engines now report each line's tilt (Apple
Vision from its corner points, Windows OCR from its line grouping) and
the rows are straightened before they are read; verified to 8 degrees.
Also from that pass: the Settings OCR row names the built-in engine
instead of assuming Tesseract everywhere, Apple Vision lists its
recognition languages, and the macOS build's smoke test now proves Vision
survived freezing.

**Desktop launcher:** `--data-dir` (Server Edition scheduled task,
headless test rigs) now relocates the per-user `.env` along with the
data directory; it used to write `DATABASE_URL` into the launching
user's own `%LOCALAPPDATA%` `.env`.

### v2.6.3 — Classes cross over, and report CSVs read ANSI

**Classes now come across from QuickBooks.** A class list export
(File > Utilities > Export > Lists > Class List) previously vanished on
import: the IIF parser only recognized accounts, customers, vendors and
items, so the `!CLASS` section fell through the skip-unknown-sections
path. A transaction IIF never carries the definitions either — CLASS
appears only as a column on split lines — which left no way into the
class list but typing every name into Settings → Classes by hand, and
every transaction citing one failed its document. The list imports now,
ahead of anything that can cite a class, so a single file holding both
the list and the transactions lands in one pass. QuickBooks'
"Parent:Child" subclass paths are kept verbatim (the split lines use
that same path, so this is exactly what makes the two match), inactive
classes arrive archived, and re-importing a list is a no-op. An unknown
class on a transaction still stops that document rather than being
invented — the error now names the list export as the fix. (#69)

**Report-CSV import follow-ups**, from the #62 post-merge review: block
types the Check and Deposit Detail parsers don't handle are now counted
and warned about ("3 'Bill Pmt -Check' block(s) skipped") instead of
being silently dropped, so a full Check Detail export no longer looks
like it imported cleanly when it didn't. CSV uploads also fall back to
Windows-1252 when UTF-8 fails — QuickBooks Desktop's Save-as-CSV
frequently writes ANSI, and a payee like "José" used to 500 the upload.
All four CSV import endpoints got the fix; a file neither encoding can
read returns a guided error. (#67)

### v2.6.2 — Report-CSV imports & field fixes

**Field fixes** (both from a Server Edition user's report, #64/#65):

- Creating a customer or vendor with a blank Email box failed with an
  unexplained "unprocessable entity" — blank email now means "no
  email", and validation errors name the field they're about.
  (Workaround before this release was entering any valid email.)
- The Server Edition install script now copies existing desktop books
  (company files, encryption key, uploads, backups) into the server's
  data home, as the docs always claimed; a wrong run location stops
  with a guided message; and — found reproducing the report on real
  hardware — the startup task could never be registered from the
  normal installed path at all (PowerShell 5.1 mangled the quoting on
  the spaced "Program Files" path and the script printed success over
  the failure). Task creation is fixed and failures now stop the
  script loudly. Field-verified end-to-end on hardware.

### Deposits and checks from QuickBooks report CSVs

The report-CSV path now covers three exports, auto-detected by their
columns on one upload: **Deposit Detail** (each deposit becomes the
journal entry moving its payments from Undeposited Funds to the bank),
**Check Detail** (bank credit + expense debits — including payroll
checks, whose withholding lines credit their liability accounts and
net to the check amount; sign-aware parsing again, proven against a
real customer's export), and the Transaction Detail sales-receipt
report below. Blocks that don't balance or reference missing accounts
error individually with a pointer to import the chart of accounts
first; re-uploads dedup.

### Sales receipts from a QuickBooks report CSV

QuickBooks Desktop can't export transactions to IIF, so the sales-
receipt migration doc pointed Desktop users at a Transaction Detail
report export — which previously had nowhere to land. It does now:
**QuickBooks Interop → Sales Receipts from Report CSV** imports a
"Transaction Detail by Date" export (filtered to Sales Receipt), each
receipt becoming a paid sale + payment with balanced journals.

Shaped by a real customer's export, so the parser handles what real
files contain: applied-deposit contra lines that reduce the total
(sign-aware — an absolute-value parse would inflate them), percentage
tax rows carrying the tax agency's name, deposits-only receipts,
thousands separators, and per-receipt balance checks with clear
errors. Unmatched account names post to default income with a warning;
re-uploads dedup by customer + date + total. Receipt numbers keep the
report's Num where free (SR-prefixed on collision).

### v2.6.1 — The receipt now looks like a receipt

- The printed/saved sales receipt was the unmodified invoice template —
  titled INVOICE, with Due Date, Terms, and Balance Due rows, saved as
  `Invoice_<n>.pdf`. It now renders as a SALES RECEIPT: date only, Sold
  To, Total + Paid (no balance line — nothing is due), filename
  `SalesReceipt_<n>.pdf`, and the same for the email attachment name.
  Found on macOS hardware by the build maintainer during the v2.6.0
  release pass. (#60)
- The PDF's Bill To / Sold To block always prints the customer's name
  now: the template fell back on a `customer_name` attribute only some
  callers stamped onto the invoice, so the direct PDF route printed a
  bare header whenever the customer had no address on file.
- `SHA256SUMS.macos` now also lists the stable-named
  `SlowBooksPro-macos-arm64.dmg`, so the README's direct download can be
  checksum-verified, not just the versioned asset.

### v2.6.0 — Sales receipts: one-screen POS sales + QuickBooks import

For businesses that ring up sales at a counter instead of invoicing:
a QuickBooks sales receipt is an invoice paid at the moment of sale,
and SlowBooks now models it exactly that way — an Invoice flagged
`is_sales_receipt` plus a Payment for the full total, so every
existing report, PDF, export, and void path works unchanged. Schema
migration `c7d8e9f0a1b2` adds the flag (drop-in; new databases need
nothing).

- **Enter Sales Receipts screen** — new sidebar page with a
  one-screen form: customer (with quick-add), payment method,
  check #/reference, deposit-to account (defaults to Undeposited
  Funds), tax, class, currency, and line items. `POST
  /api/sales-receipts` composes the existing invoice and payment
  routes, so numbering, closing-date enforcement, FX, and
  inventory/COGS behave identically to documents entered separately;
  if the payment half fails the invoice half is voided rather than
  left as a stray open balance. Receipts list on their own page and
  no longer clutter the Invoices list (`GET
  /api/invoices?is_sales_receipt=...` filters either way; omitting
  the param returns everything, as before).
- **IIF import: `CASH SALE` blocks** — QuickBooks Desktop's sales
  receipts previously fell into the silently-skipped bucket. They now
  import as paid invoice + payment with balanced journals (deposit
  account from the TRNS header, Undeposited Funds fallback).
  Counter sales with a blank Customer:Job land on an auto-created
  "Walk-In Customer" (reported as a warning); unnumbered receipts get
  the next invoice number, and re-imports dedup by document number or
  customer + date + total.
- **QBO import: SalesReceipt entity** — the QuickBooks Online
  importer pulls sales receipts alongside invoices and payments, with
  the same id-mapping dedup; the QBO page gets a Sales Receipts
  import checkbox (import-only — there is no matching export entity).
- **docs/migrate-from-quickbooks.md** — new guide covering both
  paths, including the fact that Desktop's built-in IIF export is
  lists-only and the clean Transaction Detail report recipe for
  getting sales history out.

### v2.5.3 — API hardening, from a full-surface sweep

Every one of the API's 357 operations was driven end-to-end on Windows
(installer) and Linux (source, PostgreSQL 17); everything that surfaced is
fixed here. No schema migrations; drop-in upgrade from 2.5.x.

**Data-integrity fixes**

- An invalid `pay_type` or `role` on an employee was written as-is and then
  made the row permanently unreadable — one bad `PUT` returned 500 for the
  record *and* for `GET /api/employees` company-wide, with no API-level
  recovery. Both fields are now validated as enums (422 at the edge), the
  same treatment `pay_frequency` and `filing_status` already had. For rows
  corrupted before the fix, `scripts/repair_employee_enums.py` repairs in
  raw SQL (dry-run by default; `--apply` to write).
- The migration dry-run tolerated a one-cent journal imbalance the importer
  then refused, so `ok=true` could precede a mid-import 500. The gate now
  applies the importer's exact-balance rule, including to synthesized
  opening-balance journals.
- Customer and vendor names: blank/whitespace-only names rejected, lengths
  capped to the column width (was: opaque 500 on PostgreSQL, silent
  overflow on SQLite), obviously malformed emails rejected. The CSV and
  IIF importers honor the same rules — an IIF transaction with a blank
  NAME no longer auto-creates an unnamed customer.

**Correctness / API behavior**

- Emailing an invoice (and Settings → "send test email") called
  `send_email()` with a stale signature and could never succeed; both now
  work, report 502 with a pointer to the email log when SMTP fails, and no
  longer double-log.
- Account endpoints return 409 with a real message instead of leaking
  database errors as 500s (delete-with-history, duplicate account number);
  an account can no longer be made its own parent.
- `/openapi.json` no longer requires auth, so the documented agent flow
  ("discover from the spec") works; the spec now declares its bearer
  security scheme, with genuinely public routes exempted.
- API tokens can no longer clear or roll back the closing date, nor set
  the closing-date override password; moving the date forward (tightening)
  is still allowed, and signed-in users are unaffected.
- Machine-originated audit rows (e.g. the token `last_used_at` stamp) are
  attributed to an explicit `system` principal instead of NULL.
- `SlowBooksPro.exe --help` with piped/redirected output hung the frozen
  Windows build forever on an invisible error dialog (UnicodeEncodeError
  under cp1252 inside argparse). Launcher stdio is now total; verified on
  Windows before/after.

**Docs**

- INSTALL.md's native Linux path works as written on PEP 668 distros
  (venv steps, `.env` honored by alembic, APP_DEBUG guidance);
  `.env.example` no longer recommends a FORCE_HTTPS setting the app
  refuses to boot with; README operation count corrected.

**Report display fix**

- Balance-sheet and P&L lines rendered in the app wrapped every amount in
  an absolute value, so a contra-balance account displayed positive while
  the totals summed real signed values — visibly "$100 + $400 + $600 =
  $300" after an unapplied customer payment drove A/R negative (a
  legitimate prepayment). Lines now render signed, matching the totals
  and the PDF output, which were always correct. (#56)

**macOS releases now sign themselves in CI**

- Tag builds sign, notarize, and staple the macOS DMG on the runner using
  the same release tooling the maintainer ran locally, and attach it to
  the release alongside the Windows assets. Starting with this release the
  macOS publisher identity is **Trenton Von Holten** (previously releases
  were signed by the macOS maintainer's own Developer ID).

20 new regression tests (1162 total).

### Native macOS desktop

- Added a signed and Apple-notarized native app for Apple Silicon Macs running
  macOS 14 or newer, distributed as a drag-to-Applications DMG.
- Desktop companies, settings keys, uploads, logs, and backups persist under
  the user's Application Support directory; upgrades never place writable data
  inside the app bundle.
- Bundled PDF libraries and the Cocoa window backend are exercised before a
  build can become a release candidate.

### v2.3.0 — Migration onramps

**Migrate Data** — one page that brings accounting history in from six
systems, each behind the same dry-run-gated engine (nothing is written
until every reconstructed journal balances and, when supplied, the
trial balance reconciles):

- **MYOB** — fully validated against MYOB's own Clearwater sample
  company (101 accounts, 328 journals, ledger balanced to the cent,
  every account reconciling exactly to MYOB's trial balance). Handles
  tab-separated classic exports, dd/mm/yyyy dates, header accounts,
  reused journal IDs, number-only GL rows, duplicate account names,
  and per-type journal file bundles. docs/migrate-from-myob.md walks
  the export flow.
- **GnuCash** — fully validated against real 5.5 exports (multi-split
  transactions, GUID grouping, signed per-split amounts, placeholder
  accounts).
- **Xero** — refactored onto the shared engine (behavior-identical).
- **Zoho Books** — chart validated against a live account's export.
- **Wave** — trial-balance report shape validated against a live
  account's export; supports both debit/credit and signed
  single-amount transaction exports.
- **Sage 50** — account-ID resolution, mm/dd dates, Sage's descriptive
  account types.
- Opening balances: trial-balance residuals that net to zero (the
  source system's account-setup balances, absent from any journal
  export) are detected and imported as one balanced opening journal.

**Dependencies** — refreshed across the board for the release
(FastAPI 0.141, Stripe SDK 15, cryptography 50, argon2-cffi 25,
python-multipart 0.0.32, psycopg2-binary 2.9.12); pip-audit clean.
The route-table introspection tests were taught FastAPI 0.141's new
nested-router shape, with a tripwire so a future shape change can
never silently empty the auth-contract suite again.

### v2.2.0 — The fork-integration release

The largest single release since 2.0: work mined from four community
forks (with per-commit attribution), two new payment processors, and
five major accounting features.

**Online payments — Stripe, PayPal, Square**
- Payment-provider abstraction with one shared, idempotent recorder
  (row-locked; a webhook and a status poll can never double-record).
- PayPal (Checkout Orders v2) and Square (Payment Links) join Stripe;
  enable any combination and the pay page shows a button per processor.
- Desktop installs record payments without webhooks: verified capture
  on the customer's return + a "Check Payment Status" button.
- Fixed: the public Pay button 401'd (checkout route was never
  session-exempt) and the success banner trusted a URL query param —
  it now renders only after provider-verified capture.
- Fixed (found in live sandbox testing): Square leaves paid
  payment-link orders in state OPEN; polling now recognizes them.

**Class tracking**
- QuickBooks-style class dimension on invoices, bills, estimates,
  credit memos, recurring, journals, deposits, and cc charges;
  managed in Settings; immutable "Uncategorized" system default.
- P&L by Class report whose totals reconcile exactly with the plain
  P&L; IIF SPL.CLASS resolves on import.

**Multi-currency**
- Foreign-currency invoices and bills booked at per-document rates
  (Bank of Canada feed prefill, always overridable); the ledger stays
  single-currency so every report and invariant holds exactly.
- Realized FX gain/loss posts automatically on BOTH sides: customer
  payments (A/R) and bill payments (A/P).
- Cross-currency allocations rejected with clear errors; online
  checkout guarded to home-currency invoices.

**Fixed assets**
- Register with per-type account mappings, straight-line and
  declining-balance depreciation runs (one journal per asset, salvage
  floor, idempotent re-runs), disposal with gain/loss, CSV import,
  and a reconciliation report.

**Migration onramps**
- Xero CSV import (chart + general ledger + trial balance) gated by a
  dry-run that verifies every journal balances and cross-checks the
  trial balance before anything is written.
- Opening Balances wizard: guided setup, normal-side posting rules,
  optional auto-balance to equity.

**Banking & interop**
- Bank CSV import for Chase checking/credit and PayPal exports,
  auto-detected by header signature, with content-derived dedup that
  survives re-imports without dropping legitimate same-day duplicates.
- IIF BILL and DEPOSIT transaction blocks (previously silently
  discarded), with strict vendor/account matching and
  duplicates-skipped reporting.

**Reports**
- Printable P&L and Balance Sheet PDFs plus the one-click Financial
  Statements Pack (P&L + Balance Sheet + Trial Balance, page-numbered),
  US Letter or A4 via a new setting.

**Hardening**
- Auth-contract regression suite: every API route proven to 401
  unauthenticated or match a justified-public pattern (295 combos).
- Upload size caps on all import endpoints; CREATE DATABASE identifier
  quoting; decompilation debug strings scrubbed from the DOM with a
  regression scan; version-stable ruff lint gate.

**Community**
Work in this release originates from the forks of Alex Jordan
(@LayoverLogic), Joel Macklow (@joelmacklow), @moshgrossman, and
@amazon1148 — authorship preserved per commit. Thank you.

### v2.1.1 — Windows field fixes (first-machine feedback)

- **Session cookie now reaches every native window and download.**
  pywebview's default `private_mode=True` partitions WebView2 cookie
  storage, so the print-preview/PDF window opened as
  `{"detail":"Not authenticated"}` and CSV/backup downloads failed with
  "Needs authorization" (saving the 401 JSON body as `.json`). The
  desktop shell now uses a persistent shared profile under
  `%LOCALAPPDATA%\SlowBooksPro\data\webview` — PDFs, exports, and
  attachment downloads work, and logins survive app restarts.
- **The installer now installs the WebView2 runtime when missing**
  (silent Evergreen bootstrapper, skipped if already present) instead
  of showing a "runtime is not installed" error on first launch —
  Windows 10 machines without Edge updates hit this.

### Native Windows desktop install (no Docker, no WSL2)

Replaces the WSL2/Docker-Engine Windows setup from PR #1 with a fully
native install: the app runs as a normal Windows process against SQLite,
in its own desktop window (pywebview → WebView2). Desktop-mode groundwork
contributed in PR #14; delivery is a signed Windows installer (see below).

- **Multi-company, QuickBooks-style:** each company is its own SQLite file
  under `%LOCALAPPDATA%\SlowBooksPro\data\companies\`, tracked in a
  `companies.json` manifest. A company picker appears at every launch;
  switching companies = close and reopen. Creating a company runs the real
  `alembic upgrade head` plus the Chart of Accounts seed against a fresh
  file. Company identity/settings already live per-database, so each file
  is fully self-contained.
- **Backups on SQLite:** `backup_service` gains a SQLite branch — backup/
  restore are consistent `.db` snapshots via sqlite3's online backup API.
  Postgres installs keep pg_dump/pg_restore unchanged.
- **Migrations now genuinely run on SQLite:** four ALTER-added FK
  constraints converted to Alembic batch mode and literal `now()` server
  defaults replaced with the dialect-portable `CURRENT_TIMESTAMP`
  (identical semantics on PostgreSQL; these migrations have already run on
  existing Postgres installs and never re-run).
- **Launcher:** `desktop_launcher.py` — env prep with a generated
  `PAYROLL_ENCRYPTION_SECRET`, company picker, uvicorn on 127.0.0.1,
  native window; closing the window stops the server.
- **Delivery is a signed installer**, not setup scripts: the
  `.bat`/`.ps1` bootstrap flow contributed in PR #14 was replaced by
  `SlowBooksPro-Setup-x64.exe` — a PyInstaller bundle (Python and the
  PDF-rendering libraries included, nothing installed system-wide) built
  by CI and code-signed via Azure Trusted Signing, so Windows shows a
  verified publisher instead of a SmartScreen warning.
- The Docker/Postgres multi-company path (separate databases per company)
  is unchanged and still used when `DATABASE_URL` is Postgres.

### Post-merge review fixes (PR #12 follow-up)

A deep review pass after merging the payroll/HR contribution surfaced and
fixed twelve issues plus a round of structural cleanups (commits `af65843`,
`68eb844`).

**Schema / migrations:**

- Six `Employee` columns (`portal_token_last_used`, `portal_token_expires_at`,
  `everify_status`, `everify_submitted_at`, `everify_closed_at`,
  `everify_notes`) and four whole tables (`document_audits`, `login_attempts`,
  `reseller_permits`, `portal_accesses`) existed only in the models — no
  Alembic migration created them. Startup `create_all()` masked the missing
  tables but never ALTERs the existing `employees` table, so employee
  creation, portal access, and E-Verify updates crashed with
  `UndefinedColumn` on any alembic-migrated PostgreSQL.
  `migrations/versions/d0e1f2a3b4c5` adds the columns;
  `migrations/versions/bc3c3c5fd0a6` adds the tables (existence-guarded so it
  works on databases where `create_all` already made them). Verified with a
  full model-vs-schema diff against a scratch Postgres — zero gaps remain.

**Correctness:**

- `app/services/iif_export.py` — payment export filtered with
  `.filter(not Payment.is_voided)`, which Python evaluates to
  `.filter(False)` at query-build time (`WHERE false`), so payment IIF
  exports were always empty. Restored the column comparison.
- `app/routes/invoices.py` — late fees were being applied to DRAFT (unsent)
  invoices: drafts get a terms-derived `due_date` at creation, so they
  qualified as overdue. Filter scoped back to SENT/PARTIAL. Fee rounding
  switched from bare `.quantize()` (banker's rounding) to `_q`
  (ROUND_HALF_UP) to match the rest of the ledger.
- `app/routes/bills.py` — `void_bill` gained the payments-applied guard that
  `void_invoice` already had: voiding a paid bill reversed the full A/P while
  the bill payment's cash JE and allocations stayed on the books,
  double-counting the outflow.
- `app/services/nacha_export.py` — `_split_net_pay` silently dropped
  unallocated net pay when an employee had only PERCENT/FIXED accounts and no
  REMAINDER/FULL account, producing an ACH file that underpaid the employee
  with no error. Now raises `ValueError` (the route maps it to 400).
- `app/services/payroll_service.py` + `app/routes/payroll.py` — the
  $1M/37% supplemental-withholding tier could never fire:
  `supplemental_federal_tax()` implements it but the call site never passed
  `ytd_supplemental`. YTD bonus-run wages are now threaded through
  (`_ytd_supplemental` helper; flat and gross-up paths). Deduction/gross/net
  rounding in the pay-run route unified on `_q` — bare `.quantize(CENT)`
  rounded half-cents the opposite direction from the service.
- `app/static/js/employees.js` + `app/schemas/payroll.py` — the pay-frequency
  dropdown emitted `semimonthly` but the enum value is `semi_monthly`, so
  semi-monthly employees 500'd at flush. JS fixed; `pay_frequency` /
  `filing_status` now typed against the model enums so bad values 422 at the
  edge. Dropped the stale pre-2020 W-4 `allowances` field from the form.
- `app/routes/credit_memos.py` + `app/services/recurring_service.py` — the
  MAX+1 numbering race fix invoices got (retry on `IntegrityError` against
  the UNIQUE constraint) now also covers credit memos and the recurring
  batch. The recurring path retries under a SAVEPOINT so one collision can't
  abort the whole batch; a template that can't get a number is left for the
  next run.
- `app/services/accounting.py` — closing-date enforcement moved inside
  `create_journal_entry()` so every entry point inherits it. Recurring runs,
  IIF/QBO imports, and inventory hooks could previously post into closed
  periods that the UI forbids. Route-level checks kept for earlier, clearer
  errors; `bypass_closing_date` kwarg exists as an operator escape hatch but
  nothing sets it.
- `app/routes/portal.py` — the token-in-URL POST handlers (W-4 elections,
  direct-deposit accounts, PTO requests) resolved the employee without
  writing a `portal_accesses` audit row, while their cookie-based twins
  logged everything. All portal mutations are now audited.
- `app/routes/payroll.py` — the JSON tax-form endpoints (`/forms/w2|w3|940|941`)
  hand-rolled box math that diverged from the PDF path — W-2 box 3 returned
  raw gross with no Social Security wage-base cap. They now delegate to the
  same `compute_w2/w3/940/941` services the PDFs use; the 941 also now counts
  only PROCESSED stubs.

**Hardening / cleanup:**

- ABA check-digit validation (`validate_routing_number`, weights 3-7-1) for
  direct-deposit routing numbers — used by the portal and the employees API;
  previously both accepted any 9 digits, so a typo'd routing number wasn't
  caught until the bank bounced the ACH file.
- `_q`/`CENT` money rounding consolidated onto `app/services/accounting.py`
  (was copy-pasted across ~17 service modules; one divergent copy in
  `inventory_service.py` kept deliberately — it quantizes quantities/costs to
  4 dp).
- Portal token/cookie handler bodies deduped into shared `_save_profile` /
  `_add_bank` / `_request_pto` helpers; `_client_ip` moved to
  `app/services/request_utils.py` (was duplicated in `auth.py` and
  `portal.py`).
- N+1 query fixes: time-entries list + pay-period summary, PTO requests
  list, pay-run deduction loading, and W-2/W-3 generation (one stub fetch
  for the whole year, bucketed in memory, instead of 2+ queries per
  employee).

**Test coverage:**

- `tests/test_closing_date_enforcement.py` — four new service-layer tests
  including the recurring-service path.
- `tests/test_no_nplus1_in_list_endpoints.py` — extended to time-entries and
  PTO list endpoints.
- Routing-number fixtures updated to ABA-valid values (`021000021`).
- Full suite: 458 passed; black/ruff clean.

---

### AP void — `POST /api/bill-payments/{id}/void`

The customer-payment void (`POST /api/payments/{id}/void`) had no AP mirror.
Any voided customer receipt restored A/R cleanly; vendor bill payments could
not be undone at all. This gap is now closed.

**What was added:**

- `app/routes/bill_payments.py` — `void_bill_payment()` endpoint. Acquires a
  `with_for_update()` row-lock on the payment before checking `is_voided`,
  so two concurrent void requests cannot both pass the guard and post
  duplicate reversing JEs. Posts a reversing JE (swaps debit/credit on every
  original JE line). Walks each `BillPaymentAllocation` with a second
  `with_for_update()` lock and restores `amount_paid` / `balance_due` /
  `status` on each bill. Respects the closing-date guard — cannot post a
  reversing JE into a locked period.

- `app/models/bills.py` — `is_voided = Column(Boolean, …)` on `BillPayment`.

- `app/schemas/bills.py` — `is_voided: bool = False` on `BillPaymentResponse`.

- `migrations/versions/c9d0e1f2a3b4_add_is_voided_to_bill_payments.py` —
  Alembic migration adds the column with `server_default=false()`.

- `app/static/js/bills.js` — `BillsPage.voidBillPayment()` wires the new
  endpoint to the UI so the wiring audit passes.

**Test coverage:**

- `tests/test_void_reversal_symmetry.py::test_bill_payment_void_restores_bill_balance`
  — full void cycle: bill paid → void → balance restored, ledger balanced,
  double-void rejects 400.
- `tests/test_closing_date_enforcement.py::test_bill_payment_void_respects_closing_date`
  — reversing JE cannot land in a closed period.

---

### Whole-repo lint & format sweep

`black 24.8` and `ruff 0.6` run against `app/ tests/ scripts/` without an
allowlist — every file is now clean. CI replaced a 30-line per-file allowlist
with a two-line whole-tree gate.

Fixes applied to reach a clean tree:

- **E402** (imports not at top of file) in `app/routes/invoices.py`,
  `app/routes/stripe_payments.py`, `app/routes/reports.py`,
  `app/routes/saved_reports.py`, `app/services/iif_import.py`.
- **E741** (ambiguous `l` variable name) in `app/services/accounting.py`,
  `app/routes/journal.py`, `app/routes/reports.py`,
  `app/services/iif_import.py`, `app/services/tax_export.py`,
  `scripts/repair_rounding_drift.py`.
- **black reformatting** of ~40 files with over-long lines.

---

### Books-balance invariant tests (`test_books_balance_invariants.py`)

Seven cross-feature invariant tests that exercise the entire accounting layer
end-to-end through the API:

1. Every posted JE has `Σ debit == Σ credit`.
2. Full ledger `Σ debit == Σ credit` across all transactions.
3. Balance sheet balances: `A == L + E` (with synthetic Net Income line).
4. A/R aging total matches open invoice balances.
5. A/P aging total matches open bill balances.
6. Analytics A/R widget matches `/api/reports/ar-aging`.
7. P&L net income matches the balance-sheet synthetic equity line.

`_build_scenario()` creates a realistic dataset (3 invoices, 2 bills,
payments at various states) before each invariant check.

---

### Shell-injection AST audit (`test_subprocess_safety_audit.py`)

Four CI-gated static-analysis tests that verify the subprocess/shell call
surface is safe:

1. Zero `subprocess.*` calls in `app/` or `scripts/` use `shell=True`.
2. Zero `os.system` / `os.popen` / `commands.getoutput` in production code.
3. All three subprocess callsites use list-form args (not string
   interpolation).
4. Every bash script in `scripts/` double-quotes all `$VAR` expansions.

Uses `ast.NodeVisitor` for Python files; regex for shell scripts. Runs in
< 1 s. Result: zero vulnerabilities found in the codebase.

---

### Void-reversal symmetry tests (`test_void_reversal_symmetry.py`)

Six property-based invariant tests for void semantics:

1. Full payment void restores invoice balance and keeps ledger balanced.
2. Partial payment void restores only the voided portion.
3. Bill-payment void restores bill balance, keeps ledger balanced, double-void
   rejects 400.
4. Invoice void (no payments applied) → status VOID, balance\_due 0, ledger
   balanced.
5. Invoice void with payments applied rejects 400/409 (would double-reverse
   A/R).
6. Double-void of same payment rejects or is a no-op — never posts a second
   reversing JE.

---

### Closing-date exhaustive sweep (extended `test_closing_date_enforcement.py`)

Expanded from 3 to 13 tests. Added `test_bill_payment_void_respects_closing_date`
(the AP void guard), plus nine exhaustive sweep tests covering every
direct-create route that accepts a user-supplied date and posts a JE:
invoices, bills, payments, bill-payments, credit memos, journal entries,
CC charges, deposits, batch payments.

---

### IIF round-trip tests (`test_iif_round_trip.py`)

Three tests verifying the Intuit Interchange Format export/import pipeline:

1. Chart-of-accounts export → reimport preserves all accounts by number.
2. Customer names with metacharacters (`\t`, `\n`) are sanitized on export;
   the sanitized record can be reimported cleanly.
3. Invoice TRNS + SPL rows sum to zero (double-entry identity): the A/R debit
   plus income credits plus tax credit == 0.

---

### Production-readiness sweep (rounding / races / N+1 / closing-date / secrets)

A 19-commit program-wide audit of every JE-posting path and money
boundary in the codebase. All 452 tests pass; live walkthrough
exercised every flow listed below.

**Money math — rounding drift fixed at the source.**
The class of bugs: `qty * rate` was stored to `Numeric(12, 2)` columns
without being quantized first. SQL rounded each line on the way in,
so `sum(line.amount)` no longer equaled the stored `subtotal` after a
round-trip. Fix: every per-line money expression now goes through
`_q()` (ROUND_HALF_UP at 2 decimals) **before** being assigned. Applied
to invoices, bills, POs, estimates, credit memos, and the recurring
invoice generator. `compute_line_totals()` is the single canonical
helper. `scripts/repair_rounding_drift.py` detects and repairs
pre-fix rows (dry-run by default; `--apply` writes).

**Auto-number races — IntegrityError retry on every doc series.**
`SELECT MAX(num) + 1` followed by `INSERT` has no lock. Two concurrent
creates would both see the same MAX and collide on the UNIQUE
constraint. `create_invoice`, `create_po`, and `create_estimate` now
catch `IntegrityError`, roll back, and retry up to 10 times. Pinned
by `tests/test_invoice_number_race.py`.

**N+1 SELECT storm — eager-loaded every list endpoint.**
`for inv in invoices: inv.customer.name` was firing one SELECT per
row. Added `joinedload(.customer)` + `selectinload(.lines)` to
invoices, bills, POs, estimates, payments. Also clamped `skip`/`limit`
on every list route (1 ≤ limit ≤ 1000; skip ≥ 0). Pinned by
`tests/test_no_nplus1_in_list_endpoints.py`.

**Closing-date enforcement — plugged three bypass paths.**
A code audit found three routes that posted dated JEs without calling
`check_closing_date`:
- `POST /api/purchase-orders/{id}/convert-to-bill`
- `POST /api/estimates/{id}/convert`
- `POST /api/payroll/{id}/process`

Each one let an operator land a JE into a closed period by routing
through a "convert" or "process" verb instead of the direct create.
All three now call the guard. Pinned by
`tests/test_closing_date_enforcement.py`.

**Stripe webhook idempotency under contention.**
Stripe retries with backoff; two webhook deliveries can land
milliseconds apart. The check-then-insert against `Payment.reference`
let both pass the existence guard and create duplicate payments. Fix:
`with_for_update()` on the invoice row before the idempotency check,
so the second arrival serializes behind the first and sees the
already-recorded payment.

**Settings — secret redaction on GET.**
`GET /api/settings` was returning `stripe_secret_key`,
`smtp_password`, `closing_date_password`, and the QBO tokens in
plaintext. Fix: response runs through `_redact_secrets()`, which
replaces any non-empty secret with `"********"`. `PUT` treats the
placeholder as a no-op so a UI round-trip can't overwrite the real
value with `"********"`. Pinned by `tests/test_settings_redaction.py`.

**Input validation at the boundary.**
Schema-level rejection of impossible inputs: zero-line invoices /
bills / POs / estimates (422), negative quantity / rate / hours (422),
zero or negative payment amounts (400), payment allocations exceeding
invoice balance (400), duplicate `(vendor_id, bill_number)` pairs
(409). 17 tests in `tests/test_input_validation.py`.

**Payment void race.**
`void_payment` walked allocations and decremented `invoice.balance_due`
without locking. Concurrent voids could double-credit. Fix:
`with_for_update()` on both the payment and each invoice in the
allocation loop.

**Reconciliation drift.**
`sum(float(t.amount) ...)` over hundreds of cleared transactions
produced sub-cent float drift that made a truly-zero difference
display as `$0.00000001`. Replaced with `Decimal(str(...))`
arithmetic; convert to float only at the JSON boundary.

**Analytics AR aging consistency.**
The dashboard widget bucketed by **days-since-invoiced**; the
`/api/reports/ar-aging` endpoint bucketed by **days-past-due**. Same
data, different bucket → operator confusion. Analytics now matches
the report.

**Balance sheet — synthetic Net Income equity line.**
With no equity accounts holding transactions, the balance sheet
showed `Total Equity = 0` even though the books balanced. Now
computes net income from income/COGS/expense accounts and appends a
synthetic "Net Income (current period)" line to equity. A − L − E = 0.

**AR aging filter — include DRAFT.**
Aging was filtering `[SENT, PARTIAL]` only, hiding draft invoices with
open balances. Now `[DRAFT, SENT, PARTIAL]` at all 10 filter sites.

**Schema response types — Decimal not float.**
`BillResponse`, `BillLineResponse`, `POResponse`, `CreditMemoResponse`
were serializing money as `float`. Now `Decimal`. Round-trip stays
exact through the wire.

**Error handling — 4xx / 5xx mapping.**
`get_1099_pdf` was 500ing on a `ValueError` (not-found case); now
404. `restore_backup` always returned 500 regardless of cause; now
maps to 400 / 404 / 500. `low_stock_items` now surfaces oversold
inventory (`qty < 0`) regardless of reorder_point.

**IIF export — tab/newline sanitization.**
A vendor name with a `\t` in it would split that field into two on
import elsewhere. `_iif_clean()` now strips `\t\r\n` from every
field value before emission.

**Payroll input validation.**
`PayStubInput` schema rejects negative hours / overtime / deductions
/ gross_override at the boundary.

**IIF import — quantize SPL amounts.**
`_import_invoice` and `_import_estimate` now `_q(abs(...))` each SPL
amount before accumulating, matching the rounding semantics of
native invoice creation.

**Decompressed inventory restore audit, SSRF hardening, proxy
correctness** (batch 3 of the earlier enterprise eval) — see commits
`749b96e`, `f0c5816`, `87c0222`.

### Red-team pass on WC3D's Jinja2 XSS fix
WC3D's commit `ca6182f` enabled `autoescape=True` on the two Jinja2
Environments he found (`app/routes/public.py`,
`app/services/pdf_service.py`). A red-team sweep of every other
Jinja2 construction in `app/` turned up **one more spot** missing
the same fix:

- `app/services/email_service.py:139` — `SandboxedEnvironment()`
  (used to render admin-editable email templates with customer-
  supplied data injected as context). Fixed:
  `SandboxedEnvironment(autoescape=True)`.

- Same file, line 156–164 — when the file-based template fails, the
  fallback path was f-string-interpolating `invoice.customer.name`
  directly into an HTML body. Routed through `html.escape()` now.

Added `tests/test_jinja_autoescape_audit.py` — walks every
`Environment(...)` / `SandboxedEnvironment(...)` call in `app/`
(with a proper balanced-paren walker, since `Environment(loader=
FileSystemLoader(...))` defeats a naive `[^)]*` regex) and fails CI
if any one is missing `autoescape=`. The rule can't drift back.

Also verified the JS side: `toast()` uses `textContent`, so all
`toast(\`...${user.name}...\`)` calls are safe by construction;
`openModal()` uses `textContent` for the title (safe) and
`innerHTML` for the body (relies on per-call `escapeHtml()`, which
36 of 40 JS files use — the remainder don't render user-strings).
The broader JS-innerHTML-XSS class is a separate concern already
tracked under the CSP-unsafe-inline-cleanup item in `docs/todo.md`.

### Layout: `alembic/` → `migrations/`
Database migration scripts moved from `alembic/` to the more
conventional `migrations/` at the top level. `script_location` in
`alembic.ini` updated; references in CONTRIBUTING, PR template, and
docs all retargeted. The `alembic` CLI command itself is unchanged
(reads alembic.ini for its script_location), so `alembic upgrade
head` in `docker-entrypoint.sh` keeps working. Git tracked the moves
as renames, so blame history is preserved.

### Schema-wide date-collision fix (the rest of jake-378's pattern)
jake-378 previously fixed the `date: date` field-name-shadows-type
collision in `app/schemas/invoices.py` and `estimates.py` (commits
48cdb79, e12bbb1). A quick reproducer confirmed **pydantic 2.13 still
has the same bug**:

```python
class Update(BaseModel):
    date: Optional[date] = None   # Optional[<the field>] not Optional[date]
                                   # -> "Input should be None" on every value
```

Same pattern existed in **9 more schemas** (banking, bills, cc_charges,
credit_memos, deposits, journal, payments, purchase_orders,
time_entries) — applied jake's `from datetime import date as dt_date`
rename uniformly across all of them. Added
`tests/test_schemas_audit.py` to lock in the rule so the bug can't
drift back in via a new schema file. (296 tests now passing, up from
295.)

### PostgreSQL version doc alignment
Compose files (both dev and prod) already ship `postgres:17-alpine`,
but `README.md`, `INSTALL.md`, `docs/development.md`, and
`docs/operations.md` all said "PostgreSQL 16" or `brew install
postgresql@16`. Same lag-vs-reality pattern as the Python version
fix. Docs now match what's actually deployed (17).

### Dependency upgrade pass
Five hard-pinned (`==`) deps in `requirements.txt` were months behind.
Pins relaxed to floor-and-cap ranges so future patch/minor bumps land
without needing a release. All upgrades are stable 2.x → 2.x or
patch-only; no API churn expected. pip-audit on the new requirements
remains clean (zero known CVEs).

| Dep | Was | Now | Installed (verified) |
|---|---|---|---|
| `alembic` | `==1.13.3` | `>=1.16.0,<2.0` | 1.18.4 |
| `sqlalchemy` | `==2.0.35` | `>=2.0.40,<3.0` | 2.0.49 |
| `pydantic` | `==2.9.2` | `>=2.11.0,<3.0` | 2.13.4 |
| `pydantic-settings` | `==2.5.2` | `>=2.10.0,<3.0` | 2.14.1 |
| `uvicorn[standard]` | `==0.30.6` | `>=0.32.0,<1.0` | 0.47.0 |

Tests: 295 passing on the upgraded set (no source changes needed).

### Python version doc alignment
`README.md`, `INSTALL.md`, and `docs/development.md` all said "Python
3.12" or "3.12+", but the Dockerfile, every CI job, and the CVE
comments in `requirements.txt` reference Python 3.13. Docs now say
3.13 (the actual tested version); INSTALL.md notes that 3.12 may work
but isn't gated by CI.

### CRM-side UX additions
- **Customer Details modal** — clicking a customer row now opens a
  single-screen popout (no sub-tabs) with billing/shipping addresses,
  autosaving notes, attached reseller permits, recent invoices, and
  recent payments. Closes the "where do we put notes for everyone to
  see?" gap.
- **Reseller permits module** — new `#/reseller-permits` page with
  expiring-soon strip, per-state format validation (WA 9-digit, CA
  9-12, TX 11), copy-permit/business-name/tax-ID buttons, and a
  unified Verify workflow that opens the state's official lookup site
  in the default browser (`window.open('_blank', 'noopener,noreferrer')`
  after a confirm dialog) then stamps `last_verified_at` / disables
  with an inactive marker. Backend has CRUD + `/expiring` +
  `/validate-format` + `/mark-verified`. Pure record-keeping — there
  is no fake "API call" to the state; the operator does the lookup,
  we record the verification trail.
- **Admin Sign Out button** — topbar now has a dedicated logout button
  that POSTs `/api/auth/logout` and reloads to the splash page. The
  endpoint was live; only the button was missing.

### Test infrastructure
- **Bidirectional wiring audit** — `tests/test_wiring.py` already
  asserted every JS `API.*` call resolves to a route; it now also
  asserts every backend `/api/*` route has a JS caller (or is on the
  `_INTENTIONAL_BACKEND_ONLY` allowlist). The catch-all collector
  picks up template-literal paths (including paths assigned to a
  variable before `API.post(url, …)`), `href=`/`action=` attributes
  in JS-rendered HTML, and `window.open('/api/…')`. Pre-substitutes
  `${…}` blocks before regex matching so nested `encodeURIComponent`
  expressions don't break the path capture. Each allowlist entry now
  carries a comment explaining *why* the route has no SPA caller
  (admin-only, scheduled job, drill-down endpoint shadowed by the
  bundled `/dashboard` response, future UI tab, etc.).
- **Audit hook coverage in tests** — `conftest.py` was creating a
  fresh per-test session factory but never re-attaching the
  `after_flush` audit hook to it, so the entire audit-log mechanism
  was silently bypassed in every existing test. The fixture now calls
  `register_audit_hooks` on the per-test session factory. A new
  matrix test (`test_audit_log_covers_new_entities_but_skips_audit_tables`)
  asserts a ResellerPermit insert lands in `audit_log` and a
  PortalAccess insert does NOT (it's already an audit-flavored table).
- **`_SKIP_TABLES` curated** — `audit_log` was the only entry; added
  `portal_accesses`, `login_attempts`, `document_audits`, and
  `email_log` (every one is itself an audit/log table, and double-
  logging into `audit_log` would just add noise and create a future
  recursion footgun if any of them ever gains a trigger-set `id`).

### Payroll / HR UI additions
- **Portal-token admin view** — Employee Details > Portal Access now
  shows expires-at (red when <30 days), last-used-at, and a
  collapsible recent-access log pulled from `portal_accesses`.
- **PTO accrual editor** — `#/hr/pto` gained an Employee Accruals
  section with enroll-employee-in-policy form and per-row "Run Accrual"
  prompt. Closes the gap where admins had to enroll employees via curl.
- **E-Verify case tracking** — schema additions (`everify_status`,
  `everify_submitted_at`, `everify_closed_at`, `everify_notes`),
  GET/PUT `/api/employees/{id}/everify` endpoints, and a new section
  in the Employee Details modal with color-coded status. Pure
  record-keeping — the federal E-Verify submission still happens via
  the official portal or a vendor; this stores the case so DHS
  inspections find it in one place.

### Partial CSP tightening
- index.html's 11 inline `onclick=`/`oninput=` handlers moved to a new
  `app/static/js/bootstrap.js` that wires them via `addEventListener`
  after DOMContentLoaded. The static shell page now has zero inline
  handlers — would work under a stricter CSP today.
- `'unsafe-inline'` stays in `script-src` and `style-src` because the
  JS-rendered modal templates across the rest of the app still emit
  inline handlers + styles. Removing those is a multi-file refactor
  documented in `docs/todo.md`. Honest accounting added to
  `docs/security-hardening.md`.

### Polish
- `docs/release-checklist.md` section 4 (TLS) now mentions optionally
  submitting the domain to the HSTS preload list once TLS is locked in.

### Audit + ops automation
- **Portal access audit log** — new `portal_accesses` table records
  every authenticated and unauthenticated portal hit (employee_id, IP,
  truncated UA, path, success). Mirrors `LoginAttempt` and gives
  forensic queries something more granular than `portal_token_last_used`.
- **Encryption key rewrap CLI** — `python -m app.services.encryption
  rewrap` re-encrypts every bank-PII blob under the current key, so
  rotation can actually complete (transparent reads via PREV fallback
  was already shipped). Supports `--dry-run`.
- **Wiring audit as a unit test** — `tests/test_wiring.py` grep-and-
  resolves every JS `API.*` call against the registered FastAPI routes.
  Catches typos and stale paths automatically — CI fails when a JS
  caller goes nowhere.
- **End-to-end portal test** — single test walks the entire portal
  lifecycle (mint → claim → 5 cookieless pages → POST PTO → logout →
  cold-401 → force-expire → rotate → claim again).
- **Weekly `pip-audit` GitHub Action** — Sunday cron, opens a
  security-labeled issue on findings (de-duped), fails the workflow run.

### Frontend polish
- **Drag-and-drop document uploads** on Employee Details > Documents.
- **Portal logout button** in `portal/base.html` nav.
- **Branded portal favicon** — `/portal/favicon.ico` serves the
  employer's company logo so each customer's portal carries their own
  bookmark icon.

### Bug fix
- Pay-stub PDF was rendering accountable-plan reimbursements as
  positive line items in the **Deductions** table. Now they have their
  own **Additions to Net (non-taxable)** table above net pay. Net-pay
  math was always right; the display was confusing.

### Tax forms — PDFs, audit hashes, the works
- **WeasyPrint PDF endpoints** — `POST /api/payroll/forms/{w2,w3,940,941}/.../pdf`
  render real printable forms (Acme Co. branded, masked SSN, full box
  data). The existing JSON endpoints stay for future e-file integration.
- **Document audit hashes** — every tax-form PDF carries a SHA-256
  content hash and an audit ID in the footer. Backed by a new
  `document_audits` table with three lookup endpoints
  (`/api/document-audits`, `.../verify/{hash}`, etc.). An auditor with
  the PDF can recompute the hash and confirm authenticity against
  the trust-anchor row.

### Payroll / HR
- **Time-entry → pay-run auto-population** — the pay-run form now has
  a "Use approved time entries" checkbox + live-preview column showing
  unpaid approved hours per employee. Backend was already wired; only
  the frontend opt-in was missing.
- **PTO year-end carryover automation** — new
  `POST /api/pto/accruals/year-end-carryover?target_year=YYYY` endpoint
  caps every accrual at its policy `max_carryover` and resets YTD
  counters, returning a per-row before/after summary.
- **Portal cookie session** — after the first `/portal/{token}` claim,
  the token moves into a `HttpOnly Secure SameSite=Strict` cookie and
  every subsequent URL is cookieless. No more Referer leak, browser
  history, or shared-bookmark exposure. Backward-compat: emailed
  `/portal/{token}` links still work — they just redirect through the
  claim flow once.
- **Portal branding** — every page renders the employer's company name
  and logo in the header (was generic "Employee Portal").
- **State new-hire report PDF branding** — same treatment.

### Authentication / session hardening
- **Login attempt audit log** — new `login_attempts` table records
  every success and failure (IP, UA, timestamp). Catches the slow
  brute-force attacker who paces under the 5/min rate limit.
- **Session rotation on login** — `request.session.clear()` before
  issuing the auth flag, defense-in-depth against session fixation.
- **Idle session timeout** — sliding window via
  `SESSION_IDLE_TIMEOUT_SECONDS` (default 14400s = 4 hours). Sessions
  past the threshold get 401'd and cleared.

### Security
- **App-level `HTTPSRedirectMiddleware`** + HSTS (2-year, includeSubDomains,
  preload) when `FORCE_HTTPS=true`. Session cookie carries `Secure` flag
  in the same conditional.
- **Content-Security-Policy** — `frame-ancestors none`, `object-src
  none`, `form-action self`, Stripe origins allowlisted.
- **Startup fail-hard checks** (production only): refuses to start if
  `PAYROLL_ENCRYPTION_SECRET` is the dev default, `DATABASE_URL` lacks
  `sslmode`, or `FORCE_HTTPS=false`.
- **Portal token expiry** — 1-year hard + 90-day sliding idle. Expired
  tokens return `410 Gone`.
- **Portal headers** — `Referrer-Policy: no-referrer` and
  `Cache-Control: no-store` on every portal response.
- **Encryption key versioning** — bank PII ciphertext now prefixed with
  `v1:`. `PAYROLL_ENCRYPTION_SECRET_PREV` env var supports
  zero-downtime key rotation; decrypt tries current key first, then
  previous.
- **Per-endpoint rate limiting** — portal at 30/min GET / 10/min POST,
  joining the existing 5/min on login.

### Dependency CVE pass
Bumped requirements.txt to close known CVEs surfaced by `pip-audit`:
- `cryptography` — cap raised from `<44.0` to `<47.0`, floor `46.0.5`
  (closes PYSEC-2026-35, CVE-2024-12797, CVE-2026-26007, etc.)
- `fastapi` — bumped from `0.115.0` to `>=0.121.0,<0.122` to allow
  starlette `0.47+`
- New explicit `starlette>=0.47.2,<0.50` pin (closes CVE-2024-47874,
  CVE-2025-54121)
- New explicit `pyjwt>=2.10.0,<3.0` pin (override intuit-oauth's
  transitive 2.7.0 with known CVE)

`pip-audit -r requirements.txt` now reports **zero known
vulnerabilities**.

### Wiring fixes
Spider-web audit of every `API.*` call against every `@router.*`
handler caught four real breakages:
- 3× `API.delete()` typos (`API.del` is the actual export) — `employees.js`,
  `deductions.js`
- Missing `GET /api/pto/policies/{id}` and `PUT /api/pto/policies/{id}` —
  the policy-edit form was 404'ing
- `/approve` and `/reject` alias routes for the PTO `/decision` endpoint —
  the buttons were hitting non-existent paths

### Docs + repo conventions
- **`CONTRIBUTING.md`**, **`.github/PULL_REQUEST_TEMPLATE.md`**,
  **`.github/ISSUE_TEMPLATE/{bug_report,feature_request,config}.{md,yml}`** — the
  standard set this size of repo should have had.
- **`docs/hipaa-compliance.md`** — Security Rule mapping, 8-gap honest
  assessment, deployment recommendations.
- **`docs/security-hardening.md`** + **`docs/wiring-audit.md`** + **`docs/todo.md`** — engineering
  logs for the hardening pass, the wiring audit methodology, and the
  internal TODO scratchpad.
- README de-Phased / de-Tiered — that history now lives in this
  CHANGELOG file instead of cluttering the user-facing readme.

### Cleanup
- **Alembic revision collision fixed** — tier1 was sharing
  `f6a7b8c9d0e1` with the Phase 11 inventory migration. Renamed to
  `f7a8b9c0d1e2`; chain is now linear.
- `test_frontend_pages.py` moved from repo root to
  `scripts/integration_test_frontend.py` (it's a live-HTTP integration
  script, not a unit test).
- `app/templates/invoice_pdf_v2.html` deleted — added 5 weeks ago but
  never wired into `pdf_service.py`.
- `backups/` directory kept tracked (via `.gitkeep`) but contents
  gitignored so dumps don't accidentally land in commits.

### Test coverage
297 tests passing. Up from 119 at the start of this branch's work.
All previously-passing tests still pass.

### Docs reorganization
Root now keeps only `README.md`, `INSTALL.md`, `SECURITY.md`,
`CHANGELOG.md`, `CONTRIBUTING.md` (the conventional set). Everything
else moved into `docs/`.

## [2.0.0] — May 2026

### Added
- **Analytics dashboard** at `#/analytics` — KPI cards plus four charts
  (12-month revenue line, expenses doughnut, A/R+A/P stacked bar,
  90-day cash forecast), MTD/QTD/YTD period selector, CSV/PDF export
  with branded headers.
- **AI Insights** — Optional one-shot executive brief (3 observations /
  3 risks / 3 recommendations) with seven supported providers (xAI Grok,
  Groq, Cloudflare Workers AI, Cloudflare self-hosted gateway, Anthropic
  Claude, OpenAI, Google Gemini). Bring-your-own-key, encrypted at rest.
- **AI Predefined Analyses** — 11 curated actions across 5 categories,
  replacing the earlier free-form chat (more reliable across providers).
- **Inventory ledger** — Perpetual inventory with weighted-average cost,
  automatic COGS journal entries on every sale, reorder points,
  Adjust modal for add/remove/set-to-count.
- **Drill-down reports** — P&L and Balance Sheet rows are click-through
  to source transactions with running balance and source-doc links.
- **Saved Reports** — Name and one-click rerun favorite report configs.
- **Duplicate detection** — Fuzzy matching on customer/vendor names with
  a confirm-and-create-anyway dialog.
- **Setup wizard** collects operator name + email + company name + email
  + password (was password-only).
- **Branded headers** on PDF/CSV exports (SlowBooks Pro 2026 wordmark +
  company logo).

### Changed
- AI provider config moved from a modal to a Settings sub-page with a
  curated model dropdown and Custom escape hatch.
- Items form gained the full inventory toolset (track checkbox, qty,
  reorder point, asset account).
- Customers/Vendors gained the duplicate-warning confirm dialog.

### Security
- **Single-user authentication** — Argon2id-hashed password, session
  cookie (`same_site=strict`, 30-day TTL).
- **Rate limiting** — slowapi at 5 logins/minute per IP.
- **Security headers** — X-Content-Type-Options, X-Frame-Options DENY,
  Referrer-Policy, Permissions-Policy on all responses.
- **CORS lockdown** — explicit origin allowlist, no wildcards.
- **Path traversal protection** — backup and attachment endpoints use
  `Path.is_relative_to()`.
- **Atomic secret writes** — session key uses `mkstemp` + `os.replace()`.
- **Fernet encryption** for AI provider API keys.
- **SSRF protection** — AI provider URLs validated against private IPs
  and metadata endpoints.
- **Constant-time secret compare** in the Cloudflare Worker gateway.
- **Schema-validated AI config payloads.**
- **CSV formula injection protection** — exports neutralize `=`, `+`,
  `-`, `@` cell prefixes.
- **Non-root Docker** — container runs as UID 1000.

### Performance
- Analytics dashboard: 10 SQL queries, ~26 ms engine on 3,000 invoices
  plus 1,500 bills.
- Test suite runs in under 30 seconds with zero network dependencies.

### Fixed
- Dark mode now works on every report subtotal row (missing `--gray-50`
  definition).
- `--text-main` typo fixed.

## Earlier releases

Internal build history before v2.0.0 lived under "Phases" 1-11. A
recap of what each phase covered:

| Phase | Scope |
|-------|-------|
| 1 | Foundation — audit log, full-text search |
| 2 | Accounts Payable — POs, bills, bill payments, credit memos |
| 3 | Productivity — recurring invoices, batch payments |
| 4 | Communication & Export — CSV import/export, uploads |
| 5 | Advanced integration — bank import (OFX/CSV), tax export, backups |
| 6 | Companies, employees, payroll |
| 7 | Online payments (Stripe) |
| 8 | QuickBooks Online sync |
| 9 | Analytics + journal entries + deposits + credit-card charges + checks |
| 9.5 | AI Insights layer |
| 9.7 | Single-user authentication, rate limiting, security audit pass |
| 10 | Bank rules, budgets, attachments, email templates |
| 11 | Inventory ledger, drill-down reports, fuzzy duplicate detection, saved reports |

The payroll/HR module was layered separately:

| Tier | Scope |
|------|-------|
| 1 | Onboarding checklists, time entries, PTO |
| 2 | Deductions, garnishments, gross-up calculator |
| 3 | Tax forms (W-2/W-3/940/941), employee self-service portal |

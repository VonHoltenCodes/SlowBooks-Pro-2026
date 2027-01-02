# Payroll and HR

SlowBooks runs payroll in-house: employees, pay runs with federal and state
withholding, direct deposit files, W-2/W-3/940/941 and the state SUI
report, benefits and garnishments, time entries and time off, new-hire
onboarding, and a self-service portal for employees. This document is the
reference for where each piece lives and how the routes fit together; the
state tables are in [state-withholding.md](state-withholding.md).

**Who can use it.** Payroll and HR need an administrator signed in, or a
Bookkeeper whose sign-in an administrator ticked **Can run payroll** on
(Settings → Users and security → Users; #2010). Other Bookkeeper sign-ins,
accountant and read-only sign-ins, and every API token without the same box
(a token is never an administrator since 2.29.0; older administrator tokens
stopped working in 2.31.2), are refused on `/api/payroll`, `/api/benefits`,
`/api/deductions`, `/api/onboarding`, `/api/tax-forms`,
`/api/document-audits` and the employee portal-token, bank-account and YTD
routes. With the box, a Bookkeeper runs pay, prints stubs and the tax forms,
keeps benefits, garnishments and union payroll, and adds and edits employees
with their pay. An administrator is still needed for an employee's bank
accounts, documents, E-Verify and portal sign-in, the full Social Security
number, the direct deposit file, onboarding and the review of weekly
timesheets; what the box reaches is listed in
[server-edition.md](server-edition.md#can-run-payroll-on-a-bookkeepers-sign-in). Payroll forms stay on the calendar year whatever fiscal year the
company reports on.

---

## Federal withholding

Federal income tax follows IRS Publication 15-T's percentage method for
automated payroll systems: the STANDARD and Step 2 checkbox schedules
for single, married filing jointly and head of household, the Step 3
credits and Step 4 amounts from the employee's W-4, the 22% supplemental
rate (37% over $1,000,000), Social Security 6.2% to the year's wage base,
Medicare 1.45% plus the 0.9% additional over $200,000, FUTA 0.6% on the first
$7,000 (`app/services/payroll_service.py`, each constant with the publication
it came from). Tables are kept by year and a pay run uses its pay date's
(#818): 2025, 2026 and 2027 federal schedules, and each state's tables for the
years SlowBooks has them. A run dated earlier than a state's oldest tables
(back-dated 2025 payroll entered during a conversion, say) uses the nearest
year's and carries a warning saying so, wherever the run is read (a run an
earlier version made shows it too: that version kept one year's tables).
A run is refused, before anything is written, when its pay date's year has
no federal schedules; that refusal has no override. A run whose pay date is
later than the newest year a stub's work or withholding state has tables for
(#835) is also refused by default, with a sentence naming the state and how
to go on, but payroll is never blocked because a state has not published
(#1590): on the pay run form a person ticks "Figure Tennessee with its 2026
tables" (the form shows the tick after the refusal, unticked), and the run
is made with that state's withholding, unemployment wage base and other
state items from the newest year SlowBooks Pro keeps for it, while the
federal figures stay the pay date's year. Figures of the pay date's year the
state has already published replace the matching ones of those tables (#1392;
`app/services/state_tax/published_2027.py` lists each one and what it
replaces, or why it replaces nothing): a 2027 Rhode Island run takes TDI at
1.2%, not 2026's 1.1%. The run records the choice
(`pay_runs.prior_state_tables`, e.g. `GA:2026`) and each stub the published
figures it was figured with; the run's view says "Tennessee figured with 2026
tables (chosen when the run was made)", and for a state with published
figures names them. The audit log
has an `OVERRIDE` row on `pay_runs` naming the person, the run, and each
state with its tables' year. The request field is `use_prior_state_tables`;
it is left out of the published API schema, and a request made with an API
token (an AI assistant's) is refused with a sentence saying a person must
make the choice in the app. A state that has the year's tables needs no tick
and records nothing. 2027 state tables are added state by state as each
state publishes them (California, New York and Washington in their engines,
the others in `app/services/state_tax/tables_2027.py`). The states with 2027
tables (as of 2026-12-24) are Alabama, Alaska, Arizona, California, Colorado, Connecticut, the
District of Columbia, Florida, Idaho, Illinois, Indiana, Iowa, Kansas, Kentucky, Maine, Michigan,
Minnesota, Missouri, Montana, Nebraska, Nevada, New Hampshire, New Jersey, New York, North Carolina, Ohio,
Oklahoma, Oregon, Pennsylvania, South Carolina, South Dakota, Texas, Utah, Vermont, Virginia,
Washington, West Virginia, Wisconsin and Wyoming (#835, #1392, #1590). The
other twelve (Arkansas, Delaware, Georgia, Hawaii, Louisiana, Maryland,
Massachusetts, Mississippi, New Mexico, North Dakota,
Rhode Island and Tennessee) wait for their states to
publish; `docs/state-withholding.md` says, state by state, what each one
waits for. A
state's 2027 tables are its 2027 publication, or the withholding table it
still has in force on 2027-01-01 (no end date, no year limit, no revision
announced): Alabama, the District of Columbia, Idaho, Kansas, New Jersey, Ohio, Utah, West
Virginia and Wisconsin are figured that way. The 2027 federal schedules are
Publication 15-T (2027)'s, final, dated Dec 2, 2026 (`FEDERAL_2027_SOURCE`
names it): a 2027 pay date is figured when every stub's work and withholding
state has 2027 tables (or the stub has no work state, so no state taxes),
and refused, naming the states, when one does not, until a person ticks to
figure those states with their 2026 tables and the 2027 figures they have
published. A 2028 pay date is refused until
Pub 15-T (2028).

Washington PFML's employer share and Paid Leave Oregon's apply by headcount:
the pay run counts the company's active employees and charges the employer
share only from those sizes, Oregon by every employee (25 or more), Washington
by the employees working in Washington (50 or more); the employee's share is
withheld either way.
Settings → Payroll and checks → Paid Leave Employer Share outranks the count
per state (#825, `payroll_wa_pfml_employer_share`,
`payroll_or_paid_leave_employer_share`): yes or no as ESD or OED determined,
or `headcount` (the default) to follow the run's count. Set to yes or no, the
stub and the run say which applied and why, and the run warns, naming the
setting, when its headcount disagrees (`app/services/state_tax/employer_share.py`).

## State withholding

All 50 states + DC: dedicated engines for WA / CA / NY / OR, a table-driven engine for the rest (`app/services/state_tax/tables.py`). Parameters, sources and the employee inputs (allowances, extra withholding, elected rate, local rate) are in [state-withholding.md](state-withholding.md). Reciprocity in `state_tax/reciprocity.py`.

State unemployment tax (SUTA) is figured at one rate, `SUTA_RATE` in the
install's `.env` file (a decimal; the default `0.012` is 1.2%), and that
rate applies to every company and every state on that install. Before the
first pay run, set it to the rate your state assigned you and restart the
app; the file is `%LOCALAPPDATA%\SlowBooksPro\.env` in the Windows app,
`~/Library/Application Support/SlowBooksPro/.env` in the macOS app, and
the `.env` in the install folder on a Docker or native install.

New Pay Run takes each hourly employee's total hours and pays them all at
the regular rate. To pay overtime and double time, enter the hours as time
entries, approve them, and tick **Use approved time entries** on the pay run.

## Onboarding, time entries and time off

### Models

| File | Class | Purpose |
|------|-------|---------|
| `app/models/hr.py` | `OnboardingChecklist`, `OnboardingTask` | 8-task new-hire checklist with sign-off |
| `app/models/time_entries.py` | `TimeEntry` | Per-day hours with state, approval status |
| `app/models/pto.py` | `PTOPolicy`, `PTORequest`, `PTOAccrual` | Policy definitions, requests, YTD balances |

### Routes

| Method + Path | Purpose |
|---------------|---------|
| `GET /api/onboarding/{emp_id}` | Fetch checklist (the default, unsaved and without task ids, until it is seeded) |
| `POST /api/onboarding/{emp_id}/seed` | Save the default tasks (adds any missing; never resets completed ones). The Onboarding page calls it when View Checklist is opened |
| `PUT /api/onboarding/tasks/{task_id}` | Mark signed / complete |
| `POST /api/onboarding/tasks/{task_id}/complete` | Convenience for the checkbox |
| `GET /api/onboarding/{emp_id}/new-hire-report` | JSON for state new-hire reporting |
| `GET /api/onboarding/{emp_id}/new-hire-report/pdf` | Downloadable PDF |
| `GET /api/time-entries` | List, filterable by employee/date range |
| `POST /api/time-entries` | Create a time entry |
| `PUT /api/time-entries/{entry_id}` | Edit (not `status`, and blocked once paid or costed to a job). An approved entry takes no change (409) until it is rejected; a field sent back as it stands is no change |
| `DELETE /api/time-entries/{entry_id}` | Remove (blocked once paid or costed to a job) |
| `POST /api/time-entries/{entry_id}/submit` | Move draft or rejected → submitted (a repeat is a 200). Refused on an approved entry (409: reject it first) and on one that is on a pay run or costed to a job (400) |
| `POST /api/time-entries/{entry_id}/approve` | Manager workflow; approver is the signed-in user (body `approved_by` ignored) |
| `POST /api/time-entries/{entry_id}/reject` | Manager workflow; clears the approver, and voids the job cost of an entry posted to its job. Refused (400) on an entry that is on a pay run: void or discard the run first |
| `POST /api/time-entries/{entry_id}/post-to-job`, `POST /api/time-entries/post-to-job` | Post an approved entry (or several) to its job as labor cost, one job cost entry each |
| `POST /api/time-entries/classify` | Run the overtime engine (FLSA plus state rules) over raw daily hours |
| `GET /api/time-entries/summary?period_start=&period_end=` | Approved unpaid hours per employee for a pay period |
| `GET /api/pto/policies` | All policies |
| `GET /api/pto/policies/{policy_id}` | Single policy |
| `POST /api/pto/policies` | New policy |
| `PUT /api/pto/policies/{policy_id}` | Edit policy |
| `GET /api/pto/requests` | All time-off requests, filterable |
| `POST /api/pto/requests` | Submit a request |
| `POST /api/pto/requests/{request_id}/decision` | Canonical approve/reject endpoint |
| `POST /api/pto/requests/{request_id}/approve` | Alias for `decision(status=approved)` |
| `POST /api/pto/requests/{request_id}/reject` | Alias for `decision(status=denied)` |
| `POST /api/pto/requests/{request_id}/cancel` | Cancel a pending or approved request; an approved one puts the hours it drew back into the bank and reverses its relief journal |

### Frontend

- `app/static/js/onboarding.js` — checklist UI with per-task signature
- `app/static/js/time_entries.js` — entry list + approve/reject buttons
- `app/static/js/pto.js` — the Time Off page: policies + requests with workflow buttons

---

## Benefits and garnishments

### Models

| File | Class | Purpose |
|------|-------|---------|
| `app/models/benefits.py` | `BenefitCode`, `BenefitRate` | The rule + its effective-dated rates/limits (replaces `DeductionType`) |
| | `EmployeeGroup`, `EmployeeGroupBenefit` | Templates: a set of codes applied to everyone in the group |
| | `EmployeeBenefit` | Per-employee assignment with overrides, caps, loan balance (replaces `EmployeeDeduction`) |
| | `BenefitYTD`, `PayStubBenefit` | YTD accumulators; posted-run snapshots |
| | `Garnishment` | Court-ordered wage garnishment with priority |

### Routes

| Method + Path | Purpose |
|---------------|---------|
| `GET/POST /api/benefits/codes`, `PUT/DELETE …/{id}` | Benefit code catalog (retire, never delete) |
| `POST /api/benefits/codes/seed-standard` | Section 125, HSA, 401(k) w/ tiered match, SIMPLE IRA, Roth, union, loan, employer health, GTL (the retirement, HSA and GTL codes with their W-2 box 12 codes) |
| `GET/POST /api/benefits/codes/{id}/rates` | Effective-dated rates + limits (previous row closes itself) |
| `GET/POST/PUT/DELETE /api/benefits/groups…` | Employee groups, their code sets and members |
| `GET/POST/PUT/DELETE /api/benefits/enrollments` | Per-employee assignments (end-date keeps history) |
| `GET /api/benefits/employee/{id}/resolved` | What the next run applies, in sequence |
| `GET /api/benefits/ytd`, `POST …/ytd/rebuild` | Accumulators, repair from snapshots |
| `GET /api/benefits/remittance`, `POST …/remittance/bill` | Per-vendor withheld + employer totals; vendor bill relieving the liability |
| `POST /api/pto/accruals/{id}/revalue` | Restate a PTO bank's dollars at the current rate |
| `GET /api/deductions/garnishments` | List, filterable by `?employee_id=...` |
| `POST /api/deductions/garnishments` | Create a garnishment order |
| `POST /api/deductions/garnishments/{order_id}/end` | End an order (the page's **End order** button); it is no longer withheld and its record stays. `DELETE` is refused (405) |

### Frontend

- `app/static/js/benefits.js` — codes / groups / enrollments / remittance tabs
- `app/static/js/deductions.js` — garnishments page (was three sections: types,
  per-employee, garnishments) with add/remove forms

---

## Tax forms

### Routes

Two endpoint families per form. JSON endpoints are the
machine-readable contract (useful for future e-file integration); PDF
endpoints render through WeasyPrint with the employer's name + EIN in
the header and a tamper-evident audit hash in the footer. The SPA's
"Generate" buttons hit the PDF variants.

| Method + Path | Returns |
|---------------|---------|
| `POST /api/payroll/forms/w2/{emp_id}?year=YYYY` | W-2 boxes 1-6, boxes 15-17 per state (`states`) + employee/employer identifiers (JSON) |
| `GET, POST /api/payroll/forms/w2/{emp_id}/pdf?year=YYYY` | W-2 PDF + `document_audits` row |
| `GET /api/tax-forms/w2-box12?year=YYYY` | The W-2 box 12 amounts entered by hand for the year (#1924; code TT, qualified overtime, from 2026): `employees`, each with overtime hours on the year's processed paychecks or an amount entered (`overtime_hours`, `amounts` by code), and `notes`, a sentence for each with overtime hours and no TT amount |
| `PUT /api/tax-forms/w2/{employee_id}/box12` | Enter, change or take away one: `{"year": 2026, "code": "TT", "amount": "139.13"}`. `amount` 0 says none of the overtime qualifies; null takes the entry away. 422 in a sentence for another code, a year before 2026 or an amount below zero |
| `POST /api/payroll/forms/w3/{year}` | W-3 aggregate across all active employees (JSON) |
| `GET, POST /api/payroll/forms/w3/{year}/pdf` | W-3 PDF |
| `POST /api/payroll/forms/940/{year}` | Form 940 FUTA — first $7,000 per employee at 0.6% (6.0% less the full state credit). `total_payments` (line 3) is every payment, with what the company paid into employees' benefits (the employer side of every benefit code and union fund); `exempt_payments` is what FUTA does not tax, those amounts and the pay over $7,000 (the form's lines 4 and 5 together). `line_4_exempt_payments`, `line_5_over_wage_base` and `line_6_subtotal` are lines 4, 5 and 6 apart, and `line_4_boxes` lists the boxes to check, each with its amount and the payments it is for (see [Form 940, boxes 4a to 4e](#form-940-boxes-4a-to-4e)). `opening_payments_undivided` is the part of line 5 from opening balances already at the wage base. `box_2` is line 8, which is line 7 (`box_1`) times 0.006, rounded once (#1925); `futa_tax_accrued` is what the year's paychecks and opening balances accrued, each paycheck's tax rounded to the cent, which is the sum FUTA payable has and can be a few cents from line 8. When the company's state is a credit-reduction state for the year (Schedule A: California 1.2% and the U.S. Virgin Islands 4.5% for 2025; for 2026 California 1.5% and the Virgin Islands nothing, having repaid its advances before November 10, 2026, per the Department of Labor's final determination, #809), the form adds line 11 and line 12 for it (2.31.3); every employee's wages are treated as paid in the company's state. Each later year's row is added when the Department of Labor posts its final list in November (JSON); `credit_reduction` (line 11), `credit_reduction_state` and `credit_reduction_rate` are the same as `GET /api/tax-forms/940`'s, and read `0.00`, null and `0` for a state with no reduction that year (#810) |
| `GET, POST /api/payroll/forms/940/{year}/pdf` | Form 940 PDF |
| `POST /api/payroll/forms/941/{year}/{quarter}` | Quarterly Form 941 figures: lines 1-3, 5a-5e, 6, 7 and 12 (JSON); a quarter other than 1 to 4 is a 422, "Quarter must be 1, 2, 3 or 4.", as a year outside 1900 to 9999 is (#810; it was a 400), here and on `/api/tax-forms` (941, SUI, liability). Deposits and balance due (lines 11-13), Schedule B and Form 941-X are not produced |
| `GET /api/tax-forms/941?year=&quarter=` | The same figures under the 941 PDF's own names, and `company`: the employer's `name`, `address`, `city`, `state`, `zip` and `ein`, as the PDF prints them (#1753) |
| `GET, POST /api/payroll/forms/941/{year}/{quarter}/pdf` | Form 941 PDF |
| `GET /api/document-audits` | List audit rows (newest first), filterable by `doc_type` + `doc_key` |
| `GET /api/document-audits/{id}` | One audit row — for verifying a PDF by its footer ID |
| `GET /api/document-audits/verify/{content_hash}` | Find rows by full SHA-256 hash |
| `GET /api/document-audits/{id}/check` | Re-figure the form from today's books; `matches`, both hashes, `voided_runs` and a sentence (`message`) |

### Frontend

- `app/static/js/tax_forms.js` — picker for year/quarter, blob-opens the
  response

---

### W-2 box 12 code TT

Code TT (#1924) is the year's qualified overtime, an amount
entered for an employee and a year (`w2_box12_amounts`,
`app/models/w2_box12.py`; `set_entered` in `app/services/w2_box12.py`),
not a total of benefit lines: only the premium part of the overtime the
Fair Labor Standards Act requires counts, and a pay stub's hours cannot
say which part that is. `box12()` adds it to the benefit codes' totals,
so it sorts with them (one-letter codes first, TT last) and a fifth item
goes on an additional W-2 like any other. It is reported only: boxes 1, 3
and 5 do not move, it marks nothing in box 13, and the W-3 has no total
for it (W-3 box 12a is the deferral codes alone). A row at zero means
none to report; no row means nobody has entered one, and
`box12_overtime_notes` then names the employee when the year's processed
stubs have overtime or double-time hours. Nothing is entered for a year
before 2026. No electronic W-2 (EFW2) file is written by SlowBooks Pro.

### Form 940, boxes 4a to 4e

`compute_940` (`app/services/tax_forms/form_940.py`) puts each exempt payment
in the box the first rule that fits gives it. The kinds are the ones the 2026
Instructions for Form 940 name for line 4.

| Payment | Box |
|---------|-----|
| What the company pays under a benefit code whose W-2 box 12 code (the employer's, else the employee's) is W or DD | 4a Fringe benefits |
| ... is C | 4b Group-term life insurance |
| ... is D, E, F, G, H, S, Y, AA, BB or EE | 4c Retirement/Pension |
| ... is T or P (line 4's instructions name neither) | 4e Other |
| ... with no box 12 code, on a standard code: `HEALTH_ER` | 4a |
| ... `GTL` | 4b |
| ... `401K`, `SIMPLE`, `ROTH401K` | 4c |
| ... on any other pre-tax code that reduces FICA wages (Section 125) | 4a |
| ... on any other code, and every union fund | 4e, by name |
| An employee's own pre-tax amount that reduces FICA wages | 4a, unless its box 12 code says another box |
| An earnings line FUTA does not apply to, of a type kept for S corporation shareholders and not paid in cash (their health premium) | 4a |
| Any other earnings line FUTA does not apply to | 4e, by name |
| An opening balance's pay under the wage base that was not FUTA wages, past what its benefit rows show | 4e, as "kind not entered" |

An employee's 401(k) deferral is FUTA wages and is on neither line. Nothing in
SlowBooks Pro marks dependent care, so 4d is never named: a dependent care
account set up as a Section 125 code is under 4a, by name. The worksheet
prints the payments beside each box, so a wrong one can be seen and moved.

## Self-service portal

### Models

`Employee.portal_token` (192-bit, from `secrets.token_urlsafe(24)`),
plus expiration tracking:

```python
portal_token = Column(String(64), nullable=True, unique=True)
portal_token_last_used = Column(DateTime(timezone=True), nullable=True)
portal_token_expires_at = Column(DateTime(timezone=True), nullable=True)
```

### Routes — admin (session-authed)

| Method + Path | Purpose |
|---------------|---------|
| `GET /api/employees/{id}/portal-token` | The token + expiry as they stand; never mints (null with a note when there is none) |
| `POST /api/employees/{id}/portal-token` | Make the token, or rotate it (resets expiry windows) |

On the employee's Details, **Make Link** makes the first link and **Rotate
Token** replaces it; **Copy Link** and **Email to Employee…** send it.
Reading never creates one, and only an administrator sees the section.

### Routes — employee (token-authed, rate-limited)

All return `Referrer-Policy: no-referrer` and `Cache-Control: no-store`.

| Method + Path | Rate limit | Purpose |
|---------------|------------|---------|
| `GET /portal/{token}` | 30/min | Dashboard |
| `GET /portal/{token}/paystubs` | 30/min | List processed pay stubs |
| `GET /portal/paystubs/{stub_id}/pdf` | 30/min | One of the employee's own listed pay stubs as a PDF; any other stub id is not found |
| `GET /portal/{token}/profile` | 30/min | W-4 + address form |
| `POST /portal/{token}/profile` | 10/min | Save W-4 + address |
| `GET /portal/{token}/bank` | 30/min | List direct-deposit accounts |
| `POST /portal/{token}/bank` | 10/min | Add bank account (Fernet-encrypted at rest), with its split: entire check, a fixed amount, a percentage or the balance remaining |
| `POST /portal/bank/{account_id}/update` | 10/min | Change one of the employee's own accounts: nickname, split, amount or percent, order, active |
| `POST /portal/bank/{account_id}/delete` | 10/min | Remove one of the employee's own accounts |
| `GET /portal/{token}/pto` | 30/min | Balances + request form |
| `POST /portal/{token}/pto` | 10/min | Submit a PTO request |
| `POST /portal/pto/{request_id}/withdraw` | 10/min | Withdraw the employee's own request while it is still pending |

After the first visit the browser is redirected to `/portal/…` without the
token, which lives in an HttpOnly cookie for 30 days; the token appears in a
URL only on that first claim.

### Token lifecycle

- **Hard expiry**: 1 year from mint, in `portal_token_expires_at`.
- **Idle expiry**: 90 days since `portal_token_last_used`. Rolled forward
  on every authenticated request, so an active user never trips it.
- **Expired tokens** return `410 Gone`. The admin can issue a fresh one
  via the rotate endpoint.

**Where the portal link works.** The link is absolute and uses the address the request came in on, so it is only as reachable as the server: a desktop install is `127.0.0.1` on that PC only; Server Edition on the LAN gives a LAN address; employees outside the building need a server they can reach: a cloud host behind HTTPS (`docs/cloud-hosting.md`) or a tunnel to the office host with a bypass for `/portal/` (`docs/server-edition.md`, "Reaching it from outside the office"). In the desktop app the link opens in the system browser on purpose — the portal is a separate cookie-based site and must not be rendered in the app's document window.

---

## Admin UI pages

| Route | Page | JS module |
|-------|------|-----------|
| `#/hr/onboarding` | Employee list with completion % | `onboarding.js` |
| `#/hr/time-entries` | Time entries with approve/reject | `time_entries.js` |
| `#/hr/pto` | Time Off: policies + pending requests | `pto.js` |
| `#/hr/benefits` | Benefit codes, groups, enrollments, remittance | `benefits.js` |
| `#/hr/deductions` | Garnishments | `deductions.js` |
| `#/hr/tax-forms` | W-2/W-3/940/941 generation + Form history (who, when, hash, Check) | `tax_forms.js` |
| `#/employees` → Details | Overview, Portal Access, E-Verify, YTD Totals, Opening YTD, Bank Accounts, Documents | `employees.js` |

---

## Hours on a new pay run (#1966)

An hourly employee's Hours box on the New Pay Run form starts at the
company's **Hours on a new pay run** (Settings → Payroll and checks → Pay
Runs; `pay_run_default_hours` on `GET` / `PUT /api/settings`):

| The setting | The Hours box starts at |
|---|---|
| never set | 80, as it always did |
| a number of hours, 0 to 744, up to two decimal places | that number |
| saved empty | empty: each employee's hours are typed |

A salaried employee's box starts at 0 either way. An empty box is sent as 0
hours, and a run that would pay an employee $0.00 is refused naming the
employee ("Enter hours or an amount, or leave them out of this run"), so an
employee whose hours were missed is not paid 80 and is not paid nothing
without anyone seeing it. With **Use approved time entries** ticked, the
approved time of the period is paid and the boxes are not read, as before.
The setting is what the form starts at and nothing more: the API's `hours`
on `POST /api/payroll` is whatever is sent. A value out of range is a 422
sentence and nothing is saved; an administrator changes it; a company
started from another keeps it.

---

## Direct deposit

SlowBooks makes the ACH file (NACHA format); the bank moves the money.
The business account needs ACH origination from the bank, which then
gives the numbers Settings → Payroll and checks → Direct Deposit (ACH) asks for: the bank's
routing number and name, the company account the net pay is paid from
(`ach_company_account`, encrypted at rest like the SMTP password) and the
two 10-character identifiers (`ach_immediate_origin`, `ach_company_id`),
which are "1" + the EIN unless the bank says otherwise and are filled from
the company tax id when blank. Employees' own accounts are entered on the
employee (`/api/employees/{id}/bank-accounts`) or by them in the portal.

**Splitting the check.** Each account takes the entire check, a fixed
dollar amount, a percentage of net pay, or the balance remaining. To split
pay across accounts, give the others a fixed amount or a percentage and set
one to Balance Remaining; the fixed and percent accounts are paid in their
split order, and the Balance Remaining account gets what is left. An
administrator (the employee's Bank Accounts, **Edit**, or
`PUT /api/employees/{id}/bank-accounts/{account_id}`) and the employee (the
portal's Bank Accounts page) can change the split, the amount and the order
later without entering the account numbers again. Refused, with a sentence:
a fixed amount or percentage of zero, a percentage over 100, active
percentages adding up to more than 100%, a second active Balance Remaining
account, and an Entire Check account beside other active accounts. In the
portal, the Balance Remaining account cannot be removed, switched off or
changed to another kind while a fixed or percent account still needs it. A fixed
amount larger than a check pays what the check has; a split that leaves net
pay over with no Balance Remaining account stops the file with a sentence
naming the employee. Adding, changing and removing an account, from either
side, is recorded in the audit log (`employee_bank_accounts`, account
numbers redacted). A change made in the portal names the employee as
"employee: Jane Doe (portal)", as do the portal's W-4 and address saves and
its time-off requests and withdrawals. Removing the last account is allowed:
the employee is then paid by check, the pay run view says so on their stub,
and the direct deposit file leaves them out.

| Method + Path | Purpose |
|---------------|---------|
| `GET /api/payroll/{run_id}/nacha` | The file for a processed run, from the saved settings; the pay run view's **Direct deposit file** button. `attachment`, named `Direct-Deposit_<pay date>.ach` |
| `POST /api/payroll/{run_id}/nacha` | The same with any originating field in the body outranking the saved one (`effective_date` sets the batch's effective entry date); an empty body is the saved settings |

Each file made is an `EXPORT` row in the audit trail on `pay_runs`: who
made it, for which run, how many it credits, the total and the effective
date. The account numbers stay in the file, never in the trail. A refused
download leaves no row.

A refusal says why: 400 when the run is not processed; 409 naming the
settings still blank, or that no one on the run has an active account (an
account in its prenote waiting period is not paid). Each stub of a run
carries `direct_deposit`: true when the file pays it, false means pay by
check; the view shows the split and a Paid by column. Admin only, like the
rest of payroll.

---

## Emailing pay stubs (#1950)

A processed pay run has an **Email stubs** button. It emails each employee
their own pay stub, the same PDF the **Stub PDF** button makes, locked with
a password, to the email address on the employee's record, through the
company's outgoing email (Settings → Email). The always-Cc and always-Bcc
addresses are not copied on these emails: a pay stub goes to the employee
only.

**The password.** Unless the employee's record says otherwise, it is the
first four letters of the employee's last name, in lower case, followed by
the last four digits of their Social Security number.

- Only the letters of the last name count: spaces, hyphens, apostrophes,
  periods and digits are skipped. "O'Brien" gives `obri`, "St. John" gives
  `stjo`, "de la Cruz" gives `dela`.
- A last name with fewer than four letters uses the letters it has: "Li"
  gives `li`, so the password is six characters.
- A letter with an accent is typed without it: "Núñez" gives `nune`,
  "Müller" gives `mull`. A few letters that have no accent to drop are
  written out: ø is `o`, ł is `l`, đ and ð are `d`, ı is `i`, ß is `ss`,
  æ is `ae`, œ is `oe`, þ is `th`.
- A last name written in another alphabet (Cyrillic, Greek, Chinese and so
  on), or with no letters at all, has no password under the rule. That
  employee is left out with a sentence saying so, until a password is set
  on their record.

An employee can instead have **a password set for them**: on the employee's
record, *Emailed pay stub password* → *A password set here*, 8 to 64
letters, digits and symbols. It is stored encrypted, is never shown again
(the record says only that one is on file), and is the administrator's to
give to the employee. The dialog says, for every employee, which of the two
applies before anything is sent.

The password keeps a pay stub that was sent to the wrong address, or
forwarded, from being opened by the wrong person. A short password built
from a name and four digits can be guessed by someone determined who knows
the employee, so a company that wants more sets each employee a password of
their own. The file is locked with AES-256.

**The email** says that a pay stub is attached and how the password is
formed, in general words, never the password. Its words are the
`pay_stub_email` template under Settings → Email → Email Templates. That template
is given the employee's name, the pay date, the pay period, the sentence
about the password (`{{ password_hint }}`) and the company's name; it is
given no amount, rate, Social Security digit or password, so no edit can
put one in an email. An administrator editing the template has a
**Preview**: it shows what is typed for a made-up employee and pay date,
with the password sentence for the usual password or for a password of
their own, and sends nothing.

**Send now** sends to everyone who can be sent to. The list then says who
was sent, who failed and why, and who was left out: no email address on the
record, no Social Security number on file (the rule needs its last four),
a last name the rule cannot use, or *A password set here* chosen with no
password on file. Pressing Send now again sends only to those who have not
been sent this run's stub; nobody gets the same stub twice unless **Send
again** is pressed beside their name. Each send is in the audit log
(`EMAIL_STUBS` on the pay run: who sent it, and each employee with how it
went) and each email is in the emails log. Neither holds a password or a
digit of a Social Security number.

**Schedule.** Instead of sending now, pick a day. The day offered is the
day before the pay date; *Settings → Payroll and checks → Pay Stub Emails* changes how many days
before (0 to 14), and the day can be changed for each run. SlowBooks Pro
sends on that day while it is running. The desktop app sends nothing while
it is closed: if it is closed on the day, the stubs go when it is next
opened and someone has signed in, up to seven days late; after that the
run says the scheduled send did not run, and Send now still works. A
Server Edition or Docker install that is always running sends on the day.

**Pause.** *Settings → Payroll and checks → Pay Stub Emails* can pause them: Send now says so,
and a scheduled send waits until they are resumed.

An accountant's copy of the company file carries no employee's pay stub
password and no scheduled send.

Only an administrator who is signed in can send or schedule pay stubs or
set an employee's pay stub password. In this version no API token can, with
or without the payroll grant, and so neither can an AI assistant or any
other program connected through one.

| Method + Path | Purpose |
|---------------|---------|
| `GET /api/payroll/{run_id}/stub-emails` | Who would be sent, which rule applies to each, who is left out and why, what has been sent, and the run's schedule |
| `POST /api/payroll/{run_id}/stub-emails/send` | Send now. `again` with `stub_ids` sends a stub that was already sent |
| `PUT /api/payroll/{run_id}/stub-emails/schedule` | Schedule the run; `send_on` blank is the default day |
| `DELETE /api/payroll/{run_id}/stub-emails/schedule` | Cancel the scheduled send |
| `GET /api/payroll/stub-emails` | The runs with a send waiting or not run, and those that left someone unsent |
| `POST /api/payroll/stub-emails/run-due` | Send what has come due; the app's window asks once when an administrator opens it |

An employee answers with `stub_password_mode` (`default` or `own`) and
`has_stub_password`; `stub_password` is accepted on a save and never
answered.

---

## Voiding a pay run

`POST /api/payroll/{run_id}/void` (the run's **Void** button) reverses the
journal entry the run posted, line for line, marks the run void and puts
back what it took: time entries are released, benefit and loan balances
step back, YTD figures drop the run. A run whose entry was already reversed
by hand, or whose bank line sits in a finished reconciliation, is refused
with the reason. Three things make the void ask first (409 `confirm_void`,
sent again with `confirm=1` to go ahead): a direct deposit file was made
from the run, a liability the run credited was paid out since its pay date
(a 941 deposit, net pay paid out of 2300), or a W-2, W-3, 940 or 941 was
generated since that counted it. The response's `warnings` repeat them.

---

## Posting accounts (#620)

A pay run posts one journal entry: a debit for gross wages, one for the
employer's payroll taxes, a credit to each payable for what was withheld or
accrued, and a credit for the net pay. Each piece has a setting that names
its account (Settings → Payroll and checks → Payroll Accounts, administrator only, saved with the
rest of the company settings by `PUT /api/settings`). Left blank, the piece
posts to the seeded account it always has, so a company that chooses
nothing posts exactly as before. The table is
`app/services/payroll_accounts.py`.

| Piece | Setting | Takes | Default |
|-------|---------|-------|---------|
| Net pay | `payroll_net_pay_account_id` | a bank account, or a liability | 1000 Checking |
| Gross wages | `payroll_wages_account_id` | an expense or cost of goods sold account | 6110 Wages & Salaries (6000 on a chart without it) |
| Employer payroll taxes | `payroll_employer_tax_account_id` | an expense or cost of goods sold account | 6120 Payroll Tax Expense (6000) |
| Federal income tax withheld | `payroll_federal_withholding_account_id` | a liability | 2310 (2300) |
| State income tax withheld | `payroll_state_withholding_account_id` | a liability | 2320 (2300) |
| Social Security payable (both shares) | `payroll_social_security_account_id` | a liability | 2330 (2300) |
| Medicare payable (both shares) | `payroll_medicare_account_id` | a liability | 2340 (2300) |
| FUTA payable | `payroll_futa_account_id` | a liability | 2350 (2300) |
| SUTA payable (the employer's state unemployment, and the employee's share in Alaska, New Jersey and Pennsylvania) | `payroll_suta_account_id` | a liability | 2360 (2300) |
| Other payroll deductions payable (garnishments, state taxes other than income tax and unemployment, deductions typed on a stub) | `payroll_other_deductions_account_id` | a liability | 2370 (2300) |
| Each state item: disability, paid leave, workers' compensation, transit and the like (#1731) | `payroll_state_<state>_<item>_account_id`, such as `payroll_state_wa_pfml_account_id` | a liability | wherever Other payroll deductions payable posts |

**State items (#1731).** `app/services/state_items.py` lists every state item
a pay run can post, by state and program; the employee's part and the
employer's are one item. With an account chosen, a run credits the item there
on a line of its own and takes it out of Other payroll deductions payable;
the expense and the paycheck are the same either way. Garnishments, a flat
local tax rate and deductions typed on a stub have no such setting, and the
employee's share of state unemployment is the SUTA payable account's. An item
whose chosen account no longer works stops only a run that owes that item.

Entries already posted stay where they are when a setting changes. The
payroll tax liability schedule, `GET /api/tax-forms/liability`, reads each
run's own entry: an item posted to its own account has a line (`WA PFML`)
with `accounts`, each with the `amount` the quarter's runs put there and the
account's `balance` now, and `State Other` keeps what was posted to the shared
account, with `accounts` of its own. A payment is a check, expense, bill or
journal entry against that account, and brings its `balance` down; `due` is
what the quarter's pay runs owe, before payments. For a company that has
never chosen an account the response has no `accounts` and is as it was.

Reimbursements (6140, else 6950) and benefit codes (each code's own
accounts, 6150 for the rest) are not settings. The save refuses an account
of the wrong type, an inactive one, a credit card, or a control liability
(2000 Accounts Payable, 2200 Sales Tax Payable, whose balances are kept by
their own documents), in a sentence saying what the piece takes; nothing is
saved when one choice is refused. `GET /api/settings/payroll-accounts`
lists the pieces with their chosen and default accounts and, per kind, the
accounts each may be pointed at; the Settings page draws its pickers from
it. A chosen account that has since been deleted, made inactive or retyped
refuses the process (400) naming it and where to fix it, rather than
posting the piece somewhere else.

**Net pay paid later.** With Net pay set to 2300 Payroll Liabilities (or a
liability made for it, "Wages Payable"), processing the run credits that
account instead of the bank: the wages are a liability on the Balance Sheet
until they are paid, and the bank is untouched. When the pay goes out,
record it against that account: a check or register entry from the bank
with 2300 as its category, a bill with a line on 2300 and its bill payment,
or a journal entry debiting 2300 and crediting the bank. The direct deposit
file is made the same way as before, from the processed run; it does not
post. The Process button's overdraft question is for a bank account; a
liability is not asked about.

**Void.** The void reverses the entry the run posted, line for line, so it
puts back whatever accounts the run used at the time (2300 for the net pay,
say), whatever the settings say by then. A payment out of a liability the
run credited, dated since its pay date, is a caution the void asks about
first, as a 941 deposit is: net pay paid out of 2300 included.

---

## Opening YTD balances (#433)

A company that switches to SlowBooks mid-year enters what the old payroll
paid that year, once per employee, quarter by quarter through `as_of`, the
day before the first SlowBooks pay run (`app/models/payroll_opening.py`,
`app/services/payroll_opening.py`). No pay run and no journal entry: the old
system booked that payroll, and the opening balance sheet carries what it
still owes.

| Table | Holds |
|-------|-------|
| `payroll_opening_balances` | employee, year, `as_of`, note |
| `payroll_opening_quarters` | per quarter (1 to the quarter of `as_of`): gross, federal withholding, SS / Medicare / FUTA wages and tax both sides, pre- and post-tax deductions, garnishments, net |
| `payroll_opening_state_balances` | per quarter and state: wages, withholding, SUTA wages and tax, other employee / employer state taxes |
| `payroll_opening_benefits` | per benefit code, for the year: employee and employer amounts (the annual caps count them) |

Who reads it, each on purpose:

- **The paycheck's caps** (`ytd.wage_base_ytd`): Social Security from the
  opening's SS wages, the Additional Medicare threshold from its Medicare
  wages, FUTA from its FUTA wages, SUTA and the state's capped taxes from
  the work state's SUTA and state wages (no state rows: its gross stands in
  for the work state). A stub counts its FICA wages (gross less Section
  125 / HSA, `payroll_service.stub_taxable_wages`) toward Social Security,
  Additional Medicare, FUTA and SUTA (SUTA in the state it was worked in),
  and its gross toward the state's capped taxes, which the state engines
  measure on gross. `employee_ytd` and the stub's YTD count every quarter.
- **The Social Security wage base is the year's** (`SS_WAGE_BASES`,
  `ss_wage_base(year)`: 2023 $160,200, 2024 $168,600, 2025 $176,100, 2026
  $184,500, 2027 $192,300) for the opening's check, the paycheck and the 941
  and W-2. A
  year with no base here is measured against the nearest one; the opening
  (`warnings`) and the pay run (`warnings`) say so. FUTA's $7,000 is
  statutory and the same every year.
- **941**: the quarter's own opening figures (the old system filed its
  finished quarters); earlier quarters fill the wage base and the Additional
  Medicare threshold.
  Line 2 (`total_wages`) is box 1 of the W-2s, by the same function
  (`payroll_service.box_1_wages`): pre-tax 401(k), 403(b) and SIMPLE
  deferrals, Section 125 and HSA amounts are left out, and an opening's
  quarter counts its gross less its pre-tax deductions, so the year's four
  quarters add up to W-3 box 1. A 401(k) deferral stays in lines 5a and 5c.
  Line 1 (`line_1_employees`) counts employees with wages for a pay period
  that includes the 12th of the quarter's last month. An opening has no pay
  periods, so its employees are not on line 1 unless a pay run puts them
  there; `line_1_opening_employees` counts those left out, and the PDF says
  so beside line 1. `num_employees` stays everyone paid in the quarter.
  Line 16 (`month_liability`, #1753) is line 12's liability by the month of
  the pay date, in the quarter's order, for a monthly schedule depositor. An
  opening has no month: its liability is `opening_liability`, and the three
  months and it add up to line 12.
- **Tax liability schedule**: the quarter's opening amounts, as
  `prior_system` on each line beside `due` (what is left to deposit), so the
  941 line equals line 12.
- **940**: payments and FUTA tax for the year; FUTA wages fill the $7,000
  first. Its FUTA tax is in `futa_tax_accrued`, with the paychecks'; line 8
  is line 7 times 0.006 (#1925). The employer amounts of its benefits are on lines 3 and 4, but not
  one taxable to the employee, which is in the opening's gross. Its gross
  less its FUTA wages is exempt pay (line 4) or pay over $7,000 (line 5).
  With FUTA wages under $7,000 nothing was over, so all of it is line 4. At
  $7,000 the stored totals cannot say: the exempt amounts in its benefit
  rows go on line 4, and the rest goes on line 5 and is totaled in
  `opening_payments_undivided`, which the worksheet prints in a note. Lines
  6 and 7 are the same either way.
- **W-2 / W-3**: every quarter; boxes 3 and 5 from the taxable wages, 16 and
  17 from the state rows. Boxes 15-17 go one line per state (stubs by the
  state they were worked in, the opening's state rows by theirs; no state
  rows: the work state). With two or more, `compute_w2` carries `states`;
  with one it keeps its old shape, so its Form history hash is unchanged.
  The PDF prints two states per form; a third goes on an additional W-2
  with only the identifying boxes and the state lines (`w2_forms`).
- **State SUI report**: the quarter's state rows, by their own state (stubs
  by the state they were worked in); a stub's SUTA-taxable wages are its
  FICA wages up to what is left of that state's base.
- **Form history Check**: a W-2, W-3, 940 or 941 generated before 2.29.0
  was figured with each stub's gross toward the bases, one state line and
  the 2026 base for every year. When today's figures differ, Check
  re-figures it that way too (`legacy=True`); the same hash means the pay
  runs are as they were (`matches`, `figured_before_2_29`), and the
  sentence says the form comes out differently now.
  A 941 generated before line 1 had its own count (#1752) is compared
  without it (`without_line_1`), and the sentence gives both counts when
  they differ; one generated before the tax by month (#1753) is compared
  without that (`without_months`), and the sentence says the lines are new.
  One generated with pre-tax deductions still on line 2 is compared that way
  (`pretax_on_line_2`), and the sentence gives both figures; so is a 940
  generated without the employer's benefit payments (`employer_paid=False`).
  A 940 generated with lines 4 and 5 as one figure is compared that way
  (`without_lines_4_to_6`), and the sentence gives the two. Every 940
  generated before line 8 was line 7 times 0.006 (#1925) is compared with
  line 8 as what the paychecks accrued (`with_line_8_accrued`), on its own
  and with each of the earlier shapes; the sentence gives both figures when
  they differ, and says nothing new when they do not.
- Not counted: benefit remittances, the pay-run list, NACHA and the payroll
  journal.

Locked once a pay run in the year is processed for the employee: a change or
a delete then needs a reason, written to the audit trail as `CORRECT` with
the before and after, and `as_of` stays before that run. A change or a
delete sets `stale_reason` on the employee's draft runs for the year;
processing one is refused (409) until `acknowledge_stale=1` is sent, or it
is discarded (`DELETE /api/payroll/{id}`) and created again.

| Method + Path | Purpose |
|---------------|---------|
| `GET /api/payroll/opening-ytd?year=` | Every employee's opening balance for the year |
| `GET /api/employees/{id}/opening-ytd?year=` | One employee's (year totals, `states` summed, `quarters` as entered), with `locked` and `first_pay_date` |
| `PUT /api/employees/{id}/opening-ytd` | Create or replace: `year`, `as_of`, `quarters[]` (each with `states[]`), `benefits[]`, `reason` once locked |
| `DELETE /api/employees/{id}/opening-ytd?year=&reason=` | Remove (`reason` once locked) |
| `GET /api/payroll/opening-ytd/template` | The CSV template |
| `POST /api/payroll/opening-ytd/import?dry_run=1\|0&reason=` | Import the template: the plan, then the same plan applied |
| `POST /api/payroll/{id}/process?acknowledge_stale=1` | Process a draft flagged by an opening change, as figured |
| `DELETE /api/payroll/{id}` | Discard a draft: delete it and its stubs; take its benefit amounts back out of `benefit_ytd` (a row only it made goes), give loan balances back what it paid down, release its time entries; flag later drafts that counted it. 409 for a processed or void run |

A reader for QuickBooks Desktop's Payroll Summary waits for a real export to
build against.

---

## Related docs

- [security-hardening.md](security-hardening.md) — the production-readiness pass that hardened the portal, encryption, and HTTPS layers
- [../SECURITY.md](../SECURITY.md) — public security policy / responsible disclosure

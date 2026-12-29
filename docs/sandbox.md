# Developer sandbox

A made-up company with a finished 2026, for building and testing a program
that works with SlowBooks Pro through its API. It is for the tax preparation,
payroll and receipt capture [API packs](api-packs.md), and any other program
can use it.

The sandbox is a company of its own on your computer, beside your other
companies and separate from them. Nothing is hosted, and it calls nothing on
the network. Every name, address, tax ID and Social Security number in it is
made up. The books are entered through the app's own operations, so the
ledger is what the app would have made, and every copy is the same.

## Make one

An administrator opens **Companies** and chooses **Make a developer sandbox**.
It takes up to a minute. The new company, "Developer sandbox: Example
Property Services", is listed with your others and marked **Sandbox**; a
second one is numbered. Open it as you open any other company and set a
password for it. While it is open, a line at the top of every page says that
it is a sandbox.

From a checkout, a script builds the same books into a new file, checks the
app's figures against the expected answers and writes the answers beside it:

```bash
python3 scripts/build_sandbox.py /tmp/sandbox.db --answers /tmp/answers
```

## Put it back

Open another company, go to **Companies** and choose **Reset sandbox** on the
sandbox's card. The books are built again and take the old ones' place.
**Everything you entered in the sandbox is erased, its users and API tokens
included**, so make a new token afterward.

Only a sandbox can be reset. The app looks for a mark inside the company's own
books that nothing but the build writes, and refuses a company without it. It
also refuses the sandbox while it is the company you have open. A sandbox
whose file has since been encrypted cannot be read for that mark, so it is not
reset either, and the answer says so: turn its encryption off to reset it, or
make a new sandbox beside it.

Through the API, `POST /api/companies/sandbox` makes one and
`POST /api/companies/sandbox/reset` with
`{"company": "<its file or database name>"}` resets it. Both need an
administrator's sign-in; no API token may call them.

## The construction sandbox

A second sandbox, for a program that works with a contractor's books: job
cost reporting, certified payroll, estimating, progress billing and change
orders, field time, and subcontractor compliance. It is a company of its
own, "Developer sandbox: Example Builders", whose Company Type is
Construction. It does not replace the first sandbox, and you can keep both.

An administrator opens **Companies** and chooses **Make a construction
sandbox**. Through the API, `POST /api/companies/sandbox` with
`{"kind": "construction"}` makes it. With no `kind`, the same operation makes
the first sandbox, as it always has.
**Reset sandbox** on its card, or `POST /api/companies/sandbox/reset`, puts it
back the same way and under the same rules. A sandbox is reset as the kind it
is: its own books say which. If the request names a `kind` and the sandbox is
of the other, it is refused and nothing is changed.

From a checkout:

```bash
python3 scripts/build_sandbox.py /tmp/construction.db --kind construction \
  --answers /tmp/answers
```

Its books run from July to December 2026. Every date is written down, so the
figures do not move with the calendar. The expected answers are as of
December 31, 2026:

- [construction-expected-answers.json](sandbox/construction-expected-answers.json),
  for a test to read
- [construction-expected-answers.md](sandbox/construction-expected-answers.md),
  the same as tables

They are worked out from what was entered and compared with the app's own
figures, as the first sandbox's are.

| In the books | What it tests |
|---|---|
| Library addition | A lump sum with a schedule of values and 10% retainage: the original contract sum, the approved change orders, the contract sum to date, billed to date, retainage held and cost to date |
| Pay application 1 | Approved and invoiced: completed to date, retainage and the net due; the owner has paid part of its invoice |
| Pay application 2 | A draft that counts the first as previous work and bills the change order's line; it moves no figure of the job until it is approved |
| Added reading-room outlets, Upgraded entry doors | An approved change order, with cost and markup, that is in the contract and the budget, and a pending one that is in neither |
| Cost codes 01, 03, 06 and 26 | A budget by cost code, and actual costs from bills, a card receipt and hours |
| Current Papers Concrete | A subcontract billed in part with 10% held from the bill, a W-9 on file, a certificate of insurance in force, and a lien waiver received for the payment |
| Lapsed Certificate Electric | A subcontractor whose certificate of insurance ran out before its bill, which is still unpaid |
| Placeholder Lumber Supply | A purchase order billed in part: one line partly, the other not at all |
| Clinic remodel | Cost-plus with a 10% fee and no contract sum, billed through an ordinary invoice and paid |
| Carla Carpenter, Lars Laborer | A week of hours on a prevailing-wage job, with overtime, on a processed pay run: the certified payroll report for the weeks ending October 10 and October 17, and a day on the other job at the employee's own rate |
| Placeholder Storefront Owner | An estimate priced from cost and markup, not accepted yet |

Good to know about this one:

- The library addition's certified payroll uses the wage determination
  "Made-Up County Wage Determination 2026", with the fringe benefits paid as
  cash. Union Payroll is turned on in this company because wage
  determinations are kept there.
- A job is charged its hours at each employee's own hourly rate, overtime at
  one and a half times it, whatever wage the determination had the pay run
  pay. The pay run's taxes are not spread over the jobs.
- Aging counts the days since a document's own date. Retainage, held by the
  owner or from a subcontractor, is in neither aging until it is released.
- Employees have only the last four digits of a Social Security number, as in
  the first sandbox.
- No payroll tax deposit is recorded and no closing date is set.

## The first call

1. Open the sandbox and go to Settings → Users and security → API Tokens.
2. Choose your pack in **Limit to** and create the token. It is shown once.
3. Keep it in an environment variable, `SLOWBOOKS_TOKEN` here, and ask who
   you are:

```bash
curl -s -H "Authorization: Bearer $SLOWBOOKS_TOKEN" \
  http://127.0.0.1:3001/api/whoami
```

The answer has the company's name and the token's pack. Check that the name
begins with "Developer sandbox" before your program writes anything. Then a
first figure, with a Tax preparation token:

```bash
curl -s -H "Authorization: Bearer $SLOWBOOKS_TOKEN" \
  "http://127.0.0.1:3001/api/tax-forms/941?year=2026&quarter=1"
```

Use your own server's address if it is not this one. A server with several
companies also needs the `X-SlowBooks-Company` header, with the value API
Tokens shows.

## Expected answers

What your program should arrive at, for Forms 941 (each quarter), 940, W-2,
W-3, 1099-NEC, 1099-MISC and 1096, the trial balance on December 31 and the
year's profit and loss by class:

- [expected-answers.json](sandbox/expected-answers.json), for a test to read
- [expected-answers.md](sandbox/expected-answers.md), the same as tables

The answers are worked out from what was entered and the published 2026 rates,
not copied from the app, and then compared with the app's own figures. The build
stops on a figure that differs, unless the difference is a known one: those are
listed under `differences`, with both figures and the reason. Today the list is
empty. The tables hold the expected figure.

## The cases

| In the books | What it tests |
|---|---|
| Olive Overbase | Over the Social Security wage base and the $200,000 where Additional Medicare Tax starts; paid monthly, a month behind; 401(k) with a match; a more than 2% S corporation shareholder's health premium |
| Harold Hourly | Hourly with overtime, all year, over the FUTA wage base |
| Sylvia Startjuly | Salaried, hired mid-year, 401(k) with a match |
| Lee Leftinmay | Left mid-year, under the FUTA wage base |
| Tess Twostates | Indiana wages, then Illinois wages: one W-2 with two state lines |
| Form 941, line 1 | Who is on the payroll for the pay period that includes the 12th, when that period is paid in the next quarter |
| Partly By Card Repairs | $3,000.00 by bank and $1,500.00 by card: the card part is on no 1099 |
| Entered As Expense Cleaning | Paid through Enter Expense, never a bill, one of them by card |
| Just Under Landscaping, Exactly At Painting, Just Over Plumbing | $1,999.99, $2,000.00 and $2,000.01, about the $2,000 Form 1099-NEC threshold for 2026 |
| Office Landlord Holdings | Rent, on a Form 1099-MISC |
| Same Number Electric, Same Number Lighting | Two vendors with one tax ID, over the threshold only together |
| No Form On File Roofing | Over the threshold with no W-9 on file and no tax ID |
| Incorporated Insurance Corp | Not a 1099 vendor |
| Maple Court, Harbor Street Duplex, Cedar Lane | Rental properties as classes, one empty after March and at a loss |
| Made-up work van, Made-up copier | A year's depreciation on an asset owned before the books began, and nine months on one bought in the year |

For coding a receipt there are a checking account and a credit card, the three
classes, two jobs (Kitchen refresh, Porch repair), two cost codes (L-100
Labor, M-200 Materials) and a store, Placeholder Hardware Store. One card
receipt is already coded to a job and a cost code, on November 9.

## Good to know

- Employees have only the last four digits of a Social Security number. The
  app refuses a full number that is never issued, so none is made up.
- No payroll tax deposit is recorded, so each payroll liability account holds
  the whole year.
- No closing date is set, so a program can post its adjusting entries.
- State unemployment tax uses the app's default rate, 1.2%. A server with its
  own `SUTA_RATE` shows other state unemployment figures in the ledger.
- Indiana county income tax is not in the books.

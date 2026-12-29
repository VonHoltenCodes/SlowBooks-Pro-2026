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

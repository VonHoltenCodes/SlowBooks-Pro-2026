# Year-end tax planning (#1765)

Open **Tax Reports → Year-End Tax Planning**. This is a read-only scenario
calculator for calendar tax years 2026 and 2027 in US dollars; it does not
prepare or file returns, make elections, create journal entries, or change
actual invoice/payment dates. Drafts are held in the current page, not saved
in a company file. Export the CPA review CSV to retain assumptions and results.

## Workflow

1. Choose the individual filing status, business type and tax accounting
   method. For partnerships or S corporations, enter the owner's allocated
   amounts, not the whole entity's books. Check whether the share is subject
   to self-employment tax. Entity-level C corporation tax is not modeled.
2. Enter full-year **tax-adjusted** receipts and expenses, wages, other ordinary
   income, deductions and any QBI loss carryforward. Optionally start with the
   same basis-specific calendar-year P&L used by the existing reports. Those
   are book figures, not tax figures: adjust nondeductible, personal,
   depreciation, allocation and forecast amounts before using them.
3. Enter opening cash and projected **net cash movement before federal tax
   and new equipment purchases**, including ordinary payments; the estimate
   does not equate taxable income to cash. For new eligible equipment, enter
   the expected cash purchase basis, elected §179 cost, other §179 property
   placed in service for the phaseout, and the CPA-calculated active-business
   income limit. Other equipment deductions already reflected in the forecast
   must not be entered twice. Assume no other §179 elections outside this
   plan; coordinate all elections with the CPA.
4. Add named alternatives. Each starts from the same baseline; multiple
   changes within an alternative can move eligible income or expenses either
   direction. Confirm each rule's assumptions. Farm-specific deferrals are
   only enabled for a cash-method farm. New equipment plans, §199A data
   and Schedule J can be overridden for each scenario/year. Re-enter any
   CPA-reviewed QBI deduction for each alternative, rather than assuming it
   stays the same after income changes.
5. Compare the grouped, labeled **annual and two-year federal tax** bars and
   **amounts carried into 2027** bars, including income, expenses, prepaid
   supply deductions and §179 carryovers. Tables also show amounts moved
   into 2026, QBI loss carryforward, marginal bracket/headroom, effective
   rate, detailed tax components and cash balance.
6. Download the CPA review CSV with inputs, projections, rule versions,
   review warnings and primary references. The CSV is formula-guarded using
   SlowBooks' existing export helper. Incomplete scenarios suppress tax
   savings comparisons; do not interpret an omitted tax component as zero
   eligibility. All alternatives require CPA review.

## Farm calculations and guardrails

- Schedule F projection summarizes receipts, ordinary expenses, depreciation
  and net profit/loss. It is not the official line-by-line Schedule F.
- Schedule J uses a user-selected eligible taxable farm income election,
  adjusted taxable income and filing status from each of the three base
  years. It computes ordinary marginal tax on the non-elected current-year
  income plus the increase in tax on one-third of the elected income in
  each base year; the engine carries the adjusted base years forward for
  a second-year election. Prior-year special tax computations, preferential
  rates and NOL worksheets must be reviewed separately.
- Prepaid farm supplies: model a real purchase of next-year supplies this
  year, with business purpose and no distortion, applying a cap of 50% of
  other deductible farm expenses (including modeled depreciation).
  The full payment affects cash now, and any excess remains deductible
  on assumed next-year consumption. The model assumes no other prepaid
  supply amounts; farm-related taxpayer exceptions and prepaid feed-specific
  rules require CPA review.
- Deferred grain/commodity contracts: actual and constructive receipt must
  not occur in the earlier year; confirm an arm's-length agreement with no
  access to proceeds. The cash and recognition years move together.
- Crop-insurance yield-loss proceeds and eligible excess livestock sales
  due to qualifying weather disasters model §451(f)/(g) one-year deferrals:
  they change the recognition year **not** the cash receipt year. The inputs
  must be the eligible taxable amount only. Price-loss coverage and
  replacement-property §1033 treatment for breeding/dairy/draft livestock
  require separate CPA treatment (no ordinary-income estimate for those).
- §179 applies the published dollar and investment phaseout limits, the
  supplied active-business-income limit, and carries disallowed elected cost
  into the following year. 100% bonus applies only to qualifying equipment
  acquired and placed in service after January 19, 2025, not any basis
  already elected under §179. Unmodeled residual depreciation is flagged.
- Self-employment tax uses 92.35% net earnings, the $400 threshold, the
  year-specific Social Security ceiling net of the owner's covered wages,
  Medicare tax and the filing-status Additional Medicare threshold.
  The deductible half excludes Additional Medicare.
- QBI assumes one active qualified business. It incorporates deductible half
  of SE tax, business-related adjustments, loss carryforward, taxable-income
  limit, year-specific active-QBI minimum, wage/UBIA and specified-service
  phase-ins. Cooperative patron reductions, passthrough §199A(g), multiple
  businesses and other complex cases require a reviewed QBI deduction.

## Versioned federal rules

Projection years use the IRS's published 2026 (Rev. Proc. 2025-32) and 2027
(Rev. Proc. 2026-35) parameters; historical 2023–25 ordinary tax brackets
support Schedule J. Rule versions and primary source URLs are returned by
the API and included in the exported report. No silent extrapolation to
unsupported years. Review and add future rules explicitly before extending
the calculator.

Source references:
- [IRS Rev. Proc. 2025-32](https://www.irs.gov/pub/irs-drop/rp-25-32.pdf)
- [IRS Rev. Proc. 2026-35](https://www.irs.gov/pub/irs-drop/rp-26-35.pdf)
- [IRS Farmer's Tax Guide](https://www.irs.gov/publications/p225)
- [Schedule J instructions](https://www.irs.gov/instructions/i1040sj)
- [Depreciation](https://www.irs.gov/publications/p946)
- [SE tax](https://www.irs.gov/businesses/small-businesses-self-employed/self-employment-tax-social-security-and-medicare-taxes)
- [Qualified business income](https://www.irs.gov/forms-pubs/about-form-8995-a)

## API

All endpoints require the application's usual authentication. The two POST
endpoints are stateless calculations (including for an accountant or
read-only sign-in); they use no ledger session and set Cache-Control:
no-store. Only the optional baseline GET reads the active company's P&L.

- `GET /api/tax/planning/rules`: supported years, versions, brackets,
  eligibility and limitations.
- `GET /api/tax/planning/book-baseline?year=2026&basis=cash`: existing P&L
  totals, with source dates/basis.
- `POST /api/tax/planning/calculate`: validated JSON plan, baseline and
  independent alternatives.
- `POST /api/tax/planning/report`: same plan body, CPA review CSV.

Schema/example: see `app/schemas/tax_planning.py` and
`tests/test_tax_planning_1765.py`.

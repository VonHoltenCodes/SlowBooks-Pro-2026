# Construction developer sandbox: expected answers as of December 31, 2026

Written by `scripts/build_sandbox.py --kind construction` with `construction-expected-answers.json`; do not edit either by hand. [About the sandbox](../sandbox.md).

## Where SlowBooks Pro's own figure differs

Nowhere.

## Cases

- **Library addition.** A lump sum with a schedule of values and 10% retainage. One change order is approved and is in the contract sum; one is pending and is not.
  - `jobs.Library addition.original_contract_sum`: 240,000.00
  - `jobs.Library addition.approved_change_orders`: 5,500.00
  - `jobs.Library addition.contract_sum_to_date`: 245,500.00
  - `jobs.Library addition.pending_change_orders.price`: 4,400.00
  - `jobs.Library addition.pending_change_orders.contract_if_all_approved`: 249,900.00
- **Pay applications.** The first is approved and invoiced: what it completed is billed to date and its retainage is held. The second is a draft: it counts the first as previous work, bills the approved change order's line, and moves no figure of the job until it is approved.
  - `pay_applications.application_1.net_due`: 65,700.00
  - `pay_applications.application_2.previous_total`: 73,000.00
  - `pay_applications.application_2.net_due`: 88,650.00
  - `jobs.Library addition.billed_to_date`: 73,000.00
  - `jobs.Library addition.retainage_held`: 7,300.00
- **Cost to date.** The library addition's cost is what was billed against the subcontract and the purchase order, the bill with no commitment behind it, and the hours at each employee's own rate. A draft pay application and a pending change order add nothing.
  - `jobs.Library addition.cost_to_date`: 62,312.00
  - `jobs.Library addition.budget.revised`: 180,000.00
  - `jobs.Library addition.budget.committed_open`: 22,000.00
  - `jobs.Library addition.profitability.gross_profit`: 10,688.00
- **Clinic remodel.** Cost-plus with a 10% fee and no contract sum: the owner was billed the costs and the fee on them, and paid.
  - `jobs.Clinic remodel.cost_to_date`: 7,006.00
  - `jobs.Clinic remodel.fee`: 700.60
  - `jobs.Clinic remodel.billed_to_date`: 7,706.60
  - `jobs.Clinic remodel.profitability.gross_profit`: 700.60
- **Current Papers Concrete.** A subcontract billed in part, with 10% held from the bill until the work is accepted.
  - `commitments.Current Papers Concrete.total`: 40,000.00
  - `commitments.Current Papers Concrete.billed`: 30,000.00
  - `commitments.Current Papers Concrete.remaining`: 10,000.00
  - `commitments.Current Papers Concrete.retainage_held`: 3,000.00
- **Placeholder Lumber Supply.** A purchase order billed in part: one line partly, the other not at all.
  - `commitments.Placeholder Lumber Supply.total`: 30,000.00
  - `commitments.Placeholder Lumber Supply.billed`: 18,000.00
  - `commitments.Placeholder Lumber Supply.remaining`: 12,000.00
  - `commitments.Placeholder Lumber Supply.retainage_held`: 0.00
- **Aging.** Open documents are aged by the days since their own date. The owner paid part of the first pay application's invoice; retainage is not in the receivable until it is released. The subcontractor's bill was paid less its retainage, which is not in the payable either.
  - `receivables_aging.Made-Up Library District.over_90`: 25,700.00
  - `payables_aging.Lapsed Certificate Electric.total`: 12,000.00
  - `payables_aging.Placeholder Lumber Supply.total`: 18,000.00
  - `retainage_payable`: 3,000.00
- **Current Papers Concrete.** A subcontractor with a W-9 on file and a certificate of insurance good past the end of the year.
  - `subcontractors.Current Papers Concrete.w9_on_file`: yes
  - `subcontractors.Current Papers Concrete.insured_until`: 2027-06-30
  - `subcontractors.Current Papers Concrete.insurance_lapsed_by_the_years_end`: no
- **Lapsed Certificate Electric.** A subcontractor with a W-9 on file whose certificate of insurance ran out on August 31, before its bill of November 10.
  - `subcontractors.Lapsed Certificate Electric.w9_on_file`: yes
  - `subcontractors.Lapsed Certificate Electric.insured_until`: 2026-08-31
  - `subcontractors.Lapsed Certificate Electric.insurance_lapsed_by_the_years_end`: yes
- **Carla Carpenter.** Four days on the prevailing-wage job and one on the other job in the first week, one more day on the prevailing-wage job in the second: paid the determination's wage and fringes for the first kind of hours and the employee's own rate for the other.
  - `certified_payroll.weeks.2026-10-10.lines.Carpenter, Carla.straight_time_hours`: 32.00
  - `certified_payroll.weeks.2026-10-10.lines.Carpenter, Carla.overtime_hours`: 0.00
  - `certified_payroll.weeks.2026-10-10.lines.Carpenter, Carla.gross_on_this_project`: 1,920.00
  - `certified_payroll.weeks.2026-10-10.lines.Carpenter, Carla.gross_for_all_work_in_the_pay_period`: 2,656.00
- **Lars Laborer.** Five days on the prevailing-wage job with two hours of overtime: overtime at one and a half times the determination's wage, fringes at straight time for every hour.
  - `certified_payroll.weeks.2026-10-10.lines.Laborer, Lars.straight_time_hours`: 40.00
  - `certified_payroll.weeks.2026-10-10.lines.Laborer, Lars.overtime_hours`: 2.00
  - `certified_payroll.weeks.2026-10-10.lines.Laborer, Lars.gross_on_this_project`: 2,052.00
  - `certified_payroll.weeks.2026-10-10.lines.Laborer, Lars.gross_for_all_work_in_the_pay_period`: 2,052.00
- **Placeholder Storefront Owner.** An estimate priced line by line from cost and markup, not accepted: it is no job, no contract and no budget yet.
  - `estimate.status`: pending
  - `estimate.cost`: 23,000.00
  - `estimate.total`: 26,900.00

## Jobs

| Figure | Library addition | Clinic remodel |
| --- | ---: | ---: |
| Original contract sum | 240,000.00 | none |
| Approved change orders | 5,500.00 | 0.00 |
| Contract sum to date | 245,500.00 | none |
| Pending change orders, proposed price | 4,400.00 | 0.00 |
| Billed to date | 73,000.00 | 7,706.60 |
| Retainage held by the owner | 7,300.00 | 0.00 |
| Cost to date | 62,312.00 | 7,006.00 |
| Fee on cost | 0.00 | 700.60 |
| Budget, original | 175,000.00 | 0.00 |
| Budget, approved changes | 5,000.00 | 0.00 |
| Budget, revised | 180,000.00 | 0.00 |
| Committed and not yet billed | 22,000.00 | 0.00 |
| Income | 73,000.00 | 7,706.60 |
| Costs | 62,312.00 | 7,006.00 |
| Gross profit | 10,688.00 | 700.60 |

## Pay applications, Library addition

| Figure | Application 1 | Application 2 |
| --- | ---: | ---: |
| Status | approved | draft |
| Date | 2026-09-30 | 2026-12-15 |
| Scheduled value | 240,000.00 | 245,500.00 |
| From previous applications | 0.00 | 73,000.00 |
| This period | 73,000.00 | 98,500.00 |
| Completed to date | 73,000.00 | 171,500.00 |
| Retainage to date | 7,300.00 | 17,150.00 |
| Retainage this period | 7,300.00 | 9,850.00 |
| Earned less retainage | 65,700.00 | 154,350.00 |
| Less previous applications | 0.00 | 65,700.00 |
| Net due | 65,700.00 | 88,650.00 |
| Balance to finish | 167,000.00 | 74,000.00 |

## Subcontracts and purchase orders

| Vendor | Total | Billed | Remaining | Retainage held |
| --- | ---: | ---: | ---: | ---: |
| Current Papers Concrete | 40,000.00 | 30,000.00 | 10,000.00 | 3,000.00 |
| Placeholder Lumber Supply | 30,000.00 | 18,000.00 | 12,000.00 | 0.00 |

## Receivables aging

| Customer | Current | 31 to 60 days | 61 to 90 days | Over 90 days | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Made-Up Library District | 0.00 | 0.00 | 0.00 | 25,700.00 | 25,700.00 |

## Payables aging

| Vendor | Current | 31 to 60 days | 61 to 90 days | Over 90 days | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lapsed Certificate Electric | 0.00 | 12,000.00 | 0.00 | 0.00 | 12,000.00 |
| Placeholder Lumber Supply | 0.00 | 0.00 | 18,000.00 | 0.00 | 18,000.00 |

Retainage held from subcontractors: 3,000.00.

## Subcontractors

| Subcontractor | W-9 on file | Insured until | Lapsed by the year's end |
| --- | ---: | ---: | ---: |
| Current Papers Concrete | yes | 2027-06-30 | no |
| Lapsed Certificate Electric | yes | 2026-08-31 | yes |

## Lien waivers received

| From | Kind | Amount | Through | Received |
| --- | ---: | ---: | ---: | ---: |
| Current Papers Concrete | conditional_progress | 27,000.00 | 2026-09-30 | 2026-10-08 |

## Certified payroll, week ending 2026-10-10

Payroll number 2, Library addition. The pay period is 2026-10-04 to 2026-10-17.

| Line | Carpenter, Carla | Laborer, Lars |
| --- | ---: | ---: |
| Classification | Carpenter | Laborer |
| Straight-time hours | 32.00 | 40.00 |
| Overtime hours | 0.00 | 2.00 |
| Straight-time rate | 45.00 | 36.00 |
| Overtime rate | 67.50 | 54.00 |
| Fringes paid as cash, an hour | 15.00 | 12.00 |
| Gross on this project | 1,920.00 | 2,052.00 |
| Gross for all work, the pay period | 2,656.00 | 2,052.00 |

Gross on this project, all lines: 3,972.00.

## Certified payroll, week ending 2026-10-17

Payroll number 3, Library addition. The pay period is 2026-10-04 to 2026-10-17.

| Line | Carpenter, Carla |
| --- | ---: |
| Classification | Carpenter |
| Straight-time hours | 8.00 |
| Overtime hours | 0.00 |
| Straight-time rate | 45.00 |
| Overtime rate | 67.50 |
| Fringes paid as cash, an hour | 15.00 |
| Gross on this project | 480.00 |
| Gross for all work, the pay period | 2,656.00 |

Gross on this project, all lines: 480.00.

## The estimate

For Placeholder Storefront Owner, pending: cost 23,000.00, price 26,900.00.

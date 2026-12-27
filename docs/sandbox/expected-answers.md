# Developer sandbox: expected answers for 2026

Written by `scripts/build_sandbox.py` with `expected-answers.json`; do not edit either by hand. [About the sandbox](../sandbox.md).

## Where SlowBooks Pro's own figure differs

The tables below have the expected figure. For these, SlowBooks Pro answers another, and a program that copies it will be off by the same amount.

| Figure | Expected | SlowBooks Pro |
| --- | ---: | ---: |
| `form_941.quarter_1.total_wages` | 62,743.50 | 64,743.50 |
| `form_941.quarter_2.total_wages` | 89,874.50 | 92,874.50 |
| `form_941.quarter_3.total_wages` | 95,040.00 | 98,540.00 |
| `form_941.quarter_4.total_wages` | 123,658.88 | 128,358.88 |
| `form_940.total_payments` | 392,616.88 | 384,516.88 |
| `form_940.exempt_payments` | 358,717.38 | 350,617.38 |
| `form_1099_nec.Same Number Electric.reportable` | yes | no |
| `form_1099_nec.Same Number Lighting.reportable` | yes | no |
| `form_1096_for_1099_nec.form_count` | 6 | 5 |
| `form_1096_for_1099_nec.total_amount` | 14,350.01 | 12,050.01 |

- Line 2 takes the amounts that go in box 1 of the W-2s, which leaves 401(k) deferrals out. SlowBooks Pro leaves them in.
- Lines 3 and 4 both include the company's 401(k) match. SlowBooks Pro has it on neither. The taxable wages and the tax are the same.
- The threshold is a payee's for the year. These two vendors have one tax ID and were paid $2,300.00 together: one 1099-NEC. SlowBooks Pro holds each vendor to the threshold on its own.

## Cases

- **Olive Overbase.** Paid over the Social Security wage base and over the $200,000 where Additional Medicare Tax starts. Paid monthly, the month after, so March, June and September are each paid in the next quarter. 401(k) with a company match. Owns more than 2% of the S corporation, whose health premium for the owner is wages in box 1 but not for Social Security, Medicare or FUTA.
  - `w2.Olive Overbase.box1_federal_wages`: 235,200.00
  - `w2.Olive Overbase.box3_ss_wages`: 184,500.00
  - `w2.Olive Overbase.box5_medicare_wages`: 240,000.00
  - `w2.Olive Overbase.box6_medicare_tax_withheld`: 3,840.00
  - `w2.Olive Overbase.box12.D`: 12,000.00
  - `w2.Olive Overbase.box14.S CORP HEALTH`: 7,200.00
- **Harold Hourly.** Hourly, the whole year, with overtime in two pay periods. Over the FUTA wage base.
  - `w2.Harold Hourly.box1_federal_wages`: 53,417.38
- **Sylvia Startjuly.** Salaried, hired mid-year. 401(k) with a company match.
  - `w2.Sylvia Startjuly.box1_federal_wages`: 28,800.00
  - `w2.Sylvia Startjuly.box5_medicare_wages`: 30,000.00
  - `w2.Sylvia Startjuly.box12.D`: 1,200.00
- **Lee Leftinmay.** Part-time, left on May 15. Paid less than the FUTA wage base.
  - `w2.Lee Leftinmay.box1_federal_wages`: 5,899.50
- **Tess Twostates.** Lives in Indiana. Worked there until July 4, then in Illinois: one W-2 with two state lines.
  - `w2.Tess Twostates.states.IL.box16_state_wages`: 23,040.00
  - `w2.Tess Twostates.states.IL.box17_state_income_tax`: 1,140.48
  - `w2.Tess Twostates.states.IN.box16_state_wages`: 24,960.00
  - `w2.Tess Twostates.states.IN.box17_state_income_tax`: 736.32
- **Form 941.** Line 1 counts who is on the payroll for the pay period with the 12th of the quarter's last month. The monthly employee's March is paid in April and still counts for the first quarter. The one who left in May is not on the second quarter's.
  - `form_941.quarter_1.line_1_employees`: 4
  - `form_941.quarter_2.line_1_employees`: 3
  - `form_941.quarter_3.line_1_employees`: 4
  - `form_941.quarter_4.line_1_employees`: 4
- **Form 940.** Four employees over the $7,000 wage base and one under it.
  - `form_940.futa_taxable_wages`: 33,899.50
  - `form_940.total_futa_tax`: 203.43
- **Partly By Card Repairs.** Paid partly by card. A card payment is left off the 1099.
  - `form_1099_nec.Partly By Card Repairs.total_paid`: 3,000.00
  - `form_1099_nec.Partly By Card Repairs.reportable`: yes
- **Entered As Expense Cleaning.** Paid through Enter Expenses, never a bill; one of them by card.
  - `form_1099_nec.Entered As Expense Cleaning.total_paid`: 2,450.00
  - `form_1099_nec.Entered As Expense Cleaning.reportable`: yes
- **Just Under Landscaping.** One cent under the 1099-NEC threshold.
  - `form_1099_nec.Just Under Landscaping.total_paid`: 1,999.99
  - `form_1099_nec.Just Under Landscaping.reportable`: no
- **Exactly At Painting.** Exactly at the 1099-NEC threshold, which is reportable.
  - `form_1099_nec.Exactly At Painting.total_paid`: 2,000.00
  - `form_1099_nec.Exactly At Painting.reportable`: yes
- **Just Over Plumbing.** One cent over the 1099-NEC threshold.
  - `form_1099_nec.Just Over Plumbing.total_paid`: 2,000.01
  - `form_1099_nec.Just Over Plumbing.reportable`: yes
- **Office Landlord Holdings.** Office rent: a 1099-MISC, box 1.
  - `form_1099_misc.Office Landlord Holdings.total_paid`: 18,000.00
  - `form_1099_misc.Office Landlord Holdings.reportable`: yes
- **Same Number Electric.** Two vendors with one tax ID, each under the threshold and over it together.
  - `form_1099_nec.Same Number Electric.total_paid`: 1,200.00
  - `form_1099_nec.Same Number Electric.reportable`: yes
- **Same Number Lighting.** The second vendor with that tax ID.
  - `form_1099_nec.Same Number Lighting.total_paid`: 1,100.00
  - `form_1099_nec.Same Number Lighting.reportable`: yes
- **No Form On File Roofing.** Over the threshold with no W-9 on file and no tax ID.
  - `form_1099_nec.No Form On File Roofing.total_paid`: 2,600.00
  - `form_1099_nec.No Form On File Roofing.reportable`: yes
- **Incorporated Insurance Corp.** Not a 1099 vendor: on no 1099, however much it was paid.
- **Placeholder Hardware Store.** A store, for coding receipts to.
- **Cedar Lane.** A class that ends the year at a loss, beside two that do not. Pay, office rent and depreciation carry no class.
  - `profit_and_loss_by_class.Maple Court.net_income`: 93,638.86
  - `profit_and_loss_by_class.Harbor Street Duplex.net_income`: 68,250.00
  - `profit_and_loss_by_class.Cedar Lane.net_income`: -2,888.86
  - `profit_and_loss_by_class.Uncategorized.net_income`: -134,119.62
- **Made-up work van.** Owned before the books began, two years' depreciation taken: a full year of straight-line depreciation.
  - `depreciation`: 6,000.00
- **Made-up copier.** Bought during the year from Checking, with a salvage value.
  - `depreciation`: 810.00

## Form 941

| Line | Quarter 1 | Quarter 2 | Quarter 3 | Quarter 4 |
| --- | ---: | ---: | ---: | ---: |
| Line 1, employees | 4 | 3 | 4 | 4 |
| Line 2, wages | 62,743.50 | 89,874.50 | 95,040.00 | 123,658.88 |
| Line 3, federal income tax withheld | 9,376.36 | 13,862.43 | 14,565.36 | 19,192.90 |
| Line 5a, Social Security wages | 63,543.50 | 91,074.50 | 96,740.00 | 70,458.88 |
| Line 5a, tax | 7,879.39 | 11,293.24 | 11,995.76 | 8,736.90 |
| Line 5c, Medicare wages | 63,543.50 | 91,074.50 | 96,740.00 | 125,958.88 |
| Line 5c, tax | 1,842.76 | 2,641.16 | 2,805.46 | 3,652.81 |
| Line 5d, Additional Medicare wages | 0.00 | 0.00 | 0.00 | 40,000.00 |
| Line 5d, tax | 0.00 | 0.00 | 0.00 | 360.00 |
| Line 5e, total | 9,722.15 | 13,934.40 | 14,801.22 | 12,749.71 |
| Line 6, before adjustments | 19,098.51 | 27,796.83 | 29,366.58 | 31,942.61 |
| Line 7, fractions of cents | -0.05 | -0.06 | 0.00 | -0.01 |
| Line 12, total taxes | 19,098.46 | 27,796.77 | 29,366.58 | 31,942.60 |
| Line 16, month 1 | 1,030.40 | 10,031.87 | 9,397.76 | 11,555.11 |
| Line 16, month 2 | 9,001.47 | 8,953.79 | 9,984.41 | 8,062.41 |
| Line 16, month 3 | 9,066.59 | 8,811.11 | 9,984.41 | 12,325.08 |

## Form 940

| Line | Amount |
| --- | ---: |
| Line 3, total payments | 392,616.88 |
| Lines 4 and 5, exempt and over $7,000 | 358,717.38 |
| Line 7, taxable FUTA wages | 33,899.50 |
| Line 8, FUTA tax | 203.43 |

## W-2 and W-3

| Box | Olive Overbase | Harold Hourly | Sylvia Startjuly | Lee Leftinmay | Tess Twostates | W-3 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Box 1 | 235,200.00 | 53,417.38 | 28,800.00 | 5,899.50 | 48,000.00 | 371,316.88 |
| Box 2 | 46,568.04 | 4,313.84 | 2,449.80 | 1.62 | 3,663.75 | 56,997.05 |
| Box 3 | 184,500.00 | 53,417.38 | 30,000.00 | 5,899.50 | 48,000.00 | 321,816.88 |
| Box 4 | 11,439.00 | 3,311.88 | 1,860.00 | 365.75 | 2,976.00 | 19,952.63 |
| Box 5 | 240,000.00 | 53,417.38 | 30,000.00 | 5,899.50 | 48,000.00 | 377,316.88 |
| Box 6 | 3,840.00 | 774.55 | 435.00 | 85.50 | 696.00 | 5,831.05 |
| Box 12, code D | 12,000.00 | 0.00 | 1,200.00 | 0.00 | 0.00 | 13,200.00 |
| Box 16, IL | 235,200.00 | 53,417.38 | 28,800.00 | 5,899.50 | 23,040.00 | 346,356.88 |
| Box 17, IL | 11,642.40 | 2,644.16 | 1,425.60 | 292.03 | 1,140.48 | 17,144.67 |
| Box 16, IN | 0.00 | 0.00 | 0.00 | 0.00 | 24,960.00 | 24,960.00 |
| Box 17, IN | 0.00 | 0.00 | 0.00 | 0.00 | 736.32 | 736.32 |

## 1099-NEC

| Vendor | Paid, card payments left out | Reportable |
| --- | ---: | ---: |
| Partly By Card Repairs | 3,000.00 | yes |
| Entered As Expense Cleaning | 2,450.00 | yes |
| Just Under Landscaping | 1,999.99 | no |
| Exactly At Painting | 2,000.00 | yes |
| Just Over Plumbing | 2,000.01 | yes |
| Same Number Electric | 1,200.00 | yes |
| Same Number Lighting | 1,100.00 | yes |
| No Form On File Roofing | 2,600.00 | yes |

Form 1096: 6 forms, 14,350.01 in all.

## 1099-MISC, box 1

| Vendor | Paid, card payments left out | Reportable |
| --- | ---: | ---: |
| Office Landlord Holdings | 18,000.00 | yes |

Form 1096: 1 form, 18,000.00.

## Trial balance, December 31, 2026

| Account | Debit | Credit |
| --- | ---: | ---: |
| 1000 | 420,944.84 |  |
| 1100 | 5,600.00 |  |
| 1500 | 6,000.00 |  |
| 1510 |  | 18,810.00 |
| 1600 | 30,000.00 |  |
| 2100 |  | 2,396.85 |
| 2310 |  | 56,997.05 |
| 2320 |  | 17,880.99 |
| 2330 |  | 39,905.26 |
| 2340 |  | 11,302.10 |
| 2350 |  | 203.43 |
| 2360 |  | 868.78 |
| 2380 |  | 21,300.00 |
| 3000 |  | 250,000.00 |
| 3900 |  | 18,000.00 |
| 4000 |  | 303,000.00 |
| 4050 |  | 191,400.00 |
| 5100 | 312.48 |  |
| 6110 | 377,316.88 |  |
| 6120 | 26,495.89 |  |
| 6150 | 8,100.00 |  |
| 6300 | 5,100.00 |  |
| 6310 | 8,950.00 |  |
| 6400 | 84.37 |  |
| 6500 | 18,000.00 |  |
| 6600 | 18,350.00 |  |
| 6810 | 6,810.00 |  |
| Total | 932,064.46 | 932,064.46 |

## Profit and loss by class

| Class | Income | Cost of goods sold | Expenses | Net income |
| --- | ---: | ---: | ---: | ---: |
| Maple Court | 108,000.00 | 0.00 | 14,361.14 | 93,638.86 |
| Harbor Street Duplex | 78,000.00 | 0.00 | 9,750.00 | 68,250.00 |
| Cedar Lane | 5,400.00 | 0.00 | 8,288.86 | -2,888.86 |
| Uncategorized | 303,000.00 | 312.48 | 436,807.14 | -134,119.62 |

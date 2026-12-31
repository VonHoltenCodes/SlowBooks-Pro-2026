# ============================================================================
# 2027 state tables (#835) — only what each state has published.
# ----------------------------------------------------------------------------
# A run dated 2027 is figured with a state's 2027 tables only when they are
# here in full. Every other state refuses 2027 by default with a sentence
# (state_tax.state_tables_refusal) until a person ticks to figure it with its
# 2026 tables, which the run records (#1590). A 2027 StateSpec is written out
# field by field, and every figure in it is either from the state's own 2027
# publication, statute or agency page, or from the state's withholding table
# still in force on 2027-01-01: one with no end date and no calendar-year
# limit, for which the state has announced no revision (its source names the
# publication, its revision date and the words that show it has no year
# limit). Each figure is cited with the words that state it; nothing is
# estimated. The first batch was read 2026-12-08.
#
# California, Washington and New York have dedicated engines; their 2027
# figures are CA_YEARS[2027] (ca.py), WA_YEARS[2027] (wa.py) with
# WA_LNI_RATES_2027 (app/seed/wa_lni_rates.py) and NY_YEARS[2027] (ny.py).
#
# Second batch (#1392), read 2026-12-12: Texas, South Dakota, Wyoming,
# Pennsylvania and New York.
#
# Third batch (#1590), read 2026-12-17: Alabama, Alaska, Connecticut, the
# District of Columbia, Indiana, Maine, Michigan, New Jersey, Ohio, Utah,
# West Virginia and Wisconsin. Alabama, the District of Columbia, New
# Jersey, Ohio, Utah, West Virginia and Wisconsin are figured with the
# withholding tables still in force on 2027-01-01.
#
# Kansas (#1590), read 2026-12-18, once its 2027 unemployment wage base was
# published: figured with the withholding tables still in force.
#
# Fourth batch (#1392), read 2026-12-21: Illinois, North Carolina and
# Montana, once their revenue departments published 2027 withholding.
# WAITING_2027 says, for every other state, what its 2027 table still lacks.
#
# Rhode Island's 2027 unemployment wage bases and TDI rate (#1392), read
# 2026-12-23 in the Department of Labor and Training's release of
# 2026-12-21 and its 2027 UI and TDI Quick Reference: recorded in
# VERIFIED_2027, since the Division of Taxation's 2027 booklet is not out.
#
# Fifth batch (#1392), read 2026-12-24: Minnesota, once its 2027
# unemployment wage base was published (its booklet's computer formula and
# Paid Leave rate were recorded 2026-12-23); Vermont, whose GB-1210-2027 was
# posted 2026-12-23; and Virginia, by its Withholding Table for Wages Paid
# January 1, 2027, to December 31, 2027.
#
# VERIFIED_2027 holds 2027 figures already published for states whose 2027
# tables are not complete yet (most often the unemployment wage base, which
# the labor departments announce before the revenue departments publish
# withholding tables). When a person chooses to figure a 2027 run with such a
# state's 2026 tables, they replace the matching 2026 figures; published_2027
# lists what each one replaces, or why it replaces nothing.
# ============================================================================

from decimal import Decimal

from app.services.state_tax.tables import OtherItem, StateSpec, _br, _sd

D = Decimal

STATES_2027: dict[str, StateSpec] = {}


def _add(spec: StateSpec) -> None:
    assert spec.year == "2027", spec.code
    STATES_2027[spec.code] = spec


# --- No wage income tax --------------------------------------------------------
_add(
    StateSpec(
        "FL",
        "Florida",
        "none",
        D(7000),
        year="2027",
        source="s. 443.1217(2)(a)2., F.S. (flsenate.gov/Laws/Statutes/2026/443.1217): wages exclude remuneration 'in excess of the first $7,000 of remuneration paid to the individual by an employer'; fixed by statute, not indexed (suspended only in a year the Federal Government requires repayment of a trust-fund advance).",
    )
)
_add(
    StateSpec(
        "NH",
        "New Hampshire",
        "none",
        D(14000),
        year="2027",
        source="RSA 282-A:69, I (gc.nh.gov/rsa/html/XXIII/282-A/282-A-69.htm): wages 'not to exceed $14,000 which have been paid to an individual in any calendar year'; fixed by statute, not indexed.",
        notes="No tax on wages.",
    )
)
_add(
    StateSpec(
        "NV",
        "Nevada",
        "none",
        D(45400),
        year="2027",
        source="Nevada Employment Security Division, Research & Analysis Bureau memorandum 'MWBA & Taxable Wage Base' (2026-06-01), https://nevadaworkforce.com/_docs/EDS_Wage-Benefit/MWB-Statewide-2026.pdf: 'the UI taxable wage base, effective January 1, 2027, has been determined to be $45,400' (NRS 612.545).",
    )
)

_add(
    StateSpec(
        "TX",
        "Texas",
        "none",
        D(9000),
        year="2027",
        source="Tex. Labor Code Sec. 201.082(1) (statutes.capitol.texas.gov, Labor Code ch. 201): 'wages' does not include 'that part of the remuneration paid by an employer to an individual for employment during a calendar year that exceeds remuneration to the individual ... by the employer, of $9,000'; fixed by statute, not indexed. Texas Workforce Commission, Your Tax Rates (https://www.twc.texas.gov/programs/unemployment-tax/your-tax-rates): 'You pay unemployment tax on the first $9,000 that each employee earns during the calendar year.'",
    )
)
_add(
    StateSpec(
        "SD",
        "South Dakota",
        "none",
        D(15000),
        year="2027",
        source="SDCL 61-1-46 (sdlegislature.gov/Statutes/61-1-46): the term wages 'does not include remuneration of more than ... (10) Fifteen thousand dollars, on and after January 1, 2015'; fixed by statute, not indexed. SD Department of Labor & Regulation (dlr.sd.gov/ra/businesses): 'The wage base for calendar year 2026 remains at $15,000.'",
        notes="SD's employer administrative fee on taxable wages is not modelled.",
    )
)
_add(
    StateSpec(
        "WY",
        "Wyoming",
        "none",
        D(34900),
        year="2027",
        source="Wyoming Department of Workforce Services, Unemployment Taxable Wage Base (https://dws.wyo.gov/dws-division/unemployment-insurance/wyui/unemployment-taxable-wage-base/): 'Year Rate 2027 $34,900 2026 $33,800'.",
    )
)

# --- Flat-rate states ----------------------------------------------------------
# Idaho publishes no table per calendar year: its percentage table stays in
# force until the Tax Commission revises it, "usually partway into a year".
# The 07-23-2026 edition is the one in force for pay dates from 2027-01-01, read
# 2026-12-17; the wage base is the Department of Labor's 2027 Notice of Tax
# Rate (#1590).
_add(
    StateSpec(
        "ID",
        "Idaho",
        "flat",
        D(61500),
        flat_rate=D("0.053"),
        std_deduction=_sd(16100, 32200, 16100),
        year="2027",
        source="Idaho State Tax Commission, EPB00744 Table for Percentage Computation Method of Withholding (07-23-2026), the edition in force for 2027 pay dates (https://tax.idaho.gov/document-mngr/pubs_EPB00744): Annual Payroll Period, 'Single Persons Including Head of Household' '$16,100 5.3% of the amount over $16,100', 'Married Persons' '$32,200 5.3% of the amount over $32,200'. Computing Idaho withholding (https://tax.idaho.gov/taxes/income-tax/withholding/computing/): 'We revise withholding tables as needed, and it's usually partway into a year.'; 'The Idaho Child Tax Credit has sunsetted per Idaho Code Section 63-3029L. Because the credit is no longer in effect, the allowance amount will be zero.' SUI: Idaho Department of Labor, 2027 Notice of Tax Rate (mailed 2026-12-10), '2027 Tax Rate Details Effective 2027 Q1 ... Taxable Wage Base $61,500'.",
        notes="Head of household uses the single table. Idaho W-4 allowances are worth $0 (the child tax credit allowance sunset), so employee.state_allowances has no effect. When the Tax Commission revises EPB00744 partway into 2027, this entry needs the new edition.",
    )
)
_add(
    StateSpec(
        "PA",
        "Pennsylvania",
        "flat",
        D(10000),
        flat_rate=D("0.0307"),
        employee_items=(
            OtherItem(
                "PA employee unemployment contribution", D("0.0007"), None, kind="ui"
            ),
        ),
        year="2027",
        source="Tax Reform Code of 1971, Act of Mar. 4, 1971, P.L. 6, No. 2, Section 302(a) and (b) (72 P.S. 7302; palegis.us, Unconsolidated Statutes, 1971 Act 2, as amended Dec. 14, 2023, No. 64): a tax 'upon each dollar of income received ... at the rate of three and seven hundredths per cent'; no year limit. PA Department of Revenue, Personal Income Tax Rates (https://www.pa.gov/agencies/revenue/resources/tax-rates/personal-income-tax-rates): 'Tax Year Rate 2004 - Present 3.07%'; Employer Withholding (https://www.pa.gov/agencies/revenue/resources/tax-types-and-information/employer-withholding): 'Entities are required to withhold PA personal income tax at a flat rate of 3.07 percent of compensation'. UC: PA Department of Labor & Industry, Calculating Contributions (https://www.pa.gov/agencies/dli/resources/for-employers-and-educators/how-to-file/uc-tax/calculating-contributions--penalties-and-interest): taxable wage base 'Year Taxable Wage Base 2018 and thereafter $10,000'; 'The employee contribution rate has been set at 0.07 percent for the calendar year 2027.'",
        notes="No deductions or exemptions. The employee UC contribution is on all gross wages (no cap). Local EIT (municipal + school) - use employee.local_tax_rate.",
    )
)
_add(
    StateSpec(
        "IA",
        "Iowa",
        "flat",
        D(21100),
        flat_rate=D("0.038"),
        std_deduction=_sd(13400, 26800, 20125),
        exemption=D("1052.63"),
        year="2027",
        source="Iowa Department of Revenue, Iowa Withholding Formula 'Effective January 1, 2027, Released November 2026', https://revenue.iowa.gov/media/61/download: deduction D Annually '$13,400.00 $20,125.00 $26,800.00' (Other or MFJ with a working spouse / head of household / MFJ spouse without earned income or QSS); 'T2 = T1 x 3.80% (or 0.038)'; 2023-or-earlier IA W-4 allowances 'by $40'. SUI: Iowa Workforce Development (workforce.iowa.gov, 2026-06-30): 'The taxable wage base for Calendar Year 2027 will be $21,100'.",
        notes="The married deduction is the $26,800 one-earner amount; a two-earner couple should use $13,400 (treat as single). Allowances are a $40 credit each: $1,052.63 per allowance x 3.8% = $40; a 2024+ IA W-4 states the credit in dollars, so enter its total / $40 as allowances.",
    )
)

# --- Bracket states -----------------------------------------------------------
_add(
    StateSpec(
        "MO",
        "Missouri",
        "brackets",
        D(8500),
        brackets=_br(
            [
                (0, 0),
                (1392, 2),
                (2784, 2.5),
                (4176, 3),
                (5568, 3.5),
                (6960, 4),
                (8352, 4.5),
                (9744, 4.7),
            ],
            [
                (0, 0),
                (1392, 2),
                (2784, 2.5),
                (4176, 3),
                (5568, 3.5),
                (6960, 4),
                (8352, 4.5),
                (9744, 4.7),
            ],
        ),
        std_deduction=_sd(16600, 16600, 24925),
        year="2027",
        source="Missouri DOR, 2027 Missouri Withholding Tax Formula, https://dor.mo.gov/forms/Withholding%20Formula_2027.pdf: 'Single: $16,600', 'Married and Spouse Works: $16,600', 'Married and Spouse Does Not Work ... $33,200', 'Head of Household: $24,925.'; annual payroll '$0.00 to $1,392.00' at 0.00%, then 2.00% / 2.50% / 3.00% / 3.50% / 4.00% / 4.50% per $1,392 step, '4.70% ... 9,744.01 and over'. SUI: Missouri DES (labor.mo.gov/des/employers/tax-rates), Taxable Wage Limitations '2027 | $8,500'.",
        notes="Married uses the $16,600 'spouse works' deduction (the default unless the MO W-4 line 1 box is checked); an employee whose spouse does not work is entitled to $33,200 - not modelled. No allowances. DOR rounds the withholding to whole dollars; the engine does not.",
    )
)
_add(
    StateSpec(
        "NE",
        "Nebraska",
        "brackets",
        D(9000),
        brackets=_br(
            [
                (0, 0),
                (3530, 2.26),
                (6910, 3.22),
                (22450, 3.69),
                (32540, 3.81),
                (41310, 3.93),
                (77590, 4.03),
            ],
            [
                (0, 0),
                (8430, 2.26),
                (13390, 3.22),
                (33360, 3.69),
                (51890, 3.81),
                (64370, 3.93),
                (85370, 4.03),
            ],
        ),
        exemption=D(2510),
        year="2027",
        source="Nebraska 2027 Circular EN (8-429-1998 Rev. 8-2026, 'Paid on or after January 1, 2027'), https://revenue.nebraska.gov/sites/default/files/doc/business/Cir_En_2026/2027cir_en_whole.pdf: Withholding Allowance Table 'Effective January 1, 2027' 'Annually ... 2,510.00'; Table 7 Annual, single 'Not over $ 3,530 $0.00' ... '77,590 - 2,709.04 plus 4.03% 77,590', married 'Not over $ 8,430' ... '85,370 - 2,739.68 plus 4.03% 85,370'. SUI: Nebraska DOL Combined Tax Rates (dol.nebraska.gov/UITax/UnemploymentInsuranceTax/CombinedTaxRates), CY 2027 taxable wage base '$9,000/ $24,000' ($24,000 for category-20 employers).",
        notes="Head of household uses the single table (Circular EN). The 1.5%-of-wages minimum-withholding rule for employees claiming many allowances is not modelled.",
    )
)
_add(
    StateSpec(
        "OK",
        "Oklahoma",
        "brackets",
        D(24400),
        brackets=_br(
            [(0, 0), (3750, 2.5), (4900, 3.5), (7200, 4.5)],
            [(0, 0), (7500, 2.5), (9800, 3.5), (14400, 4.5)],
        ),
        std_deduction=_sd(6350, 12700, 6350),
        exemption=D(1000),
        year="2027",
        source="Oklahoma Income Tax Withholding Tables 2027, Packet OW-2 'Revised 11-2026', 'Effective Date: January 1, 2027', https://oklahoma.gov/content/dam/ok/en/tax/documents/resources/publications/businesses/withholding-tables/WHTables-2027.pdf: Table 7 Annual, single '$10,100 $11,250 $ 0.00 +(2.50% of the excess over $10,100)', '$11,250 $13,550 $ 28.75 +(3.50% ...)', '$13,550 and above $109.25 +(4.50% ...)'; married $20,200 / $22,500 / $27,100; withholding allowance 'Annual 1 $ 1,000.00'. SUI: OESC Contribution Rates (oklahoma.gov/oesc/employers/tax/contribution-rates.html), calendar year 2027 'Taxable Wage Base' '$24,400'.",
        notes="Modelled as a $6,350 / $12,700 deduction plus brackets at 3,750 / 4,900 / 7,200 (x 2 married), which reproduces Table 7 exactly. OW-2 has single and married tables only; head of household uses single.",
    )
)
_add(
    StateSpec(
        "SC",
        "South Carolina",
        "brackets",
        D(14000),
        brackets=_br([(0, 1.99), (19000, 5.21)], [(0, 1.99), (19000, 5.21)]),
        exemption=D(2250),
        year="2027",
        source="SC DOR WH-1603F, Formula for Computing South Carolina 2027 Withholding Tax (Rev. 10/28/26), https://dor.sc.gov/sites/dor/files/forms/WH1603F_2027.pdf: '$2,250 per personal allowance claimed'; SCIAD '$0 if zero allowances claimed OR 10% of gross wages if claiming one or more allowances, up to $3,750 total'; '$0 $19,000 1.99%', '$19,000 and above 5.21%, then subtract $611.80'. SUI: SC DEW 2027 Unemployment Insurance Tax Rate Table (dew.sc.gov/node/60): 'Please note that tax rates are applicable to the first $14,000 each employee earns.'",
        notes="SIMPLIFIED: WH-1603F's SCIAD deduction (10% of annual wages, max $3,750, only when one or more allowances are claimed) depends on wages and is not modelled. Exact for employees claiming zero allowances; an employee claiming allowances is over-withheld by 5.21% of that deduction (up to $195.38 a year).",
    )
)

# --- Kentucky (flat) and Colorado (DR 1098 withholding table) ------------------
_add(
    StateSpec(
        "KY",
        "Kentucky",
        "flat",
        D(12000),
        flat_rate=D("0.035"),
        std_deduction=_sd(3470, 3470, 3470),
        year="2027",
        source="Kentucky DOR, 2027 Kentucky Withholding Tax Formula, 42A003 (TCF)(10-2026) (listed as '2027 Withholding Computer Formula 2027, Current - 42A003(TCF)' on https://revenue.ky.gov/Business/Pages/Employer-Payroll-Withholding.aspx): '2027 Kentucky Standard Deduction: $3,470', '2027 Kentucky Tax Rate: 3.5% of taxable income'; annual wages 'minus the Kentucky standard deduction equals annual Kentucky wages', tax at 3.5%, divided by the annual pay periods. The Employer Payroll Withholding page: 'The Kentucky Withholding Tax rate will be 3.5% for tax year 2027.' SUI: Kentucky Office of Unemployment Insurance, Taxable Wage Base and Surcharge Information (https://ui.ky.gov/Redesign/ResourcePages/TaxableWageBase.aspx): '2027 $12,000 0.00'.",
        notes="No allowances: the formula has no per-allowance amount and one deduction for every filing status. An employee with more than one W-2 may need an extra $121.45 a year withheld (the formula's note: the deduction is taken once).",
    )
)
_add(
    StateSpec(
        "CO",
        "Colorado",
        "table",
        D(32100),
        table=(
            (D(0), D(0), D("0.037")),
            (D(25001), D(925), D("0.042")),
            (D(100001), D(4075), D("0.044")),
            (D(500001), D(21675), D("0.074")),
            (D(750001), D(40175), D("0.079")),
            (D(1000001), D(59925), D("0.084")),
        ),
        std_deduction=_sd(5500, 11000, 8500),
        employee_items=(OtherItem("CO FAMLI (employee)", D("0.0043"), D(192300)),),
        employer_items=(OtherItem("CO FAMLI (employer)", D("0.0043"), D(192300)),),
        year="2027",
        source="Colorado DOR, DR 1098 (11/17/26) 2027 Colorado Withholding Worksheet for Employers: line 1d '$11,000 if married filing jointly or qualifying surviving spouse; $5,500 if single or married filing separately; or $8,500 if head of household'; Withholding Table rows (Column B 'are at least', Column D 'Lower Bracket Withholding', Column E 'Marginal Rate') '$0 $25,000 $0 0.037', '$25,001 $100,000 $925 0.042', '$100,001 $500,000 $4,075 0.044', '$500,001 $750,000 $21,675 0.074', '$750,001 $1,000,000 $40,175 0.079', '$1,000,001 N/A $59,925 0.084'; line 2b 'subtract Column B of the Withholding Table from Line 1e', 2c 'multiply line 2b by Column E', 2d 'add lines 2a and 2c', 3c 'Divide line 3b by line 1b'. FAMLI (https://famli.colorado.gov/individuals-and-families/how-famli-works/premium-and-benefits-calculator): 'The premiums in 2027 are set to 0.86% of the employee's wage, with 0.43% paid by the employer and 0.43% paid by the employee', 'wages up to the Federal Social Security Wage Cap, which is $192,300 for earnings in 2027'. SUI: CDLE Premium Rates (https://cdle.colorado.gov/ui/employers/requirements/premiums/premium-rates), chargeable wage limits '2027 $32,100'.",
        notes="The table is the worksheet's, row for row: Column D plus Column E on Line 1e less Column B. A whole-dollar table leaves the cents between $25,000 and $25,001 (and each later row's) in neither row; they stay in the lower row. Line 1d is the amount for an employee with only a federal W-4 (no W-4 counts as single); a DR 0004 Line 2 deduction and Line 3 tax credit allowance are not modeled (allowances have no effect), and DR 0004 Line 4 additional withholding is the state extra withholding. Married is married filing jointly ($11,000); married filing separately uses single. Employers with 9 or fewer employees owe no employer FAMLI share.",
    )
)

# --- Third batch (#1590), read 2026-12-17 -------------------------------------
# Every figure below was read on 2026-12-17 on the page named in its source,
# except those that were VERIFIED_2027 rows, read 2026-12-08 and not read
# again: Connecticut's and Utah's unemployment wage bases, New Jersey's NJDOL
# rates and wage bases, and the Indiana rates page.
# "Still in force" names a withholding publication with no end date and no
# calendar-year limit, for which the state has announced no revision: it is
# the table employers use on 2027-01-01.
SS_BASE_2027_SOURCE = (
    "SSA, Cost-of-Living Increase and Other Determinations for 2027, Federal "
    "Register document 2026-21796 (https://public-inspection.federalregister.gov/2026-21796.pdf): "
    "'The OASDI contribution and benefit base is $192,300 for remuneration paid "
    "in 2027 and self-employment income earned in tax years beginning in 2027.'"
)

_add(
    StateSpec(
        "AK",
        "Alaska",
        "none",
        D(56900),
        employee_items=(
            OtherItem(
                "AK employee unemployment insurance", D("0.005"), D(56900), kind="ui"
            ),
        ),
        year="2027",
        source="Alaska DOL&WD Employment Security Tax, 2027 Unemployment Insurance Tax Rates (https://labor.alaska.gov/estax/2027-experience-rates.html): 'The 2027 Taxable Wage Base is $56,900.00'; 'The 2027 Employee Rate is 0.50%'.",
        notes="No tax on wages. The employee unemployment contribution is capped at the taxable wage base, as in 2026.",
    )
)

# --- Flat-rate states (third batch) -------------------------------------------
_add(
    StateSpec(
        "IN",
        "Indiana",
        "flat",
        D(9500),
        flat_rate=D("0.029"),
        exemption=D(1000),
        year="2027",
        source="Indiana Department of Revenue, Departmental Notice #1 (R48 / 01-27), 'Effective Jan. 1, 2027', https://www.in.gov/dor/files/dn01.pdf: 'The rates in this notice are effective for withholding purposes for periods beginning on or after Jan. 1, 2027.'; 'For 2027, the state adjusted gross income tax rate for individuals is 2.90%.'; 'Each employee is entitled to deduct $1,000 per year per exemption claimed on line 5 of his/her Form WH-4.'; 'Most employees are entitled to deduct $1,500 per year per qualifying dependent exemption claimed on line 6 of his/her Form WH-4.'; 'Most employees are entitled to deduct $3,000 per year per qualifying adopted child claimed on line 8 of his/her Form WH-4.'; its example 'State Tax to Withhold $473.08 x .029 = $13.72'. DOR rates page (https://www.in.gov/dor/resources/tax-rates-and-reports/rates-fees-and-penalties/): 'The Indiana Individual adjusted gross income tax rate for 2026 is 2.95% and will adjust in 2027 to 2.90%.' SUI: IC 22-4-4-2(b) (Indiana Code 2026, https://iga.in.gov/ic/2026/Title_22.pdf): 'the taxable wage base is no higher than nine thousand five hundred dollars ($9,500) paid in a calendar year to an individual by an employer'; DWD Rate Computation (https://www.in.gov/dwd/indiana-unemployment/employers/employer-guide/rate-computation): 'Premiums are based on the first $9,500 of gross wages per employee per calendar year.'",
        notes="County income tax is required: set employee.local_tax_rate to the county rate (DN #1 lists the rates effective Jan. 1, 2027). Dependent exemptions are $1,500 each (count a dependent as 1.5 allowances) and adopted children $3,000.",
    )
)
_add(
    StateSpec(
        "MI",
        "Michigan",
        "flat",
        D(9000),
        flat_rate=D("0.0425"),
        exemption=D(6100),
        year="2027",
        source="Michigan Treasury, Withholding Tax Information by Calendar Year (https://www.michigan.gov/taxes/business-taxes/withholding/calendar-year-tax-information): '2027 Withholding Rate: 4.25% Personal Exemption: $6,100'; there is no 2027 Form 446 (the 2027 withholding forms page, https://www.michigan.gov/taxes/biz-forms/withholding/2027-withholding-tax-forms, lists '446 (Discontinued) Michigan Income Tax Withholding Guide'). SUI: the good-standing base, as the 2026 entry carries it (the $9,500 base for delinquent employers is in the notes). UIA, Michigan Employer Advisor, November 2026 (https://www.michigan.gov/leo/bureaus-agencies/uia/employers/michigan-employer-advisor/2026/11/20/november): 'Because the Trust Fund exceeded the $2.5 billion threshold on June 30, 2026, qualified employers will continue to benefit from the reduced $9,000 taxable wage base in 2027.'; LEO news release, December 1, 2026 (https://www.michigan.gov/leo/news/2026/12/01/uia-urges-employers-to-review-accounts-and-payments-for-tax-savings-in-2027): 'Employers who are delinquent on their unemployment tax obligations will be taxed on the first $9,500 of wages.'; MCL 421.44(4): 'the taxable wage limit for the calendar year is reduced to $9,000.00 for an employer that is not delinquent in the payment of unemployment contributions, penalties, or interest.'",
        notes="Cities with an income tax (Detroit, Grand Rapids...) - use employee.local_tax_rate. The SUI base is $9,500 for employers delinquent on their unemployment tax obligations.",
    )
)
_add(
    StateSpec(
        "UT",
        "Utah",
        "flat",
        D(52700),
        flat_rate=D("0.0445"),
        year="2027",
        source="Utah State Tax Commission, Publication 14, Withholding Tax Guide, Rev. 4/26, 'Effective June 1, 2026', https://files.tax.utah.gov/tax/forms/pubs/pub-14.pdf - still in force for 2027: 'The income tax withholding tables in this revision are effective for pay periods beginning on or after June 1, 2026', with no end date and no calendar-year limit, and no 2027 revision found. Schedule 7, ANNUAL Payroll Period: '2. Multiply line 1 by .0445 (4.45%)'; Single '3. Base allowance 485', '4. Line 1 minus $9,348 (not less than 0)'; Married '3. Base allowance 970', '4. Line 1 minus $18,696 (not less than 0)'; '5. Multiply line 4 by .013 (1.3%)'. Utah Code 59-10-104 as amended by S.B. 60 (2026 General Session, enrolled, https://le.utah.gov/Session/2026/bills/enrolled/SB0060.pdf): '(2) For purposes of Subsection (1), for a taxable year, the tax is an amount equal to the product of: (a) the resident individual's state taxable income for that taxable year; and (b) 4.45%.' (no year limit). SUI: Utah DWS (https://jobs.utah.gov/ui/employer/Public/Questions/TaxRates.aspx): 'During 2027, the taxable wage base is $52,700.00.'",
        notes="SIMPLIFIED: Pub 14 subtracts a credit of $485 (single) / $970 (married) that phases out at 1.3% of annual wages over $9,348 / $18,696. The credit is not modelled: exact for single filers earning $46,656 or more and married filers earning $93,311 or more; below that the engine over-withholds by the remaining credit (at most $485 single / $970 married a year).",
    )
)

_add(
    StateSpec(
        "AZ",
        "Arizona",
        "flat",
        D(8000),
        default_rate=D("0.020"),
        year="2027",
        source="Arizona Form A-4, 'Employee\u2019s Arizona Withholding Election 2027' (ADOR 10121 (26), https://azdor.gov/sites/default/files/document/FORMS_WITHHOLDING_2027_A-4_f.pdf), Box 1: 'Withhold from gross taxable wages at the percentage checked (check only one percentage): 0.5% 1.0% 1.5% 2.0% 2.5% 3.0% 3.5%'; its employer instructions (https://azdor.gov/sites/default/files/document/FORMS_WITHHOLDING_2027_A-4_i.pdf): 'If the employee fails to complete the form, the employer must withhold Arizona income tax at the default rate, 2.0% of the employee\u2019s wages until the employer receives a completed Form A-4 from that employee.' A.R.S. 23-622(B)(1)(b) (https://www.azleg.gov/ars/23/00622.htm): '$8,000 paid in the 2023 calendar year or in a calendar year thereafter'; fixed by statute, not indexed. Read 2026-12-17.",
        notes="Employee elects a rate on Form A-4 (0.5%-3.5% in half-point steps); 2.0% is the default when none is on file. Set employee.state_rate_override. There are no deductions or allowances.",
    )
)

# --- Bracket states (third batch) ---------------------------------------------
_add(
    StateSpec(
        "AL",
        "Alabama",
        "brackets",
        D(8000),
        brackets=_br([(0, 2), (500, 4), (3000, 5)], [(0, 2), (1000, 4), (6000, 5)]),
        std_deduction=_sd(2500, 5000, 2500),
        base_exemption=_sd(1500, 3000, 3000),
        exemption=D(1000),
        year="2027",
        source="Alabama Department of Revenue, Withholding Tax Tables and Instructions for Employers and Withholding Agents, cover 'REVISED January 2026', https://www.revenue.alabama.gov/wp-content/uploads/2026/01/whbooklet_0126.pdf - still in force for 2027: the booklet carries no end date and no year limit (its only date is the cover's 'REVISED January 2026'; the tables and the formula name no tax year), and ALDOR has announced no 2027 edition or notice. Formula For Computing Alabama Withholding Tax, p.6-7: 'Employee claims “0” or “Single (S)” exemption: – GI of $25,999 or less deduct $3,000 ... – GI of $35,500 or more deduct $2,500'; 'Married Filing Jointly (M) ... – GI of $25,999 or less deduct $8,500 ... – GI of $35,500 or more deduct $5,000'; 'Head of Family (H) ... – GI of $25,999 or less deduct $5,200 ... – GI of $35,500 or more deduct $2,500'; '– None if employee claims “0” exemption – $1,500 if employee claims “S” or “MS” – $3,000 if employee claims “M” or “H”'; '– $1,000 if gross income less than or equal to $50,000 – $500 if gross income greater than $50,000 but less than or equal to $100,000 – $300 if gross income greater than $100,000'; S/H/MS '1st $ 500 2% / Next $2,500 4% / Over $3,000 5%', M '1st $1,000 2% / Next $5,000 4% / Over $6,000 5%'. Ala. Code 40-18-15(b) as restated by HB527 (2026 RS, enrolled, https://alison.legislature.state.al.us/files/pdf/SearchableInstruments/2026RS/HB527-enr.pdf) keeps the latest tier '(4) For tax years beginning after December 31, 2021' and adds none later. SUI: Alabama Department of Workforce FAQ (https://adol.alabama.gov/faq/): 'The employer is taxed on the first $8,000 paid by the employer to the worker during the calendar year.'; ALDOR (https://www.revenue.alabama.gov/tax-types/unemployment-compensation-tax/): 'Tax is due by an employer on the first $8,000 paid to each employee during a calendar year.'",
        notes="Standard deduction uses the floor amounts that apply at gross income >= $35,500 ($2,500 / $5,000 / $2,500); below $26,000 the published amounts are $500 / $3,500 / $2,700 higher (up to $25 / $175 / $135 a year more tax here). The deduction for the employee's annualized federal income tax withholding (line 2B) cannot be modelled: this over-withholds 5% of federal withholding. Dependents are $1,000 each regardless of income here ($500 / $300 above $50,000 / $100,000 in the formula). An A-4 claiming '0' gets no personal exemption - this assumes S, M or H is claimed. Occupational taxes - use employee.local_tax_rate.",
    )
)
_add(
    StateSpec(
        "CT",
        "Connecticut",
        "brackets",
        D(27900),
        brackets=_br(
            [  # Withholding Code F (single) - TPG-211 fitted on gross annual wages
                (0, 0),
                (15000, 2.4083),
                (30000, 8.2518),
                (44000, 4.725),
                (50000, 4.95),
                (56500, 6.3286),
                (60000, 11.2056),
                (64500, 5.993),
                (100000, 6.0),
                (101500, 6.7143),
                (105000, 6.5),
                (150000, 6.05),
                (200000, 8.3),
                (250000, 8.7),
                (345000, 6.9581),
                (500000, 7.99),
                (540000, 6.99),
            ],
            [  # Withholding Code C (married, spouse not employed)
                (0, 0),
                (24000, 1.7),
                (44000, 3.825),
                (48000, 8.2261),
                (71000, 4.3648),
                (96000, 12.095),
                (100000, 13.5),
                (100500, 6.5),
                (145500, 5.5917),
                (200000, 6.0),
                (210000, 6.5),
                (300000, 6.05),
                (400000, 8.3),
                (500000, 8.7),
                (690000, 6.9581),
                (1000000, 7.99),
                (1080000, 6.99),
            ],
            [  # Withholding Code B (head of household)
                (0, 0),
                (19000, 1.6),
                (35000, 4.3583),
                (38000, 8.2264),
                (56000, 4.4378),
                (74000, 10.36),
                (78500, 7.1667),
                (80000, 6.4275),
                (114500, 5.5879),
                (160000, 6.0),
                (168000, 6.5),
                (240000, 6.05),
                (320000, 8.25),
                (400000, 8.65),
                (552000, 6.9565),
                (800000, 7.99),
                (864000, 6.99),
            ],
        ),
        employee_items=(OtherItem("CT Paid Leave", D("0.005"), D(192300)),),
        year="2027",
        source="Connecticut DRS TPG-211, 2027 Withholding Calculation Rules (Rev. 12/26), 'Effective January 1, 2027', https://portal.ct.gov/-/media/drs/forms/2026/wth/tpg-211_1226.pdf: 'The 2027 withholding calculation rules and 2027 withholding tables are unchanged from 2026.'; 'There is no percentage method available to determine Connecticut wage withholding.' Its Tables A (personal exemptions), B (initial tax), C (2% phase-out add-back), D (recapture) and E (personal tax credits) are character for character those of TPG-211 Rev. 12/25 (https://portal.ct.gov/-/media/drs/forms/2025/wth/tpg-211_1225.pdf), from which the code F / C / B schedules below were fitted; Table A in the 2027 PDF: Code F '$ 0 $30,000 $15,000', Code C '$ 0 $48,000 $24,000', Code B '$ 0 $38,000 $19,000'. CT Paid Leave (https://www.ctpaidleave.org/how-ct-paid-leave-works/contributions): 'The CT Paid Leave Board of Directors has voted to maintain the contribution rate at 0.5% for 2027.'; 'Employees contribute until they reach the Social Security contribution limit.' "
        + SS_BASE_2027_SOURCE
        + " SUI: CT DOL (https://portal.ct.gov/dol/divisions/unemployment-insurance-tax/important-information-regarding-unemployment-insurance-tax-and-benefits-for-2027): 'The taxable wage base (TWB) increases from $27,000 to $27,900.'",
        notes="Connecticut has no percentage method: every table (exemption phase-out, add-back, recapture, credit) keys off annualized gross wages, so each withholding code is encoded here as an equivalent marginal schedule on gross wages with no separate exemption. single = code F, married = code C (spouse not employed), head_of_household = code B. Exact at the schedule's break points ($50,000, $52,000, $64,500, $100,000... single) and within one table step ($25-$90) elsewhere; up to $110 high below $30,000 where the credit varies. Codes A and D (two-earner married) are not available - use code F (single) for an A or D employee, which is within $20 of code A above $56,000.",
    )
)
_add(
    StateSpec(
        "DC",
        "District of Columbia",
        "brackets",
        D(9000),
        brackets=_br(
            [
                (0, 4),
                (10000, 6),
                (40000, 6.5),
                (60000, 8.5),
                (250000, 9.25),
                (500000, 9.75),
                (1000000, 10.75),
            ],
            [
                (0, 4),
                (10000, 6),
                (40000, 6.5),
                (60000, 8.5),
                (250000, 9.25),
                (500000, 9.75),
                (1000000, 10.75),
            ],
        ),
        exemption=D(4300),
        employer_items=(
            OtherItem("DC Paid Family Leave (employer)", D("0.0075"), None),
        ),
        year="2027",
        source="The same chain of sources as the 2026 entry, each read for 2027. DC OTR has published no withholding tables since FR-230; its method is OTR Tax Notice 2022-08, 'District of Columbia Withholding for Tax Year 2022' (2022-10-17, https://otr.cfo.dc.gov/release/otr-tax-notice-2022-08-district-columbia-withholding-tax-year-2022): 'Taxpayers are encouraged to use the new 2022 tax rate schedule ... and the federal allowance amount for tax year 2022.'; OTR's notices list (https://otr.cfo.dc.gov/page/otr-tax-notices-and-guidance) has no later withholding notice. FR-230 (Rev. 11/17, https://otr.cfo.dc.gov/sites/default/files/dc/sites/otr/publication/attachments/2018%20FR-230_12.13.17.pdf): 'The standard deduction will not be used in the withholding calculation.' Both OTR documents name a year (2018, 2022); the figures applied with them are each 2027-valid: rate schedule, D.C. Code 47-1806.03(a)(11) (https://code.dccouncil.gov/us/dc/council/code/sections/47-1806.03): 'In the case of taxable years beginning after December 31, 2021, ... Not over $10,000 4% of the taxable income Over $10,000 but not over $40,000 $400, plus 6% of the excess over $10,000 Over $40,000 but not over $60,000 $2,200, plus 6.5% of the excess over $40,000 Over $60,000 but not over $250,000 $3,500, plus 8.5% of the excess over $60,000 Over $250,000 but not over $500,000 $19,650, plus 9.25% of the excess over $250,000 Over $500,000 but not over $1,000,000 $42,775, plus 9.75% of the excess over $500,000 Over $1,000,000 $91,525, plus 10.75% of the excess over $1,000,000' (no later-dated paragraph); federal allowance amount, IRS Publication 15-T 'For use in 2027' (https://www.irs.gov/pub/irs-pdf/p15t.pdf): 'Multiply the number of allowances claimed on line 5 of an employee’s 2019 or earlier Form W-4 by $4,300'. DC Paid Family Leave, D.C. Code 32-541.03(a) (https://code.dccouncil.gov/us/dc/council/code/sections/32-541.03): 'A covered employer shall contribute an amount equal to 0.75% of the wages of each of its covered employees' (no year limit). SUI: D.C. Code 51-103(6) (https://code.dccouncil.gov/us/dc/council/code/sections/51-103): 'the term “wages” shall not include any amount in excess of $9,000 actually paid to any person arising out of employment in 1997 or in any succeeding calendar year.'",
        notes="No standard deduction in withholding; $4,300 per D-4 allowance. The same schedule applies to every filing status.",
    )
)
_add(
    StateSpec(
        "ME",
        "Maine",
        "brackets",
        D(12000),
        brackets=_br(
            [(0, 5.8), (28250, 6.75), (66850, 7.15), (1030400, 9.15)],
            [(0, 5.8), (56500, 6.75), (133750, 7.15), (1545600, 9.15)],
        ),
        std_deduction=_sd(13750, 30350, 13750),
        exemption=D(5450),
        employee_items=(
            OtherItem(
                "ME Paid Family and Medical Leave (employee)", D("0.005"), D(192300)
            ),
        ),
        employer_items=(
            OtherItem(
                "ME Paid Family and Medical Leave (employer)", D("0.005"), D(192300)
            ),
        ),
        year="2027",
        source="Maine Revenue Services, Withholding Tables for 2027 Individual Income Tax, Revised: October 2026, https://www.maine.gov/revenue/sites/maine.gov.revenue/files/inline-files/27_wh_tab_instr.pdf, Maine Income Tax Withholding - Percentage Method - 2027, p.6: 'Step 2 Multiply the number of withholding allowances the employee claims by $5,450.'; 'If the annualized wage amount determined under Step 1 is $105,400 or less for a single taxpayer, the Maine standard deduction amount for withholding purposes is $13,750. If the annualized income determined under Step 1 is $210,850 or less for a married taxpayer, the Maine standard deduction amount for withholding purposes is $30,350.'; 'If the annualized wage amount determined under Step 1 is $180,400 or more for a single taxpayer or $360,850 or more for a married taxpayer, the Maine standard deduction amount is $0.'; single 'Less than $28,250 5.80% of income / $28,250 but less than $66,850 $1,639 plus 6.75% of excess over $28,250 / $66,850 or more (1) $4,245 plus 7.15% of excess over $66,850'; married 'Less than $56,500 5.80% of income / $56,500 but less than $133,750 $3,277 plus 6.75% of excess over $56,500 / $133,750 or more (1) $8,491 plus 7.15% of excess over $133,750'; 'Note (1): Income Tax Surcharge: For tax years beginning in 2027, the tax calculated above is increased by a surcharge of 2% on the portion of the taxpayer's annualized income greater than $1,030,400 for single taxpayers, or $1,545,600 for married taxpayers.' PFML: Maine Paid Leave, Employer FAQ (July 2026, https://www.maine.gov/paidleave/docs/2026/employers/faq/employerFAQenglish.pdf), Q4: 'For calendar years 2025-2027, the joint contribution rate for employers and employees is set at either 0.5 or 1 percent of wages based on the size of the employer. No more than 0.5 percent can come from the employee. Employers with 15 or more employees will contribute 1 percent of wages and may deduct up to half of the contribution from the employees' wages.'; 26 M.R.S. 850-F (https://legislature.maine.gov/statutes/26/title26sec850-F.html): 'Premiums are required up to the contribution and benefit base limit established annually by the federal Social Security Administration'. "
        + SS_BASE_2027_SOURCE
        + " SUI: 26 M.R.S. 1043(19) (https://legislature.maine.gov/statutes/26/title26sec1043.html): 'the term \"wages\" does not include remuneration that exceeds the first $12,000 that is paid in a calendar year to an individual by an employer'.",
        notes="Head of household uses the single schedule (there is no HOH table). The standard-deduction phase-out above $105,400 / $210,850 is not modelled (high earners are under-withheld by up to $983 / $2,170 a year). The 2% surcharge is the 9.15% bracket. The engine figures the rows exactly; the table's add-on amounts are rounded to whole dollars ($1,639 for 28,250 x 5.8% = $1,638.50). Employers with fewer than 15 employees pay 0.5% PFML in total and may deduct all of it from employees - no employer line for them.",
    )
)
_add(
    StateSpec(
        "NJ",
        "New Jersey",
        "brackets",
        D(46400),
        brackets=_br(
            [
                (0, 1.5),
                (20000, 2.0),
                (35000, 3.9),
                (40000, 6.1),
                (75000, 7.0),
                (500000, 9.9),
                (1000000, 11.8),
            ],
            [
                (0, 1.5),
                (20000, 2.0),
                (50000, 2.7),
                (70000, 3.9),
                (80000, 6.1),
                (150000, 7.0),
                (500000, 9.9),
                (1000000, 11.8),
            ],
            [
                (0, 1.5),
                (20000, 2.0),
                (50000, 2.7),
                (70000, 3.9),
                (80000, 6.1),
                (150000, 7.0),
                (500000, 9.9),
                (1000000, 11.8),
            ],
        ),
        exemption=D(1000),
        employee_items=(
            OtherItem(
                "NJ unemployment + workforce (employee)",
                D("0.00425"),
                D(46400),
                kind="ui",
            ),
            OtherItem("NJ disability insurance (employee)", D("0.0024"), D(177100)),
            OtherItem("NJ family leave insurance", D("0.0024"), D(177100)),
        ),
        year="2027",
        source="NJ Division of Taxation, Tables for Percentage Method of Withholding (Rate A-E), https://www.nj.gov/treasury/taxation/pdf/NJWithholdingRateTablesPercentageMethod.pdf - still in force for 2027: 'Applicable to Wages, Salaries, and Commissions Paid on and after October 1, 2020', with no end date and no calendar-year limit; the current NJ-WT (September 2025, https://www.nj.gov/treasury/taxation/pdf/current/njwt.pdf) p.24: 'For all other wage amounts, see the New Jersey Withholding Rate Tables.', 'Withhold at Rate A If Box 1 or 3 on Line 2 (Filing Status) is checked / Withhold at Rate B If Box 2, 4 or 5 is checked and Line 3 is blank'; the Division's New Legislation page (https://nj.gov/treasury/taxation/newlegislation.shtml, last updated 12/02/26) lists no law changing the rates, brackets, exemptions or withholding for 2027. 'ANNUAL PAYROLL PERIOD (Allowance $1,000)'; Rate A '$ 0 $ 20,000 1.5% $ 0' / '$ 20,000 $ 35,000 $ 300.00 + 2.0% $ 20,000' / '$ 35,000 $ 40,000 $ 600.00+ 3.9% $ 35,000' / '$ 40,000 $ 75,000 $ 795.00 + 6.1% $ 40,000' / '$ 75,000 $ 500,000 $ 2,930.00 + 7.0% $ 75,000' / '$ 500,000 $ 1,000,000 $ 32,680.00 + 9.9% $ 500,000' / '$ 1,000,000 over $ 82,180.00 + 11.8% $ 1,000,000'; Rate B '$ 0 $ 20,000 1.5%' / '$ 20,000 $ 50,000 $ 300.00 + 2.0%' / '$ 50,000 $ 70,000 $ 900.00 + 2.7%' / '$ 70,000 $ 80,000 $ 1,440.00 + 3.9%' / '$ 80,000 $ 150,000 $ 1,830.00 + 6.1%' / '$ 150,000 $ 500,000 $ 6,100.00 + 7.0%' / '$ 500,000 $ 1,000,000 $ 30,600.00 + 9.9%' / '$ 1,000,000 $ 80,100.00 + 11.8%'. NJDOL rate information (https://www.nj.gov/labor/ea/employer-services/rate-info/): 'Worker U.I. D.I. W.F./S.W.F. F.L.I 0.003825 0.0024 0.000425 0.0024 January 1, 2027 to December 31, 2027' (worker UI 0.3825% + WF/SWF 0.0425% = 0.425%); '2027 Taxable Wage Base (UI and WF/SWF - workers and employers, TDI - employers): $46,400'; '2027 Taxable Wage Base (TDI, FLI - workers only): $177,100'.",
        notes="Withholding uses the NJ-W4 Rate Tables, not the income-tax-return schedule: Rate A (single / married filing separately) and Rate B (married filing jointly, head of household, surviving spouse). Rate tables C, D and E, which an employee may elect on the NJ-W4 for two-income households, are not modelled.",
    )
)
_add(
    StateSpec(
        "OH",
        "Ohio",
        "brackets",
        D(9000),
        brackets=_br(
            [(0, 1.6), (26050, 2.99), (100000, 3.4)],
            [(0, 1.6), (26050, 2.99), (100000, 3.4)],
        ),
        exemption=D(650),
        year="2027",
        source="Ohio Department of Taxation, Employer Withholding Taxes - Percentage Method (Effective August 1, 2026), https://dam.assets.ohio.gov/image/upload/tax.ohio.gov/employer_withholding/2026%20Withholding%20Tables/WHT_PercentageMethod_2026.pdf - still in force for 2027: its header 'Employer Withholding Taxes - Percentage Method (Effective August 1, 2026)' gives no end date and no calendar-year limit, and no 2027 revision has been announced. Table 1 Weekly: 'Gross Wage Minus $12.50 for Each Exemption Claimed Equals Taxable Wage' ($650 a year); '> $0.00 to ≤ $500.96 $0.00 plus 1.600% of such amount'; '> $500.96 to ≤ $1,923.08 $8.02 plus 2.990% of excess over $500.96'; '> $1,923.08 $50.54 plus 3.400% of excess over $1,923.08' (annual breaks 52 x weekly: $26,050 and $100,000); Table 4 Monthly: 'Gross Wage Minus $54.17 for Each Exemption', '> $0.00 to ≤ $2,170.83 ... 1.600%', '> $2,170.83 to ≤ $8,333.33 ... 2.990%', '> $8,333.33 ... 3.400%'. Ohio Rev. Code 5747.02(A)(3)(c) (https://codes.ohio.gov/ohio-revised-code/section-5747.02): 'For taxable years beginning in 2026 and thereafter, $332.00 plus 2.75% of the amount in excess of $26,050.' (no rate change scheduled for 2027-01-01; (A)(5)'s indexing is made 'in August of each year'). SUI: ODJFS, 2027 Rates (https://dam.assets.ohio.gov/image/upload/jfs.ohio.gov/ouio/uctax/2027RateDetails.pdf): 'Rate Year 2027 Computation Period Ending 6/30/2026 Taxable Wage Base $9,000'.",
        notes="Ohio publishes weekly through monthly tables; the annual breaks are 52 × the weekly ones (within a dollar). 2.75% is only the supplemental-wage rate. ODJFS's 2027 rate table adds a 0.15% 'Technology & Customer Service Fee' to every rate class; the employer's own unemployment rate is entered for the company, so the fee is not carried here. Municipal income tax (RITA / CCA cities) and school district tax — use employee.local_tax_rate.",
    )
)
_add(
    StateSpec(
        "WV",
        "West Virginia",
        "brackets",
        D(9500),
        brackets=_br(
            [(0, 2.11), (7500, 2.81), (18750, 3.16), (30000, 4.22), (45000, 4.58)],
            [(0, 2.11), (7500, 2.81), (18750, 3.16), (30000, 4.22), (45000, 4.58)],
        ),
        exemption=D(2000),
        year="2027",
        source="WV Tax Division, Form WV IT-100.2A, Tables for Percentage Method of Withholding (footer 'March 2026'), https://tax.wv.gov/Documents/Withholding/it100.2a.pdf - still in force for 2027: no end date or year limit anywhere in the form, and the Division's Personal Income Tax Reduction page (https://tax.wv.gov/Individuals/Pages/PersonalIncomeTaxReductionBill.aspx/) says 'The withholding tax tables have been updated for the 2026 tax year.' and announces no 2027 change. TWO EARNER/TWO OR MORE JOBS, TABLE 5. ANNUAL Payroll Period: 'Gross Wage Minus $2,000.00 for Each Exemption Claimed Equals Taxable Wage'; '$ - $ 7,500 2.11%'; '$ 7,500 $ 18,750 $ 158.25 plus 2.81% ... $ 7,500'; '$ 18,750 $ 30,000 $ 474.38 plus 3.16% ... $ 18,750'; '$ 30,000 $ 45,000 $ 829.88 plus 4.22% ... $ 30,000'; '$ 45,000 $ 1,462.88 plus 4.58% ... $ 45,000'. W. Va. Code 11-21-4j (https://code.wvlegislature.gov/11-21-4j/): 'For taxable years beginning on and after January 1, 2026.' (no end year); W. Va. Code 11-21-16(a) (https://code.wvlegislature.gov/11-21-16/): 'With respect to any taxable year beginning on or after January 1, 1987, said exemption shall be $2,000.' SUI: W. Va. Code 21A-1A-28(b)(1) (https://code.wvlegislature.gov/21A-1A-28/): remuneration paid 'after remuneration equal to $9,500 is paid during a calendar year' is not wages; not indexed.",
        notes="The two-earner table is the default for every employee (IT-104). The optional one-earner table (same rates at $10,000 / $25,000 / $40,000 / $60,000), for a single, head-of-household or one-income married employee who checks the box on IT-104 line 5, is not modelled: such employees are over-withheld by up to $156 a year.",
    )
)
_add(
    StateSpec(
        "WI",
        "Wisconsin",
        "brackets",
        D(14000),
        brackets=_br(
            [(0, 3.54), (12760, 4.65), (25520, 5.30), (280950, 7.65)],
            [(0, 3.54), (12760, 4.65), (25520, 5.30), (280950, 7.65)],
        ),
        std_deduction=_sd("2835.60", "4606.40", "2835.60"),
        exemption=D(400),
        year="2027",
        source="Wisconsin DOR, Publication W-166, Withholding Tax Guide (1/26), https://www.revenue.wi.gov/DOR%20Publications/pb166.pdf - still in force for 2027: cover 'Withholding Tax Guide Effective for Withholding Periods Beginning on or After January 1, 2022', no end date; DOR Withholding Tax Update 2026-1 (October 2026, https://www.revenue.wi.gov/WithholdingTaxUpdate/26-1.pdf): 'As of the date of this publication, there are no plans to change the withholding tax rates. Current withholding tax rates are available in Wisconsin Publication W-166, Withholding Tax Guide Effective for Withholding Periods Beginning on or After January 1, 2022.' Alternate Method, p.26: 'For single persons: — If annual gross earnings are less than $17,780, deduction amount = $6,702. — If annual gross earnings are $73,630 or more, deduction amount = $0. — If annual gross earnings are at least $17,780 but less than $73,630, deduction amount is obtained by subtracting from $6,702, 12% of annual gross earnings in excess of $17,780'; 'For married persons: — If annual gross earnings are less than $25,727, deduction amount = $9,461. — If annual gross earnings are $73,032 or more, deduction amount = $0. — If annual gross earnings are at least $25,727 but less than $73,032, deduction amount is obtained by subtracting from $9,461, 20% of annual gross earnings in excess of $25,727'; '(c) Multiply the number of exemptions claimed by $400'; 'Not over $12,760 3.54% of this amount; Over $12,760 but not over $25,520 $451.70 + 4.65% of excess over $12,760; Over $25,520 but not over $280,950 $1,045.04 + 5.30% of excess over $25,520; Over $280,950 $14,582.83 + 7.65% of excess over $280,950'. SUI: Wis. Stat. 108.02(21)(b) (https://docs.legis.wisconsin.gov/statutes/statutes/108/02/21): 'for calendar years after 2012 includes only the first $14,000 of such wages'.",
        notes="SIMPLIFIED: W-166's deduction depends on wages — single $6,702 below $17,780 in annual wages, less 12% of wages over $17,780, $0 from $73,630; married $9,461 below $25,727, less 20% of wages over $25,727, $0 from $73,032. The engine uses the deduction at $50,000 of annual wages ($2,835.60 single / $4,606.40 married), so it is exact there and off by 12% (single) or 20% (married) of the distance from $50,000 × the marginal rate elsewhere: $10,000 away = about $64 a year single / $106 married, and employees at or above $73,630 / $73,032 are under-withheld by $150 / $244 a year. Head of household uses the single figures.",
    )
)

# --- Kansas, read 2026-12-18 ---------------------------------------------------
# Kansas publishes no table per calendar year: KW-100's tables are "for wages
# paid on or after July 1, 2024" and stay in force until the Department of
# Revenue revises them. The guide on the Department's site on 2026-12-18 is
# still Rev. 10-24, and Notice 26-11 says the rates do not change for tax
# year 2027. The 2027 wage base is on the Department of Labor's employer
# rates table (#1590).
_add(
    StateSpec(
        "KS",
        "Kansas",
        "brackets",
        D(15700),
        brackets=_br([(0, 5.2), (23000, 5.58)], [(0, 5.2), (46000, 5.58)]),
        std_deduction=_sd(3605, 8240, 3605),
        base_exemption=_sd(9160, 18320, 11480),
        exemption=D(2320),
        year="2027",
        source="Kansas Department of Revenue, Withholding Tax Guide KW-100 (Rev. 10-24), https://www.ksrevenue.gov/pdf/kw100.pdf - still in force for 2027: its cover reads 'NEW WITHHOLDING TAX RATES for wages paid on or after July 1, 2024', it carries no end date and no year limit, and Notice 26-11 (October 15, 2026), https://www.ksrevenue.gov/taxnotices/notice26-11.pdf: 'the Secretary of Revenue will not calculate and publish new income tax rates, and there will be no rate reduction for tax year 2027.' Withholding Allowance Amount: 'The personal exemption amount is $9,160'; married with a spouse without income '$18,320 (equivalent to two exemptions of $9,160)'; 'Individuals filing as Head of Household may claim an additional withholding allowance in the amount of $2,320. There is also an additional $2,320 personal exemption per dependent.' Table 7 - Annual Payroll Period: (a) SINGLE person (including Head of Household) '$0 $3,605 $0', '$3,605 $26,605 5.2% of excess over $3,605', '$26,605 $1,196.00 plus 5.58% of excess over $26,605'; (b) MARRIED person '$0 $8,240 $0', '$8,240 $54,240 5.2% of excess over $8,240', '$54,240 $2,392.00 plus 5.58% of excess over $54,240'. SUI: Kansas Department of Labor, Employer Services, Employer Tax Rates, Rated Contributing Employers (https://www.dol.ks.gov/employers/employer-services), read 2026-12-18: 'Rate Year 2027 ... Taxable Wage Base $15,700' (2026: $15,100).",
        notes="base_exemption grants the personal exemption automatically ($9,160; $18,320 married; $11,480 head of household = $9,160 + the $2,320 HOH allowance); employee.state_allowances are dependents at $2,320 each. The figures are annualized, so a period's amount can differ by a cent from KW-100's per-period tables, which round the allowance and the table's steps to the period. When the Department of Revenue revises KW-100, this entry needs the new edition.",
    )
)

# --- Fourth batch (#1392), read 2026-12-21 ------------------------------------
# Illinois, North Carolina and Montana: each revenue department's 2027
# withholding publication, with the 2027 unemployment wage base that was a
# VERIFIED_2027 row (read again on 2026-12-21 on the same page).
_add(
    StateSpec(
        "IL",
        "Illinois",
        "flat",
        D(14592),
        flat_rate=D("0.0495"),
        exemption=D(3025),
        year="2027",
        source="Illinois Department of Revenue, 2027 Booklet IL-700-T, Illinois Withholding Tax Tables (R-12/26), 'Effective January 1, 2027', https://tax.illinois.gov/content/dam/soi/en/web/tax/forms/withholding/documents/currentyear/il-700-t.pdf: 'The income tax rate is 4.95 percent and the exemption allowance is $3,025.'; Automated payroll method: 'Tax withheld = .0495 x ( Wages - ((Line 1 allowances x $3,025) + (Line 2 allowances x $1,000)) / number of pay periods in a year)'; its example 'You withhold $31.94 from her pay.' SUI: 820 ILCS 405/235, as printed in IDES's Illinois Unemployment Insurance Law Handbook (09/2025, which says it is not the official text), https://ides.illinois.gov/content/dam/soi/en/web/ides/ides_forms_and_publications/ui-law-handbook/il-ui-act.pdf: 'With respect to the calendar year 2027, and each calendar year thereafter, the term \"wages\" shall include only the remuneration paid to an individual by an employer during that period with respect to employment which does not exceed $14,592.'",
        notes="Allowances = IL-W-4 line 1 count x $3,025 (line 2 additional allowances are $1,000 each - add them as allowances at the reduced value or use extra withholding).",
    )
)
_add(
    StateSpec(
        "NC",
        "North Carolina",
        "flat",
        D(35600),
        flat_rate=D("0.0359"),
        std_deduction=_sd(12750, 12750, 19125),
        exemption=D(2500),
        year="2027",
        source="NC-30, 2027 Income Tax Withholding Tables and Instructions for Employers (Web 12-26), https://www.ncdor.gov/income-tax-withholding-tables-and-instructions-employers/open: 'As a result of Session Law 2026-41, the individual income tax rate for tax year 2027 will be 3.49%.'; Annualized Method p.19, 'The withholding calculations are based on the individual income tax rate of 3.49% plus 0.1%. This results in a withholding tax rate of 3.59%.'; 'Single Person, Married Person, or Surviving Spouse' '4. N.C. standard deduction $12,750.00'; 'Head of Household' '4. N.C. standard deduction $19,125.00'; '5. Multiply the number of allowances by $2,500.00'; '8. Annualized tax. Multiply Line 7 by .0359'. SUI: NC DES, Tax Rate Information (https://www.des.nc.gov/employers/tax-rate-information): 'Taxable Wage Base for 2027 $35,600'.",
        notes="The withholding rate is 0.1 point above the 3.49% income tax rate by design (NC-30). Married uses the single deduction, not double. NC-30 rounds the withholding to whole dollars; the engine does not.",
    )
)
_add(
    StateSpec(
        "MT",
        "Montana",
        "brackets",
        D(49600),
        brackets=_br(
            [(0, 4.7), (65000, 5.4)],
            [(0, 4.7), (130000, 5.4)],
            [(0, 4.7), (97500, 5.4)],
        ),
        std_deduction=_sd(16600, 33200, 24925),
        year="2027",
        source="Montana Department of Revenue, 2027 Montana Employer and Information Agent Guide with Montana Withholding Tax Tables (V5 November 2026; listed as '2027 Guide, For use beginning January 1, 2027' on https://revenue.mt.gov/publications/montana-employer-and-information-agent-guide), https://revenuefiles.mt.gov/files/Forms/Montana_Employer_and_Information_Agent_Guide_2027.pdf, Montana Withholding Tax Formula 'W = A + ( B x ( G - C ))', Annual Payroll Period: single, MFS or MFJ with both spouses working (MW-4 line 1a or line 2) '$0 $16,600 $0 plus 0.00%', '$16,600 $81,600 $0 plus 4.7% of the net taxable earnings over $16,600', '$81,600 $3,055 plus 5.40% of the net taxable earnings over $81,600'; married filing jointly (line 1b) '$0 $33,200', '$33,200 $163,200 $0 plus 4.7%', '$163,200 $6,110 plus 5.40%'; head of household (line 1c) '$0 $24,925', '$24,925 $122,425 $0 plus 4.7%', '$122,425 $4,583 plus 5.40%'. SUI: Montana Unemployment Insurance Division, Employers (https://uid.dli.mt.gov/employers/): 'The taxable wage base for 2027 is $49,600, which is 80% of the 2025 average annual wage of $61,987 rounded to the nearest $100.'",
        notes="No allowances since the 2024 Form MW-4; the zero bracket is carried as std_deduction. Married = MW-4 box 1b (one earner); a married employee whose spouse also works marks 1a and uses the single column. The guide rounds the withholding up to whole dollars and prints head of household's $4,583 for 97,500 x 4.7% = $4,582.50; the engine does not round.",
    )
)

# --- Fifth batch (#1392), read 2026-12-24 ---------------------------------------
_add(
    StateSpec(
        "MN",
        "Minnesota",
        "brackets",
        D(46000),
        brackets=_br(
            [(0, 5.35), (34390, 6.8), (112980, 7.85), (209740, 9.85)],
            [(0, 5.35), (50280, 6.8), (199750, 7.85), (348890, 9.85)],
        ),
        std_deduction=_sd(4800, 15100, 4800),
        exemption=D(5500),
        employee_items=(OtherItem("MN Paid Leave (employee)", D("0.0044"), D(192300)),),
        employer_items=(OtherItem("MN Paid Leave (employer)", D("0.0044"), D(192300)),),
        year="2027",
        source="2027 Minnesota Income Tax Withholding Instruction Booklet and Tax Tables, Computer Formula p.34 (the cover: 'Start using this booklet Jan. 1, 2027'), https://www.revenue.state.mn.us/sites/default/files/2026-12/wh-inst-27.pdf: Step 3 'Multiply the number of the employee's withholding allowances by $5,500'; Chart for Step 5, single: more than 4,800 but not more than 39,190, 5.35%; to 117,780, 6.80% (add 1,839.87); to 214,540, 7.85% (add 7,183.99); more than 214,540, 9.85% (add 14,779.65); married: more than 15,100 but not more than 65,380, 5.35%; to 214,850, 6.80% (add 2,689.98); to 363,990, 7.85% (add 12,853.94); more than 363,990, 9.85% (add 24,561.43). Paid Leave: DEED release (https://mn.gov/deed/newscenter/press-releases/?id=1045-762239): 'the premium rate for Minnesota Paid Leave will remain steady at 0.88% of covered wages in Minnesota for 2027' and 'By law, employers can continue to collect up to 0.44% from employees in 2027'; wages to the Social Security limit (Minn. Stat. 268B.14). "
        + SS_BASE_2027_SOURCE
        + " SUI: Minnesota Unemployment Insurance, Overview of 2027 UI tax rates (https://ui.mn.gov/employers/employer-account/news-updates/overview-tax-rates.jsp): 'The Taxable wage base for 2027 is $46,000.'",
        notes="The zero bracket ($4,800 single / $15,100 married) is carried as std_deduction. Form W-4MN has single and married only: head of household uses the single chart. Small employers (30 or fewer employees, average wage at or below 150% of the state average) pay 0.66% in total - the employer share drops to 0.22%, the employee share stays 0.44%.",
    )
)
_add(
    StateSpec(
        "VT",
        "Vermont",
        "brackets",
        D(16100),
        brackets=_br(
            [(0, 0), (4050, 3.35), (56450, 6.6), (130950, 7.6), (268750, 8.75)],
            [(0, 0), (12188, 3.35), (99638, 6.6), (223638, 7.6), (334438, 8.75)],
        ),
        exemption=D(5600),
        employer_items=(
            OtherItem("VT Child Care Contribution (employer)", D("0.0044"), None),
        ),
        year="2027",
        source="Vermont GB-1210-2027, 2027 Income Tax Withholding Instructions, Tables, and Charts ('Effective January 1, 2027 – Expires December 31, 2027'), https://tax.vermont.gov/sites/tax/files/documents/GB-1210-2027.pdf, Annual Payrolls table p.9: 'one withholding allowance equals $5600.00'; single 0 to $4,050, 3.35% to $56,450, $1,755.40 + 6.60% to $130,950, $6,672.40 + 7.60% to $268,750, $17,145.20 + 8.75% above; married 0 to $12,188, 3.35% to $99,638, $2,929.58 + 6.60% to $223,638, $11,113.58 + 7.60% to $334,438, $19,534.38 + 8.75% above; Child Care Contribution p.4: 'Employers must pay a 0.44% payroll tax, the Child Care Contribution (CCC)'. SUI: Vermont Department of Labor press release, 'Vermont Department of Labor Announces Unemployment Insurance Taxable Wage Base for 2027', November 9, 2026 (labor.vermont.gov): 'Effective January 1, 2027, the Taxable Wage base will increase from its current level of $15,400 to $16,100'.",
        notes="GB-1210 has single and married tables only; head of household uses single, and civil union partners use married. The annual table is the one used, for every pay period; the guide's own per-period tables round each period's amounts, so they can differ from it by a few cents. The Child Care Contribution is an employer tax on all wages subject to Vermont withholding (no cap); an employer may deduct up to a quarter of it (0.11%) from the employee — that optional employee share is not modelled.",
    )
)
_add(
    StateSpec(
        "VA",
        "Virginia",
        "brackets",
        D(8000),
        brackets=_br(
            [(0, 2), (3000, 3), (5000, 5), (17000, 5.75)],
            [(0, 2), (3000, 3), (5000, 5), (17000, 5.75)],
        ),
        std_deduction=_sd(9200, 9200, 9200),
        exemption=D(930),
        year="2027",
        source="Virginia Tax, Withholding Table for Wages Paid January 1, 2027, to December 31, 2027 (listed as 'Use for tax periods January 2027 and later' on tax.virginia.gov/forms), https://www.tax.virginia.gov/sites/default/files/taxforms/withholding/any/employer-withholding-tables-january-2027-and-later-any.pdf, Formula for Computing Tax to be Withheld, 'Effective for wages paid after January 1, 2027, but before January 1, 2028': '(G)P - [$9,200 + (E1 X $930) + (E2 X 800)] = T'; not over $3,000, 2% of T; to $5,000, $60 + 3%; to $17,000, $120 + 5%; over $17,000, $720 + 5.75%; 'The tables apply to the increases in the standard deduction for taxable year 2027 only ($9,200 for single filers and $18,400 for married filers filing jointly)'. SUI: Va. Code 60.2-229(B)(1) (https://law.lis.virginia.gov/vacode/title60.2/chapter2/section60.2-229/): wages for taxes exclude what 'is greater than $8,000 and is payable during any calendar year'.",
        notes="The withholding formula deducts one $9,200 amount for every employee regardless of filing status (the $18,400 married figure is the income-tax-return deduction). E2 (age 65 and over / blind, $800 each) is not modelled — add those as allowances at $930 or use extra withholding. The formula is for 2027 only: Virginia Tax says new tables for 2028 and 2029 come in the fall of 2027. Its example rounds the year's tax to whole dollars before dividing by the pay periods; the engine does not round.",
    )
)

# --- Published 2027 figures for states whose 2027 tables are not complete ----
# {code: {figure: (value, source URL, the words that state it)}}. Read
# 2026-12-08 (the AZ, GA, LA, MA and ND rows and MD's wage base
# 2026-12-17) on the
# state's own page, statute or agency release; where the
# printed copy carries no address, the source is the agency, title and date
# as printed. A figure
# here must also be listed in published_2027.py: what it replaces in the 2026
# table on a 2027 run, or why it is recorded only.
VERIFIED_2027: dict[str, dict[str, tuple]] = {
    # Statute text, not an agency notice (the Department of Labor's page still
    # gives 2026 only). Clause (vi), the open-ended trust-fund-balance
    # schedule "After December 31, 2013", is still in the section; the later,
    # dated clauses (vii)-(ix) are the ones the Department applied for 2025
    # ($12,500) and 2026 ($14,500).
    "DE": {
        "suta_wage_base": (
            D(16500),
            "https://delcode.delaware.gov/title19/c033/sc01/index.html",
            "19 Del. C. 3302(28)(A)(ix): After December 31, 2026, that part of the remuneration which, after remuneration equal to $16,500 ...",
        ),
    },
    # The release (2026-12-21) and the Department's one-page 2027 UI and TDI
    # Quick Reference ("Effective January 1, 2027") give the same figures.
    "RI": {
        "suta_wage_base": (
            D(32000),
            "https://dlt.ri.gov/press-releases/2027-tax-rates-unemployment-insurance-and-temporary-disability-insurance",
            "The 2027 UI Taxable Wage Base for most employers will be $32,000, an increase of $1,200 or 3.9 percent, from the 2026 taxable wage base of $30,800.",
        ),
        "suta_wage_base_highest_rate": (
            D(33500),
            "https://dlt.ri.gov/press-releases/2027-tax-rates-unemployment-insurance-and-temporary-disability-insurance",
            "For employers at the highest tax rate, the UI taxable wage base is set $1,500 higher and will be $33,500 in 2027.",
        ),
        "tdi_rate": (
            D("0.012"),
            "https://dlt.ri.gov/press-releases/2027-tax-rates-unemployment-insurance-and-temporary-disability-insurance",
            "The TDI contribution rate will be set at 1.2 percent for calendar year 2027, up from 1.1 percent in 2026.",
        ),
        "tdi_wage_base": (
            D(100000),
            "https://dlt.ri.gov/press-releases/2027-tax-rates-unemployment-insurance-and-temporary-disability-insurance",
            "The 2027 TDI Taxable Wage Base for Rhode Island employees will be $100,000, unchanged from 2026.",
        ),
    },
    "MD": {
        "famli_rate": (
            D("0.009"),
            "https://paidleave.maryland.gov/employers/make-contributions/",
            "MD Labor set the initial contribution rate at 0.9% of wages up to the Social Security wage cap.",
        ),
        # Read 2026-12-23 on the same page: "This rate will apply to wages
        # paid from January 1, 2027 through December 31, 2027." and "Starting
        # January 2027, you will collect employee contributions through
        # payroll deductions". Employers with fewer than 15 total employees
        # remit the employee share only.
        "famli_employee_rate": (
            D("0.0045"),
            "https://paidleave.maryland.gov/employers/make-contributions/",
            "The contribution amount is split equally between employers and employees (0.45% each).",
        ),
        "famli_employer_rate": (
            D("0.0045"),
            "https://paidleave.maryland.gov/employers/make-contributions/",
            "The contribution amount is split equally between employers and employees (0.45% each).",
        ),
        "suta_wage_base": (
            D(8500),
            "https://labor.maryland.gov/employment/uitax.shtml",
            "For Maryland unemployment insurance purposes, taxable wages are defined as the first $8,500 earned by each employee in a calendar year.",
        ),
    },
    "MS": {
        "rate_over_10000": (
            D("0.0375"),
            "https://billstatus.ls.state.ms.us/documents/2025/pdf/HB/0001-0099/HB0001SG.pdf",
            "For calendar year 2027, on such taxable income, the rate shall be three and three-quarters percent (3.75%)",
        ),
    },
    "HI": {
        "tdi_weekly_wage_base": (
            D("1564.18"),
            "https://labor.hawaii.gov/dcd/files/2026/12/2027-Maximum-Weekly-Wage-Base-Weekly-Benefit-Amount.pdf",
            "Temporary Disability Insurance Maximum Weekly Wage Base $1,564.18",
        ),
        # Read 2026-12-23: the table's "Calendar Year" column for 2027
        # ($64,500 under 2026, as the 2026 table holds).
        "suta_wage_base": (
            D(67200),
            "https://labor.hawaii.gov/ui/tax-rate-schedule-and-weekly-benefit-amount/",
            "Tax Rate Schedule and Weekly Benefit Amount, Calendar Year 2027: Taxable Wage Base (per employee) $67,200",
        ),
    },
    "GA": {
        "suta_wage_base": (
            D(9500),
            "https://dol.georgia.gov/node/2291",
            "Effective January 1, 2013, the taxable wage base in Georgia is $9,500 in accordance with 2012 GA House Bill 347.",
        ),
    },
    "LA": {
        "flat_rate": (
            D("0.03"),
            "https://legis.la.gov/legis/LawPrint.aspx?d=101946",
            "La. R.S. 47:32(A): The tax to be assessed, levied, collected, and paid upon the taxable income of an individual shall be computed at the rate of three percent on net income.",
        ),
        "suta_wage_base": (
            D(7000),
            "https://www.laworks.net/UnemploymentInsurance/UI_LAInsuranceTaxRates.asp",
            "The 2027 wage base is $7,000.",
        ),
    },
    "MA": {
        "suta_wage_base": (
            D(15000),
            "https://malegislature.gov/laws/generallaws/parti/titlexxi/chapter151a/section14",
            "M.G.L. c.151A, 14(a)(4): ''Unemployment insurance taxable wage base'', with respect to calendar years beginning on or after January 1, 2015, the term ''unemployment insurance taxable wage base'' shall mean ''$15,000''.",
        ),
    },
    "ND": {
        "suta_wage_base": (
            D(47800),
            "https://www.jobsnd.com/sites/default/files/documents/jsnd-documents/UI/V3A_2027%20Experience%20Rate%20Schedule.pdf",
            "2027 Taxable Wage Base is $47,800 (This amount is set annually and is 70% of a statewide average wage)",
        ),
    },
    # Read 2026-12-31 on the Department's page as printed that day; the copy
    # carries no address.
    "NM": {
        "suta_wage_base": (
            D(36000),
            "New Mexico Department of Workforce Solutions, Unemployment Insurance Tax Information (Unemployment for a Business), Taxable Wage Base, as printed 2026-12-31",
            "The taxable wage base for wages paid during calendar year 2027 is $36,000.00",
        ),
    },
}

# --- What each state without 2027 tables still waits for ----------------------
# As read on 2026-12-21; on 2026-12-23 Oregon's 2027 formulas were found
# published (it left this list), Hawaii's, Maryland's, Minnesota's and Rhode
# Island's sentences were brought up to date, and Arkansas, Delaware, Georgia
# and North Dakota were read again with nothing new. On 2026-12-24 Minnesota
# (its unemployment wage base), Vermont (GB-1210-2027, posted 2026-12-23) and
# Virginia (its 2027 tables package) were found published in full and left
# this list; Arkansas, Delaware, Georgia, Louisiana, Maryland, North Dakota
# and Tennessee were read again with nothing new. On 2026-12-31 New Mexico's
# 2027 unemployment wage base was read and recorded; the others were not read
# again that day. A state here refuses a 2027 pay date by default with
# state_tables_refusal's sentence until its StateSpec is complete; the person
# can tick to figure it with its 2026 tables and the figures recorded above
# (published_2027.py). docs/state-withholding.md lists
# these (scripts/gen_state_withholding_doc.py).
WAITING_AS_OF = "2026-12-24"
WAITING_2027: dict[str, str] = {
    "AR": "The Department of Finance and Administration's withholding formula on its site is still 'Tax Year 2026' (effective 01/01/2026); no 2027 formula or 2027 unemployment wage base has been published.",
    "DE": "The 2027 unemployment wage base ($16,500, 19 Del. C. 3302) is recorded. Delaware Paid Leave's 2027 contribution rate has not been published (the Department of Labor's page names only the actuarial study of the current rates).",
    "GA": "The 2027 unemployment wage base ($9,500) is recorded. The Department of Revenue's newest Employer's Tax Guide is the 2026 edition (revised September 2026); the 2027 rate and guide have not been published.",
    "HI": "The 2027 TDI weekly wage base ($1,564.18) and unemployment wage base ($67,200) are recorded. Hawaii's 2027 withholding tables are only proposed administrative rules so far (Booklet A is Rev. 2025).",
    "LA": "Louisiana's 3% rate and the 2027 unemployment wage base ($7,000) are recorded. The withholding standard deduction is indexed each year and the 2027 tables (R-1306 or a 2027 bulletin) have not been published.",
    "MA": "The 2027 unemployment wage base ($15,000, M.G.L. c. 151A s. 14) is recorded. The 2027 Circular M is published only as a draft marked subject to change, and the 2027 PFML rates could not be read (mass.gov refuses automated readers).",
    "MD": "The 2027 unemployment wage base ($8,500) and FAMLI, new in 2027 (0.9% of wages up to the Social Security wage base, half from the employee and half from the employer), are recorded. The Comptroller has not published a 2027 Employer Withholding Guide.",
    "MS": "The 2027 rate over $10,000 (3.75%, H.B. 1 of 2025) is recorded. The 2027 unemployment wage base has not been read on an agency page dated for 2027, and the Department of Revenue has not published 2027 withholding tables (Pub 89-700 is the 2026 edition).",
    "ND": "The 2027 unemployment wage base ($47,800) is recorded. The Office of State Tax Commissioner has not published 2027 Withholding Rates & Instructions (its page links the 2026 booklet).",
    "NM": "The 2027 unemployment wage base ($36,000) is recorded. The 2027 FYI-104 could not be read on the Taxation and Revenue Department's site.",
    "RI": "The 2027 unemployment wage base ($32,000; $33,500 for employers at the highest tax rate) and TDI (1.2% of the first $100,000) are recorded. The Division of Taxation has not published a 2027 Withholding Tax Booklet that could be read (tax.ri.gov refuses automated readers).",
    "TN": "Tennessee taxes no wages, but its unemployment wage base varies with the trust fund, and the Department of Labor's table lists 2026 ($7,000) as its newest year.",
}

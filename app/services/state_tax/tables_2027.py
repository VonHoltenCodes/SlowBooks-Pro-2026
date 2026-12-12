# ============================================================================
# 2027 state tables (#835) — only what each state has published.
# ----------------------------------------------------------------------------
# A run dated 2027 is figured for a state only when that state's 2027 tables
# are here in full; every other state refuses 2027 with a sentence
# (state_tax.state_tables_refusal). Nothing is carried forward from 2026 and
# nothing is estimated: a 2027 StateSpec is written out field by field, every
# figure from the state's own 2027 publication, statute or agency page, read
# 2026-12-08 and cited with the words that state it.
#
# California and Washington have dedicated engines; their 2027 figures are
# CA_YEARS[2027] (ca.py) and WA_YEARS[2027] (wa.py) with WA_LNI_RATES_2027
# (app/seed/wa_lni_rates.py).
#
# VERIFIED_2027 holds 2027 figures already published for states whose 2027
# tables are not complete yet (most often the unemployment wage base, which
# the labor departments announce before the revenue departments publish
# withholding tables). They figure nothing until the state's StateSpec is
# complete and moves into STATES_2027.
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
_add(
    StateSpec(
        "PA",
        "Pennsylvania",
        "flat",
        D(10000),
        flat_rate=D("0.0307"),
        employee_items=(
            OtherItem("PA employee unemployment contribution", D("0.0007"), None),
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

# --- Published 2027 figures for states whose 2027 tables are not complete ----
# {code: {figure: (value, source URL, the words that state it)}}. Read
# 2026-12-08 on the state's own page, statute or agency release; where the
# printed copy carries no address, the source is the agency, title and date
# as printed. A figure
# here figures nothing until its state's StateSpec is complete.
VERIFIED_2027: dict[str, dict[str, tuple]] = {
    "CT": {
        "suta_wage_base": (
            D(27900),
            "https://portal.ct.gov/dol/divisions/unemployment-insurance-tax/important-information-regarding-unemployment-insurance-tax-and-benefits-for-2027",
            "The taxable wage base (TWB) increases from $27,000 to $27,900.",
        ),
        "paid_leave_rate": (
            D("0.005"),
            "https://www.ctpaidleave.org/how-ct-paid-leave-works/contributions",
            "The CT Paid Leave Board of Directors has voted to maintain the contribution rate at 0.5% for 2027.",
        ),
    },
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
    # IDES's printed copy of the Act (09/2025), which says it is not the
    # official text; ilga.gov did not serve the official section on the day.
    "IL": {
        "suta_wage_base": (
            D(14592),
            "https://ides.illinois.gov/content/dam/soi/en/web/ides/ides_forms_and_publications/ui-law-handbook/il-ui-act.pdf",
            "820 ILCS 405/235 (IDES copy, 09/2025): With respect to the calendar year 2027, and each calendar year thereafter, the term 'wages' shall include only the remuneration ... which does not exceed $14,592.",
        ),
    },
    "IN": {
        "flat_rate": (
            D("0.029"),
            "https://www.in.gov/dor/resources/tax-rates-and-reports/rates-fees-and-penalties/",
            "The Indiana Individual adjusted gross income tax rate for 2026 is 2.95% and will adjust in 2027 to 2.90%.",
        ),
    },
    # The Department's press release printed without its address.
    "VT": {
        "suta_wage_base": (
            D(16100),
            "Vermont Department of Labor press release, 'Vermont Department of Labor Announces Unemployment Insurance Taxable Wage Base for 2027', November 9, 2026 (labor.vermont.gov)",
            "Effective January 1, 2027, the Taxable Wage base will increase from its current level of $15,400 to $16,100",
        ),
    },
    "MT": {
        "suta_wage_base": (
            D(49600),
            "https://uid.dli.mt.gov/employers/",
            "The taxable wage base for 2027 is $49,600, which is 80% of the 2025 average annual wage of $61,987",
        ),
    },
    "NJ": {
        "suta_wage_base": (
            D(46400),
            "https://www.nj.gov/labor/ea/employer-services/rate-info/",
            "2027 Taxable Wage Base (UI and WF/SWF - workers and employers, TDI - employers): $46,400",
        ),
        "worker_ui_wf_swf_rate": (
            D("0.00425"),
            "https://www.nj.gov/labor/ea/employer-services/rate-info/",
            "Worker U.I. D.I. W.F./S.W.F. F.L.I 0.003825 0.0024 0.000425 0.0024 January 1, 2027 to December 31, 2027",
        ),
        "worker_tdi_rate": (
            D("0.0024"),
            "https://www.nj.gov/labor/ea/employer-services/rate-info/",
            "Worker U.I. D.I. W.F./S.W.F. F.L.I 0.003825 0.0024 0.000425 0.0024 January 1, 2027 to December 31, 2027",
        ),
        "fli_rate": (
            D("0.0024"),
            "https://www.nj.gov/labor/ea/employer-services/rate-info/",
            "Worker U.I. D.I. W.F./S.W.F. F.L.I 0.003825 0.0024 0.000425 0.0024 January 1, 2027 to December 31, 2027",
        ),
        "tdi_fli_wage_base": (
            D(177100),
            "https://www.nj.gov/labor/ea/employer-services/rate-info/",
            "2027 Taxable Wage Base (TDI, FLI - workers only): $177,100",
        ),
    },
    "NY": {
        "suta_wage_base": (
            D(18600),
            "https://dol.ny.gov/bizserve/ui/prg/rate/wbarchive",
            "2027 - $18,600",
        ),
        "pfl_rate": (
            D("0.00452"),
            "https://paidfamilyleave.ny.gov/2027",
            "For 2027, employees will contribute 0.452% of their gross wages per pay period, with a maximum annual contribution of $451.81",
        ),
        "pfl_annual_max": (
            D("451.81"),
            "https://paidfamilyleave.ny.gov/2027",
            "For 2027, employees will contribute 0.452% of their gross wages per pay period, with a maximum annual contribution of $451.81",
        ),
    },
    "NC": {
        "suta_wage_base": (
            D(35600),
            "https://www.des.nc.gov/employers/tax-rate-information",
            "Taxable Wage Base for 2027 | $35,600 | Section 96-9.3 |",
        ),
    },
    "OR": {
        "suta_wage_base": (
            D(58600),
            "https://www.oregon.gov/employ/businesses/pages/current-tax-rate.aspx",
            "The UI taxable wage base for 2027 is $58,600 per employee.",
        ),
        "paid_leave_rate": (
            D("0.01"),
            "https://www.oregon.gov/employ/businesses/pages/current-tax-rate.aspx",
            "The 2027 Paid Leave contribution rate is 1% of subject wages up to $192,300",
        ),
        "paid_leave_wage_cap": (
            D(192300),
            "https://www.oregon.gov/employ/businesses/pages/current-tax-rate.aspx",
            "The 2027 Paid Leave contribution rate is 1% of subject wages up to $192,300",
        ),
    },
    "UT": {
        "suta_wage_base": (
            D(52700),
            "https://jobs.utah.gov/ui/employer/Public/Questions/TaxRates.aspx",
            "During 2027, the taxable wage base is $52,700.00.",
        ),
    },
    "MD": {
        "famli_rate": (
            D("0.009"),
            "https://paidleave.maryland.gov/employers/make-contributions/",
            "MD Labor set the initial contribution rate at 0.9% of wages up to the Social Security wage cap.",
        ),
    },
    "MS": {
        "rate_over_10000": (
            D("0.0375"),
            "https://billstatus.ls.state.ms.us/documents/2025/pdf/HB/0001-0099/HB0001SG.pdf",
            "For calendar year 2027, on such taxable income, the rate shall be three and three-quarters percent (3.75%)",
        ),
    },
    "MN": {
        "paid_leave_rate": (
            D("0.0088"),
            "https://mn.gov/deed/newscenter/press-releases/?id=1045-762239",
            "the premium rate for Minnesota Paid Leave will remain steady at 0.88% of covered wages in Minnesota for 2027",
        ),
    },
    "HI": {
        "tdi_weekly_wage_base": (
            D("1564.18"),
            "https://labor.hawaii.gov/dcd/files/2026/12/2027-Maximum-Weekly-Wage-Base-Weekly-Benefit-Amount.pdf",
            "Temporary Disability Insurance Maximum Weekly Wage Base $1,564.18",
        ),
    },
}

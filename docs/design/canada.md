# Canadian support — design notes

Status: IN PROGRESS since 2026-12-30, on the `canada` branch. Tracked in #1954.
These notes were written on 2026-09-03 and parked that day; the plan below is
the same one, with the way it is built and the order of work added. Nothing
here is in a release yet, and nothing here is committed product behavior
until it ships.

## How it is built

- Inside SlowBooks Pro: one codebase and one update path, not a fork.
- On the `canada` branch of this repository. After each release the branch is
  brought up to date with `release-candidate`, so Canadian work never drifts
  from the product.
- A pull request for Canada-only work targets `canada`. The tax-code engine
  (piece 1 below) is a general feature that US books gain from, so it targets
  `release-candidate` like any other feature.
- It ships first in a release candidate, after the release gate on Windows,
  macOS and Linux. There is no date.

## The requirement

Seamless: a Canadian company must feel exactly like a US one does today. One
codebase, no forks, no per-dollar branching. Country is chosen once, at company
creation, and locked.

## Where Canada actually differs (the four seams)

1. **Tax on a line.** Today a document carries one tax rate and one payable
   account. Canada needs a **tax code with components** — GST + PST, HST alone,
   GST + QST — each to its own account, and tax paid on purchases is
   **recoverable** (input tax credits), so the return nets collected against
   paid. This ripples through every tax-bearing form and PDF (invoice, bill,
   expense, sales receipt, credit memo, PO). It is also a straight improvement
   for US users (state + county + city rates), so **build it first as a general
   feature** and lap it on US books before Canada leans on it.
2. **Payroll calculation.** CPP (basic exemption, YMPE, second ceiling / CPP2),
   EI (employee rate, employer × 1.4), federal + provincial withholding via the
   CRA T4127 formulas. A second engine beside the US one, selected by country;
   same pay-run flow. Testable against the CRA's PDOC calculator. Largest single
   piece — on the order of the whole US payroll module — and a standing
   January/July table-update commitment.
3. **Filings.** GST/HST return (GST34 lines), PD7A remittance, T4 slips + T4
   Summary (CRA XML), Record of Employment (ROE Web XML is fussy — its own
   medium piece).
4. **Words and seeds.** Province/state, postal code/ZIP, BN/EIN, SIN/SSN, CAD as
   home currency, a Canadian chart of accounts seeded at creation. A label
   dictionary and a second seed file.

## The switch

`company.country` (US | CA), set at company creation, immutable. It picks the
chart seed, the tax-code set, the payroll engine, the filing set and the label
dictionary. Nothing else asks. US companies see exactly what they see today.

## Sizing (against work already shipped)

| Piece | Size |
|---|---|
| Tax codes w/ recoverable components + GST return | ≈ jobs M1 + M2 together |
| Canadian payroll engine | ≈ the US payroll module (biggest piece) |
| T4 / T4 Summary / PD7A | ≈ jobs M3 |
| ROE | medium, fussy XML |
| QuickBooks Canada conversion (tax-code mapping) | small |

Whole thing ≈ two v2.7-sized stages; payroll is more than half.

## Order of work

1. Tax codes with components and recoverable tax, on every tax-bearing
   document and its PDF, with the Sales Tax report by component. Existing
   single-rate companies become single-component codes with no change in any
   figure. Lapped on US books first.
2. `company.country` and the province under it, the label dictionary and the
   Canadian chart seed.
3. The GST/HST return (GST34 lines), and provincial sales tax.
4. The payroll engine, tested against the CRA's PDOC calculator.
5. T4 / T4 Summary and PD7A; then the ROE, which starts as a report entered
   on ROE Web by hand.
6. QuickBooks Canada conversion (tax-code mapping).

## What has to be true before it ships

- The general tax-code engine has shipped and been lapped on US books.
- A Canadian bookkeeper has lapped payroll against a real remittance (the CRA
  calculator proves the math, not the workflow).
- Someone owns the twice-yearly table updates (January and July). A
  maintainer for the Canadian tables is lined up.
- A US company behaves exactly as it does today: the existing test suite
  passes untouched.

## How to help

- Say on #1954 which piece you are taking before you start.
- Pull requests say "For #1954" and target the branch named above. One piece
  per pull request.
- Every change has tests. Payroll figures are tested against PDOC with
  made-up employees; no real person's SIN, pay or address goes in a test, a
  fixture or an issue.
- Tables carry their source and effective date (the T4127 edition, the
  provincial publication), the way the US state tables do.

## Open questions

- Which provinces are in the first cut.

- Home currency: is CAD-as-home a settings flip today, or does multi-currency
  assume USD home? Check `settings` / `exchange_rate` handling before scoping.
- Quebec: QPP instead of CPP, QPIP, RL-1 slips — decide whether Quebec is in
  the first cut or explicitly not.

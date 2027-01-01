# Design notes

Thinking that has not been built, kept where it can be found.

**Nothing in this directory is committed product behavior.** Each file says
its own status at the top. They are here rather than on long-lived branches
because a branch holding one markdown file is a bad container for an idea: it
falls behind, nobody browses it, and the only way to read it is to know it
exists.

| File | Status |
|---|---|
| [accountant-sharing.md](accountant-sharing.md) | DESIGN — two candidate architectures, neither chosen (2026-08-13) |
| [canada.md](canada.md) | PARKED — scoped, sized, deliberately not started (2026-09-03) |
| [account-detail-types.md](account-detail-types.md) | BUILT for 2.27.0 (both PRs; "as built" sections record the departures) — QuickBooks' fifteen detail types on the chart, current vs long-term on the Balance Sheet (#390, 2026-10-22) |
| [cash-basis.md](cash-basis.md) | DESIGN + step 1 built on its branch — a basis on every ledger line, P&L and Balance Sheet switch; since 2.34.0 the cash basis is worked out by the database and not written (#483, #1843) |
| [one-definition.md](one-definition.md) | STAGES ONE AND THREE BUILT for 2.34.0 — each derived figure, and the cash basis, defined once as a database view; triggers for the stored figures are stage two (#1843) |
| [stripe-invoicing.md](stripe-invoicing.md) | BUILT, run against Stripe's test mode — an invoice sent through Stripe Invoicing with Stripe Tax: the requests, the states, what was seen at Stripe and what was not (#1692) |
| [automatic-updates.md](automatic-updates.md) | BUILT, not yet run on a real Windows or Mac — Install updates automatically, off by default: how it works, the threat model, what has never run, and the drills for real machines (#1991) |

A parked design is not a backlog item. If one of these gets built it will be
because someone asked for it, not because it was written down.

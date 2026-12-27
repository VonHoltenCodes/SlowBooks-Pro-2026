# Stripe Invoicing — design notes

Status: BUILT (#1692), tested against a double of Stripe only. **Nothing here
has been run against a real Stripe account.** The guide for users is
[../stripe-invoicing.md](../stripe-invoicing.md).

An invoice written here is sent by Stripe as Stripe's own, Stripe Tax works out
the tax, and what Stripe charged and collected is read back. The rule all of it
follows: **the books record what Stripe says of the final invoice, or nothing.**

## Where it lives

| File | What it does |
|---|---|
| `app/services/payments/stripe_api.py` | The requests: key, version, form encoding, idempotency key, errors as sentences with nothing secret in them. `TRANSPORT` is where the tests put their double |
| `app/services/stripe_invoicing.py` | What is refused, the send, cancel, void and write-off, the answer the screen draws |
| `app/services/stripe_invoicing_sync.py` | Reading back: payments, refunds, credit notes, void, uncollectible |
| `app/services/stripe_invoicing_schedule.py` | The hourly round |
| `app/routes/stripe_invoicing.py` | `/api/stripe-invoicing` |
| `app/models/stripe_invoices.py` | `stripe_invoices`, one row per invoice; `stripe_invoice_credits`, one per credit note or refund recorded |
| `app/static/js/stripe_invoicing.js` | The invoice's box, the settings, the item and customer fields |
| `tests/stripe_double.py` | The double of Stripe |

## Requests

Version `2026-12-16.endive`, sent with each request
([versioning](https://docs.stripe.com/api/versioning)); bearer
[authentication](https://docs.stripe.com/api/authentication); lists read page by
page ([pagination](https://docs.stripe.com/api/pagination)). A
[restricted key](https://docs.stripe.com/keys/restricted-api-keys) with the
permissions named in the guide, from Stripe's
[permission reference](https://docs.stripe.com/keys/permissions-reference).

| Request | For | Stripe's page |
|---|---|---|
| `POST /v1/customers`, `POST /v1/customers/{id}` | Name, email, address, shipping, `tax_exempt`, `tax[validate_location]=immediately` | [create](https://docs.stripe.com/api/customers/create), [update](https://docs.stripe.com/api/customers/update) |
| `POST /v1/invoices` | The draft: `collection_method=send_invoice`, `days_until_due`, `auto_advance=false`, `automatic_tax[enabled]`, `pending_invoice_items_behavior=exclude`, `shipping_cost`, `effective_at`, `metadata` | [create](https://docs.stripe.com/api/invoices/create) |
| `POST /v1/invoiceitems` | One line: `unit_amount_decimal`, `quantity`, `tax_behavior=exclusive`, `tax_code`, or `price_data` with the item's product | [create](https://docs.stripe.com/api/invoiceitems/create) |
| `GET /v1/invoices/{id}` | `status`, `number`, `total`, `total_excluding_tax`, `total_taxes`, `shipping_cost`, `automatic_tax[status]`, `hosted_invoice_url`, `amount_paid_off_stripe` | [the invoice](https://docs.stripe.com/api/invoices/object) |
| `GET /v1/invoices/{id}/lines` | Each line's `taxes[].taxable_amount` | [the line](https://docs.stripe.com/api/invoice-line-item/object) |
| `GET /v1/invoices?customer=` | Finding an invoice whose answer was lost, by `metadata[slowbooks_key]` | [list](https://docs.stripe.com/api/invoices/list) |
| `POST /v1/invoices/{id}/finalize`, `/send`, `/void`, `/mark_uncollectible` | The steps after the draft | [finalize](https://docs.stripe.com/api/invoices/finalize), [send](https://docs.stripe.com/api/invoices/send), [void](https://docs.stripe.com/api/invoices/void), [uncollectible](https://docs.stripe.com/api/invoices/mark_uncollectible) |
| `DELETE /v1/invoices/{id}` | A draft given up | [delete](https://docs.stripe.com/api/invoices/delete) |
| `GET /v1/invoice_payments?invoice=` | `status`, `amount_paid`, `payment`, `status_transitions[paid_at]` | [list](https://docs.stripe.com/api/invoice-payment/list) |
| `GET /v1/payment_intents/{id}` | `latest_charge`, `last_payment_error` | [the payment intent](https://docs.stripe.com/api/payment_intents/object) |
| `GET /v1/charges/{id}` | `balance_transaction`, `disputed` | [the charge](https://docs.stripe.com/api/charges/object) |
| (expanded) balance transaction | `fee`, `currency` | [the balance transaction](https://docs.stripe.com/api/balance_transactions/object) |
| `GET /v1/refunds?payment_intent=`, `GET /v1/refunds/{id}` | `status`, `amount`, `balance_transaction` | [list](https://docs.stripe.com/api/refunds/list) |
| `GET /v1/credit_notes?invoice=` | `total`, `total_excluding_tax`, `total_taxes`, `pre_payment_amount`, `refunds`, `status` | [the credit note](https://docs.stripe.com/api/credit_notes/object) |
| `GET /v1/tax/settings`, `GET /v1/tax/registrations` | Check connection only | [settings](https://docs.stripe.com/api/tax/settings/retrieve), [registrations](https://docs.stripe.com/api/tax/registrations/all) |

Tax codes are Stripe's
([list](https://docs.stripe.com/tax/tax-codes)): `txcd_20030000` General -
Services, `txcd_99999999` General - Tangible Goods, `txcd_92010001` Shipping.

**Idempotency** ([Stripe's rules](https://docs.stripe.com/api/idempotent_requests)).
Each invoice row holds a random `send_key`; a request's key is
`sbp-<send_key>-<attempt>-<step>`. A lost answer keeps the attempt, so the same
request sent again gets the first one's answer. The attempt goes up when a draft
is thrown away, and when Stripe itself answered with an error, because Stripe
gives the same key the same error again. The invoice also carries the send key
in its metadata, so it is found however long ago it was made. One request at a
time holds a row (`_claim`, an update that only one caller can win).

## States of a sent invoice

```
not_sent ──send──▶ sending ──final, figures agree──▶ recorded ──emailed──▶ sent ──▶ void
    ▲                 ├── an answer was lost ──▶ unknown ──send or check──▶ (any)
    │                 └── final, figures differ ─▶ mismatch
    └── refused: the draft is deleted; or Cancel at Stripe
```

- **not_sent**: nothing at Stripe; the invoice is an ordinary draft.
- **sending**: one request is at it. Left so by a crash, it can be taken over
  after ten minutes.
- **unknown** and **mismatch**: nothing of Stripe's is in the books, and the
  invoice is locked. Send, Check or Cancel end it.
- **recorded** and **sent**: in the books with Stripe's tax and total; locked.
- **void**: void at Stripe, and here.

The draft's total before tax is compared before it is made final, so the usual
difference never reaches a final invoice. The final one is compared again.

## What is posted

- **The sale**: the invoice's own entry, posted again with Stripe's tax to
  Sales Tax Payable. `tax_rate` is 0: no rate here made the tax. The report reads
  the taxed amount Stripe gave.
- **A payment**: an ordinary payment and allocation, into the Stripe clearing
  account with the fee (#583). Always clearing, whatever the Pay Online link is
  set to: the fee and the later payout need it.
- **A credit note**: a credit memo over the invoice's lines in proportion, with
  the tax Stripe took back.
- **A refund**: a refund of a credit memo, paid out of clearing. One made without
  a credit note gets a credit memo with no tax, because Stripe Tax takes none
  back for it.

Stored balances and the cash basis follow from those rows
([one-definition.md](one-definition.md)); nothing here writes one.

## Not verified

Stripe's pages do not settle these, or they were only read and never seen. Each
needs a real test account before this ships.

1. That `total_excluding_tax` includes shipping, and `total_taxes` the tax on it.
2. That a draft read right after its lines are added already has its totals.
3. `tax_code` beside `price_data` on an invoice item.
4. An empty `shipping` clearing the customer's shipping address.
5. `days_until_due=0`, and `effective_at` in the past.
6. A line of $0.00.
7. The longest line, description and footer Stripe takes. Lines are cut at 500
   characters.
8. The order Stripe shows the lines in.
9. How soon a payment's balance transaction, and so its fee, can be read.
   Without one, the payment waits for the next check.
10. The answer for an invoice marked paid outside Stripe
    (`amount_paid_off_stripe`).
11. `total_taxes[].tax_rate_details.tax_rate` opening up with `expand`.
12. That a refund without a credit note changes nothing in Stripe Tax's reports.
13. That the permissions in the guide are enough, for an item with a Stripe
    product id too.

## Left out

Disputes are named and not recorded. Subscriptions, Stripe Connect, more than one
currency, the customer portal and estimates are not in this piece, and neither is
importing payment links.

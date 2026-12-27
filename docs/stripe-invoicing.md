# Stripe Invoicing

Send an invoice you wrote in SlowBooks Pro as Stripe's own invoice. Stripe Tax
works out the sales tax, Stripe emails the invoice and takes the payment on its
page, and what Stripe charged and collected is recorded in your books.

It is off until you turn it on, and it works beside the **Pay Online** link
([setup-stripe.md](setup-stripe.md)), not in place of it: you choose for each
invoice. You use your own Stripe account. Stripe may charge you for Stripe
Invoicing and Stripe Tax on top of its card fees; see its pricing page.

Unlike the Pay Online link, it needs no public address: the customer pays on
Stripe's page, and SlowBooks Pro asks Stripe what happened. It works on the
desktop app.

---

## Set it up

### 1. In Stripe

1. Set up **Stripe Tax** in the Stripe Dashboard: your head office address, and
   a **registration** for each state you collect sales tax in. Stripe adds tax
   only where you are registered. Which states those are is your decision, or
   your accountant's; SlowBooks Pro does not keep them.
2. Create a **restricted key** for SlowBooks Pro alone, with these permissions
   and no others:

| Permission | Access | Why |
|---|---|---|
| Customers | Write | Your customer's name, email and address |
| Invoices | Write | Make, send, void and read the invoice |
| Credit notes | Read | Credit notes you make at Stripe |
| Charges and Refunds | Read | What was paid and refunded |
| PaymentIntents | Read | A payment that failed, and which charge paid |
| Balance | Read | Stripe's fee on each payment |
| Tax settings | Read | **Check connection** |

Try it first in a Stripe **sandbox**, whose restricted key is a test key, **and
in a [developer sandbox](sandbox.md) company** of SlowBooks Pro (Companies →
**Make a developer sandbox**): an invoice sent with a test key is recorded in the
books it was sent from, like any other. A developer sandbox refuses a live key.

### 2. In SlowBooks Pro

**Settings → Connections → Online Payments → Stripe Invoicing** (an
administrator's):

1. Paste your restricted key in **Restricted Key** and save. It is stored
   encrypted and never shown again; the screen says only that a live or a test
   key is saved. A secret key is refused.
2. Click **Check connection**. It says whether the key works, whether Stripe
   Tax is set up, and the states you collect in. It changes nothing.
3. Set **Send invoices through Stripe** to **Enabled** and save.

### 3. Your items and customers

- **Items** get a **Stripe tax code**, which is what Stripe Tax decides the tax
  by. Blank means *General - Services* for a service or labor item and
  *General - Tangible Goods* for a product or material. Enter another code
  where one fits better; Stripe lists them in its
  [tax codes](https://docs.stripe.com/tax/tax-codes). An item with a shipping
  code (`txcd_92010001`) goes on as the invoice's shipping cost.
- **Customers** need an email address and a full United States street address
  with its ZIP code. A **Tax exempt** customer is exempt at Stripe too.

The **Taxable** tick on an item or a line is not what decides here: the tax code
is. The question before sending says so when a line is not ticked.

---

## Send an invoice

Open the invoice. The **Stripe** box lists anything that keeps it from being
sent. When nothing does, click **Send through Stripe…** and read the question:
it names the address Stripe emails. Then:

1. Stripe gets the customer and a draft with every line.
2. Stripe's total before tax is compared with yours. If they differ, the draft
   is deleted, nothing is sent, and the difference is shown.
3. The invoice is made final at Stripe, and its tax and total take the place of
   what the invoice had here. No rate of yours is put on top.
4. Stripe emails it.

The box then shows Stripe's invoice number, the tax by state, county and city,
and Stripe's page for the invoice. Your own invoice number stays, and is in the
footer of Stripe's. A quantity with a fraction (1.5 hours) goes as one line at
the line's amount, with the quantity in its words.

SlowBooks Pro does not email that invoice too, adds no late fee to it, and takes
its Pay Online link away, so it can't be paid twice. Stripe sends no reminders
for it. If you turned on SlowBooks Pro's own
reminders, they go out for it as for any other invoice, with no link to pay.

### If something stops on the way

| The box says | What happened | What to do |
|---|---|---|
| A sentence, and **Send through Stripe…** is there again | Nothing is at Stripe and nothing changed here | Fix what it says and send again |
| **Not known: an answer from Stripe was lost** | The connection dropped in the middle | **Send through Stripe**. It asks Stripe first and never makes a second invoice |
| **Final at Stripe, not recorded here** | Stripe's final figures differ from the invoice, or its tax was not worked out. Both totals are shown. Nothing was posted or emailed | **Cancel at Stripe**, which voids it there; then correct the invoice and send it |
| **Final at Stripe and recorded here, not emailed yet** | Only the email is missing | **Send through Stripe** |

---

## What comes back

SlowBooks Pro asks Stripe about sent invoices every hour while it is open, and
at once when you click **Check Stripe**. (A server with a public address can
also have Stripe tell it; see [below](#a-server-with-a-webhook).) A paid invoice
is asked about for 120 days, for its refunds; after that, use **Check Stripe**.

| At Stripe | In your books |
|---|---|
| A payment, whole or in part | A payment on the invoice into **Stripe Clearing**, with Stripe's fee in **Merchant Account Fees** |
| A payment that failed | A note on the invoice |
| A credit note | A credit memo with the sales tax Stripe gave back, taken off the invoice when it is still owed |
| A refund | A refund of a credit memo, out of Stripe Clearing, with any fee Stripe charged for it. Stripe keeps the fee on the first payment, so it stays an expense |
| Voided | The invoice is voided here |
| Marked uncollectible | The balance is written off to Bad Debt Expense |
| Marked paid outside Stripe | A note: enter that money with Receive Payment |

These payments go through Stripe Clearing whether or not **Post to a clearing
account** is on for the Pay Online link. When Stripe's payout reaches your bank,
record it as [setup-stripe.md](setup-stripe.md#how-it-posts) describes, and the
clearing account comes back to zero.

**Refund with a credit note when tax should go back.** Stripe takes no sales tax
back for a refund made without one, so none is taken back here, and the invoice
says so.

A credit memo made this way puts no stock back on the shelf. If the goods came
back, enter an inventory adjustment.

**Disputes are not recorded.** The invoice says that a payment is disputed.
Answer the dispute at Stripe, and enter what it takes with a journal entry to
Stripe Clearing.

### Sales tax

The tax is posted to **Sales Tax Payable** in one amount and is on the Sales Tax
Report with your other sales, on either basis. Its rate says **Stripe Tax** in
place of a percent, and its taxable amount is what Stripe taxed. The tax by
jurisdiction is on each invoice. You still file and pay the tax yourself.

---

## Correct a sent invoice

Once Stripe has it, the invoice can't be edited here, because the two would
disagree. **Void it and send a new one**: **Void Invoice** voids it at Stripe
first, and only then here. Then **Duplicate** it, change the copy and send that.

- An invoice with a payment is not voided. Refund it, or credit it, at Stripe.
- **Write Off** writes off the whole balance and marks it uncollectible at
  Stripe. Stripe has no write-off of a part.
- To take something off the price, make a credit note at Stripe.
- If Stripe can't be reached, neither is changed, and the app says so.

---

## What is not sent through Stripe

The box on the invoice says which of these applies and what to do:

- a line below zero (a discount or a deposit line)
- a payment, deposit or credit already applied to the invoice
- an invoice already sent or marked sent, a void one, or a sales receipt
- a currency other than US dollars, or an address outside the United States
- a pay application's invoice, one with retainage, or a pledge
- a customer with no email address, or a Bill To or Ship To with a part missing
- a date in the future or in a closed period
- a total before tax under $0.50, or more than 250 lines
- an invoice with a Pay Online checkout still open

Subscriptions, Stripe Connect, the Stripe customer portal and estimates are not
part of this.

---

## A server with a webhook

If SlowBooks Pro runs at a public HTTPS address and you have set up the webhook
in [setup-stripe.md](setup-stripe.md), add these events to it, and a payment is
recorded in moments and not within the hour: `invoice.paid`,
`invoice.payment_failed`, `invoice.voided`, `invoice.marked_uncollectible`,
`credit_note.created`, `credit_note.voided`. The event only says which invoice to
ask about; what is recorded always comes from Stripe's answer.

---

## Turning it off, or changing the key

Turned off, nothing more is sent. Invoices already sent are still followed while
the key is saved. Replacing the key with another one of the same Stripe account
changes nothing. An invoice sent with a test key can't be followed with a live
one, or the other way round.

**The key was revoked at Stripe:** the invoice, and Check connection, say that
Stripe refused the key. Nothing in the books changes. Save a new one.

The design, and the Stripe pages it follows, are in
[design/stripe-invoicing.md](design/stripe-invoicing.md).

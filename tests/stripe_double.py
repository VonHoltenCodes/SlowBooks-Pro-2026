"""A double of the parts of Stripe's API that Stripe Invoicing uses (#1692).

It stands in for the network (an httpx transport), so what a test sees is the
request the app really built. It holds the app to Stripe's documented rules: a
key and a version on every request, an idempotency key on every POST whose
second use is answered with the first answer, whole quantities, no change to a
final invoice. Tax is a rate per tax code, as a test sets it.
"""

import json
import secrets
from datetime import datetime
from urllib.parse import parse_qsl

import httpx
import pytest

from app.services.payments import stripe_api
from app.services.settings_service import set_setting


def make_key(mode="test"):
    return f"rk_{mode}_" + secrets.token_urlsafe(24)


def nested(pairs):
    """a[b][c]=d back into dicts, and a[]=b into a list."""
    out = {}
    for name, value in pairs:
        parts = name.replace("]", "").split("[")
        here = out
        for part, following in zip(parts, parts[1:] + [None]):
            if following is None:
                here[part] = value
            elif following == "":
                here.setdefault(part, []).append(value)
                break
            else:
                here = here.setdefault(part, {})
    return out


class Fail(Exception):
    def __init__(self, status, code="", message="", type="invalid_request_error"):
        self.status = status
        self.error = {"code": code, "message": message, "type": type}


class FakeStripe(httpx.BaseTransport):
    def __init__(self, key):
        self.key = key
        self.requests = []  # (method, path, params, idempotency key)
        self.kept = {}  # idempotency key -> (path, params, status, body)
        self.customers, self.invoices, self.items = {}, {}, {}
        self.payments, self.intents = {}, {}
        self.refunds, self.credit_notes = {}, {}
        self.rates = {"txcd_99999999": 625, "txcd_92010001": 625}  # hundredths of 1%
        self.tax_settings = {"status": "active"}
        self.registrations = [
            {"id": "taxreg_1", "country_options": {"us": {"state": "IL"}}}
        ]
        self.emailed = []
        self.no_tax_rates = False  # a key that may not read them
        # [(method, path ending, what)]: used once, in order
        self.trouble = []
        self.next_id = 0

    # -- what a test asks of it

    def lose_answer(self, method, ending):
        """Do it, and drop the connection before the answer."""
        self.trouble.append((method, ending, "lose"))

    def fail(self, method, ending, status, code="", message=""):
        """Refuse it, without doing it."""
        self.trouble.append((method, ending, Fail(status, code, message)))

    def unreachable(self, method="", ending=""):
        self.trouble.append((method, ending, "unreachable"))

    def posts(self, ending=""):
        return [r for r in self.requests if r[0] == "POST" and r[1].endswith(ending)]

    def only_invoice(self):
        (invoice,) = self.invoices.values()
        return invoice

    def pay(self, invoice, amount, fee, when=None):
        """The customer pays part or all of it on Stripe's page."""
        when = when or int(datetime.now().timestamp())
        charge = {
            "id": self._id("ch"),
            "disputed": False,
            "balance_transaction": {"fee": fee, "currency": "usd"},
        }
        intent = {"id": self._id("pi"), "latest_charge": charge}
        self.intents[intent["id"]] = intent
        paid = {
            "id": self._id("inpay"),
            "invoice": invoice["id"],
            "amount_paid": amount,
            "status": "paid",
            "status_transitions": {"paid_at": when},
            "payment": {"type": "payment_intent", "payment_intent": intent["id"]},
        }
        self.payments[paid["id"]] = paid
        invoice["amount_paid"] += amount
        if invoice["amount_paid"] >= invoice["total"]:
            invoice["status"] = "paid"
        return paid

    def refund(self, paid, amount, status="succeeded", fee=0):
        refund = {
            "id": self._id("re"),
            "payment_intent": paid["payment"]["payment_intent"],
            "amount": amount,
            "status": status,
            "created": int(datetime.now().timestamp()),
            "balance_transaction": {"fee": fee, "currency": "usd"},
        }
        self.refunds[refund["id"]] = refund
        return refund

    def credit(self, invoice, before, tax, pre=0, refunds=(), taxed=None):
        """`taxed` is [(tax, amount taxed)], a line each; one line by itself
        when it is not given, and none at all for a note by its amount."""
        note = {
            "id": self._id("cn"),
            "number": f"CN-{self.next_id}",
            "invoice": invoice["id"],
            "status": "issued",
            "created": int(datetime.now().timestamp()),
            "total": before + tax,
            "total_excluding_tax": before,
            "lines": [
                {"id": self._id("cnli"), "taxes": [{"amount": t, "taxable_amount": a}]}
                for t, a in ([(tax, before)] if taxed is None else taxed)
            ],
            "pre_payment_amount": pre,
            "refunds": [
                {"refund": r["id"], "amount_refunded": r["amount"]} for r in refunds
            ],
        }
        self.credit_notes[note["id"]] = note
        return note

    # -- the transport

    def _id(self, prefix):
        self.next_id += 1
        return f"{prefix}_{self.next_id}"

    def handle_request(self, request):
        assert request.url.host == "api.stripe.com"
        path = request.url.path
        body = request.read().decode()
        pairs = parse_qsl(body, keep_blank_values=True)
        if request.method == "GET":
            pairs = list(request.url.params.multi_items())
        params = nested(pairs)
        idem = request.headers.get("Idempotency-Key", "")
        self.requests.append((request.method, path, params, idem))
        assert request.headers["Stripe-Version"] == stripe_api.API_VERSION
        # the key is in its header and nowhere else
        assert self.key not in str(request.url) and self.key not in body
        if request.method == "POST":
            assert idem and len(idem) <= 255
            assert request.headers["Content-Type"] == (
                "application/x-www-form-urlencoded"
            )
        what = None
        for n, (method, ending, trouble) in enumerate(self.trouble):
            if request.method.startswith(method) and path.endswith(ending):
                what = trouble
                del self.trouble[n]
                break
        if what == "unreachable":
            raise httpx.ConnectError("no route", request=request)
        status, answer = self._answer(request, path, params, idem, what)
        if what == "lose":
            raise httpx.ReadTimeout("no answer", request=request)
        return httpx.Response(status, json=answer, request=request)

    def _answer(self, request, path, params, idem, what):
        try:
            if request.headers.get("Authorization") != f"Bearer {self.key}":
                # Stripe quotes part of the key it was given
                given = request.headers.get("Authorization", "")[7:]
                raise Fail(401, message=f"Invalid API Key provided: {given}")
            if idem and idem in self.kept:
                was, had, status, answer = self.kept[idem]
                if (was, had) != (path, params):
                    raise Fail(
                        400, message="same key, other request", type="idempotency_error"
                    )
                return status, json.loads(json.dumps(answer))
            if isinstance(what, Fail):
                raise what
            status, answer = 200, self._route(request.method, path, params)
        except Fail as failed:
            status, answer = failed.status, {"error": failed.error}
            if failed.status < 500:
                idem = ""
        answer = json.loads(json.dumps(answer))
        if idem:
            self.kept[idem] = (path, params, status, answer)
        return status, answer

    def _route(self, method, path, params):
        parts = path.strip("/").split("/")[1:]
        head, rest = parts[0], parts[1:]
        name = f"{method.lower()}_{head}"
        return getattr(self, name)(rest, params)

    def _list(self, rows, params):
        rows = list(rows)
        after = params.get("starting_after")
        if after:
            at = [r["id"] for r in rows].index(after)
            rows = rows[at + 1 :]
        size = int(params.get("limit", 10))
        return {"data": rows[:size], "has_more": len(rows) > size}

    def _get(self, rows, key):
        if key not in rows:
            raise Fail(404, "resource_missing", f"No such object: '{key}'")
        return rows[key]

    def _fits(self, params, name, most):
        if len(params.get(name) or "") > most:
            raise Fail(
                400,
                message=f"Invalid string: xxxx...xxxx; must be at most {most} "
                "characters",
            )

    # -- each resource

    def get_tax(self, rest, params):
        if rest == ["settings"]:
            return self.tax_settings
        return self._list(self.registrations, params)

    def post_customers(self, rest, params):
        if rest:
            customer = self._get(self.customers, rest[0])
        else:
            customer = {"id": self._id("cus"), "balance": 0}
            self.customers[customer["id"]] = customer
        customer.update(params)
        return customer

    def post_invoices(self, rest, params):
        if not rest:
            self._get(self.customers, params["customer"])
            assert params["collection_method"] == "send_invoice"
            assert params["auto_advance"] == "false"
            assert params["automatic_tax"] == {"enabled": "true"}
            self._fits(params, "description", 500)
            self._fits(params, "footer", 5000)
            invoice = {
                **params,
                "id": self._id("in"),
                "status": "draft",
                "number": None,
                "amount_paid": 0,
            }
            self.invoices[invoice["id"]] = invoice
            return self._figured(invoice)
        invoice = self._get(self.invoices, rest[0])
        step = rest[1]
        if step == "finalize":
            if invoice["status"] != "draft":
                raise Fail(400, "invoice_not_editable", "already finalized")
            invoice["status"] = "open"
            invoice["number"] = f"ACME-{self.next_id:04d}"
            invoice["hosted_invoice_url"] = f"https://invoice.example/{invoice['id']}"
        elif step == "send":
            if invoice["status"] != "open":
                raise Fail(400, message="only an open invoice is sent")
            self.emailed.append(invoice["id"])
        elif step == "void":
            if invoice["status"] not in ("open", "uncollectible"):
                raise Fail(400, message="only an open invoice is voided")
            invoice["status"] = "void"
        elif step == "mark_uncollectible":
            if invoice["status"] != "open":
                raise Fail(400, message="only an open invoice")
            invoice["status"] = "uncollectible"
        return self._figured(invoice)

    def delete_invoices(self, rest, params):
        invoice = self._get(self.invoices, rest[0])
        if invoice["status"] != "draft":
            raise Fail(400, "invoice_not_editable", "only a draft is deleted")
        del self.invoices[rest[0]]
        return {"id": rest[0], "deleted": True}

    def get_invoices(self, rest, params):
        if not rest:
            found = [
                self._figured(i)
                for i in self.invoices.values()
                if i["customer"] == params.get("customer", i["customer"])
            ]
            return self._list(reversed(found), params)
        invoice = self._figured(self._get(self.invoices, rest[0]))
        if self.no_tax_rates and any("tax_rate" in x for x in params.get("expand", [])):
            raise Fail(
                403,
                message=f"The provided key '{self.key[:12]}***' does not have the "
                "required permissions. Having the 'rak_tax_rate_read' permission "
                "would allow this request to continue.",
            )
        if rest[1:] == ["lines"]:
            # the newest line comes first, there and on the invoice
            return self._list(reversed(self._lines(invoice)), params)
        return invoice

    def post_invoiceitems(self, rest, params):
        invoice = self._get(self.invoices, params["invoice"])
        if invoice["status"] != "draft":
            raise Fail(400, "invoice_not_editable", "not a draft")
        if "price_data" in params and "tax_code" in params:
            raise Fail(
                400,
                message="You may only specify one of these parameters: "
                "price_data, tax_code.",
            )
        self._fits(params, "description", 500)
        price = params.get("price_data") or params
        assert price["tax_behavior"] == "exclusive" and price["currency"] == "usd"
        item = {
            **params,
            "id": self._id("ii"),
            "amount": int(params["quantity"]) * int(price["unit_amount_decimal"]),
        }
        self.items[item["id"]] = item
        return item

    def get_invoice_payments(self, rest, params):
        rows = [p for p in self.payments.values() if p["invoice"] == params["invoice"]]
        return self._list(rows, params)

    def get_balance_transactions(self, rest, params):
        return self._list([], params)

    def get_tax_rates(self, rest, params):
        return self._list([], params)

    def get_customers(self, rest, params):
        return self._list(self.customers.values(), params)

    def get_payment_intents(self, rest, params):
        if not rest:
            return self._list([], params)
        return self._get(self.intents, rest[0])

    def get_charges(self, rest, params):
        return self._list([], params)

    def get_refunds(self, rest, params):
        if rest:
            return self._get(self.refunds, rest[0])
        rows = [
            r
            for r in self.refunds.values()
            if r["payment_intent"] == params["payment_intent"]
        ]
        return self._list(rows, params)

    def get_credit_notes(self, rest, params):
        if rest[1:] == ["lines"]:
            return self._list(self._get(self.credit_notes, rest[0])["lines"], params)
        rows = [
            n
            for n in self.credit_notes.values()
            if n["invoice"] == params.get("invoice", n["invoice"])
        ]
        return self._list(rows, params)

    # -- the figures

    def _tax(self, invoice, amount, code):
        customer = self.customers[invoice["customer"]]
        if customer["tax_exempt"] != "none":
            return 0
        return (amount * self.rates.get(code, 0) + 5000) // 10000

    def _lines(self, invoice):
        out = []
        for item in self.items.values():
            if item["invoice"] != invoice["id"]:
                continue
            tax = self._tax(invoice, item["amount"], item.get("tax_code"))
            taxed = item["amount"] if tax else 0
            taxes = [{"amount": tax, "taxable_amount": taxed}]
            out.append({"id": item["id"], "amount": item["amount"], "taxes": taxes})
        return out

    def _figured(self, invoice):
        lines = self._lines(invoice)
        before = sum(line["amount"] for line in lines)
        tax = sum(line["taxes"][0]["amount"] for line in lines)
        shipping = (invoice.get("shipping_cost") or {}).get("shipping_rate_data")
        if shipping:
            amount = int(shipping["fixed_amount"]["amount"])
            on_it = self._tax(invoice, amount, shipping["tax_code"])
            before, tax = before + amount, tax + on_it
            invoice["shipping_cost"].update(amount_subtotal=amount, amount_tax=on_it)
        rate = {
            "jurisdiction": "Illinois",
            "display_name": "Sales Tax",
            "state": "IL",
            "percentage": 6.25,
        }
        invoice["total_excluding_tax"] = before
        invoice["total"] = before + tax
        invoice["total_taxes"] = [
            {"amount": tax, "tax_rate_details": {"tax_rate": rate}},
        ]
        invoice["automatic_tax"] = {"enabled": True, "status": "complete"}
        if hasattr(self, "tamper"):
            self.tamper(invoice)
        return invoice


@pytest.fixture(name="stripe")
def stripe_fixture(monkeypatch, db_session):
    """Stripe Invoicing turned on with a test key, and the double behind it."""
    key = make_key()
    double = FakeStripe(key)
    monkeypatch.setattr(stripe_api, "TRANSPORT", double)
    set_setting(db_session, "stripe_invoicing_enabled", "true")
    set_setting(db_session, "stripe_invoicing_key", key)
    db_session.commit()
    return double

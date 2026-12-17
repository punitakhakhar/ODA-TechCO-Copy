"""TMFC029 Payment Management (TMF676 Payment) + Debt Collection Management (TMFC036 candidate).
eTOM (03_billing_invoice.drawio): Manage Customer Payments -> Paid by due date? -> Manage Customer Debt Collection.
Finance ledger / bank gateway boundary from 07_ODA_O2C_component_design.drawio is simulated by the 'ledger' collection.
SID ABEs: Customer Payment, Customer Bill Collection (dunning), Finance (ledger entries).
Dunning policy:  1-14 days overdue -> reminder;  15-44 -> suspend services;  45+ -> write off as bad debt."""
from fastapi import HTTPException
from pydantic import BaseModel
from common.app import create_app
from common.client import call, notify, publish
from common.util import money, new_id, now_iso, parse_date, today

app, store = create_app("payment", "Payment & Debt Collection Management", "TMFC029/TMFC036", ["TMF676", "TMF670"])
REMIND_DAYS, SUSPEND_DAYS, WRITE_OFF_DAYS = 1, 15, 45


def _ledger(kind, amount, ref, account):
    store.insert("ledger", {"entryType": kind, "amount": money(amount), "reference": ref, "billingAccountId": account,
                            "glAccount": {"payment": "1100-Bank", "badDebt": "6900-BadDebtExpense", "refund": "1100-Bank"}[kind]}, "GL")


class PaymentIn(BaseModel):
    billId: str
    amount: float | None = None             # default: full amount due
    method: str = "UPI"                     # UPI | card | netbanking | wallet
    simulateDecline: bool = False


@app.post("/payment", tags=["TMF676"], status_code=201)
def pay(body: PaymentIn):
    bill = call("billing", "GET", f"/customerBill/{body.billId}")
    if bill["state"] in ("settled", "writtenOff"):
        raise HTTPException(409, f"bill {bill['id']} is {bill['state']}")
    amount = money(body.amount if body.amount is not None else bill["amountDue"])
    if amount <= 0:
        raise HTTPException(422, "amount must be positive")
    # Bank / payment gateway authorization (simulated)
    if body.simulateDecline:
        p = store.insert("payment", {"billId": bill["id"], "customerId": bill["customerId"], "billingAccountId": bill["billingAccountId"],
                                     "amount": amount, "method": body.method, "status": "declined",
                                     "gatewayRef": new_id("PG"), "reason": "issuer declined"}, "PAY")
        notify(bill["customerId"], "Payment failed", f"Your payment of INR {amount} for {bill['id']} was declined. Please retry.", "payment", p["id"])
        return p
    p = store.insert("payment", {"billId": bill["id"], "customerId": bill["customerId"], "billingAccountId": bill["billingAccountId"],
                                 "amount": amount, "method": body.method, "status": "succeeded", "gatewayRef": new_id("PG"),
                                 "paymentDate": now_iso()}, "PAY")
    _ledger("payment", amount, p["id"], bill["billingAccountId"])
    bill = call("billing", "POST", f"/customerBill/{bill['id']}/applyPayment", {"amount": amount, "paymentId": p["id"]})
    p = store.update("payment", p["id"], {"billStateAfter": bill["state"], "reconciled": True})
    publish("PaymentCreateEvent", "payment", {"paymentId": p["id"], "billId": bill["id"], "amount": amount})
    notify(bill["customerId"], "Payment received", f"We received INR {amount} for bill {bill['id']} (ref {p['gatewayRef']}). "
           f"Balance due: INR {bill['amountDue']}.", "payment", p["id"])
    # Order-to-Cash hand-back: initial invoice settled -> start fulfillment
    if bill["state"] == "settled" and bill.get("productOrderId"):
        call("ordering", "POST", f"/productOrder/{bill['productOrderId']}/paymentConfirmed", {"paymentId": p["id"]})
    _restore_if_clear(bill["billingAccountId"], bill["customerId"])
    return p


def _restore_if_clear(account_id, customer_id):
    """If a customer in collection pays all overdue bills, restore account and resume suspended services."""
    acct = call("party", "GET", f"/billingAccount/{account_id}")
    if acct["status"] != "collection":
        return
    open_bills = [b for b in call("billing", "GET", "/customerBill", params={"billingAccountId": account_id})
                  if b["state"] in ("sent", "partiallyPaid") and parse_date(b["paymentDueDate"]) < today()]
    if open_bills:
        return
    call("party", "PATCH", f"/billingAccount/{account_id}", {"status": "active", "dunningLevel": 0})
    for prod in call("fulfillment", "GET", "/product", params={"billingAccountId": account_id, "status": "suspended"}):
        call("fulfillment", "PATCH", f"/product/{prod['id']}", {"status": "active", "reason": "dues cleared"})
    for case in store.list("collectionCase", billingAccountId=account_id, state="open"):
        store.update("collectionCase", case["id"], {"state": "closed", "outcome": "paid"})
    notify(customer_id, "Services restored", "Thanks for clearing your dues. Your services are active again.", "billingAccount", account_id)


@app.get("/payment", tags=["TMF676"])
def list_payments(customerId: str | None = None, billId: str | None = None):
    return list(reversed(store.list("payment", customerId=customerId, billId=billId)))


@app.get("/ledger", tags=["finance"])
def ledger():
    return store.list("ledger")


class CollectIn(BaseModel):
    asOf: str | None = None       # simulated business date, e.g. 2027-02-05
    dryRun: bool = False


@app.post("/collections/run", tags=["collections"])
def collections_run(body: CollectIn):
    """Manage Customer Debt Collection: age every unpaid bill and apply the dunning policy."""
    as_of = parse_date(body.asOf) if body.asOf else today()
    actions = []
    bills = [b for b in call("billing", "GET", "/customerBill") if b["state"] in ("sent", "partiallyPaid")]
    for b in bills:
        overdue = (as_of - parse_date(b["paymentDueDate"])).days
        if overdue < REMIND_DAYS:
            continue
        level = 3 if overdue >= WRITE_OFF_DAYS else 2 if overdue >= SUSPEND_DAYS else 1
        act = {"billId": b["id"], "customerId": b["customerId"], "billingAccountId": b["billingAccountId"],
               "amountDue": b["amountDue"], "daysOverdue": overdue, "dunningLevel": level,
               "action": {1: "reminder", 2: "suspend services", 3: "write off bad debt"}[level]}
        actions.append(act)
        if body.dryRun:
            continue
        case = next(iter(store.list("collectionCase", billId=b["id"], state="open")), None) or \
            store.insert("collectionCase", {"billId": b["id"], "customerId": b["customerId"], "billingAccountId": b["billingAccountId"],
                                            "state": "open", "history": []}, "COL")
        if case.get("dunningLevel", 0) >= level:
            act["action"] += " (already applied)"
            continue
        case["history"].append({"date": as_of.isoformat(), "level": level, "action": act["action"], "amountDue": b["amountDue"]})
        case["dunningLevel"] = level
        if level == 1:
            notify(b["customerId"], "Payment reminder", f"Bill {b['id']} of INR {b['amountDue']} is {overdue} days overdue. Please pay to avoid suspension.",
                   "customerBill", b["id"], "sms")
        elif level == 2:
            call("party", "PATCH", f"/billingAccount/{b['billingAccountId']}", {"status": "collection", "dunningLevel": 2})
            for prod in call("fulfillment", "GET", "/product", params={"billingAccountId": b["billingAccountId"], "status": "active"}):
                call("fulfillment", "PATCH", f"/product/{prod['id']}", {"status": "suspended", "reason": f"non-payment of {b['id']}"})
            notify(b["customerId"], "Services suspended", f"Services suspended for non-payment of {b['id']} (INR {b['amountDue']}). Pay now to restore.",
                   "customerBill", b["id"], "sms")
        else:
            call("billing", "PATCH", f"/customerBill/{b['id']}", {"state": "writtenOff", "writtenOffAmount": b["amountDue"]})
            call("party", "PATCH", f"/billingAccount/{b['billingAccountId']}", {"status": "writtenOff", "dunningLevel": 3})
            for prod in call("fulfillment", "GET", "/product", params={"billingAccountId": b["billingAccountId"]}):
                if prod["status"] != "terminated":
                    call("fulfillment", "PATCH", f"/product/{prod['id']}", {"status": "terminated", "reason": "bad debt"})
            _ledger("badDebt", b["amountDue"], b["id"], b["billingAccountId"])
            case["state"] = "closed"
            case["outcome"] = "writtenOff"
            notify(b["customerId"], "Account closed - bad debt", f"Bill {b['id']} (INR {b['amountDue']}) was written off and referred to collections agency.",
                   "customerBill", b["id"], "email")
        store.save("collectionCase", case)
        publish("CollectionActionEvent", "payment", act)
    run = store.insert("collectionRun", {"asOf": as_of.isoformat(), "dryRun": body.dryRun, "actions": actions}, "CRN")
    return run


@app.get("/collectionCase", tags=["collections"])
def list_cases(state: str | None = None, customerId: str | None = None):
    return list(reversed(store.list("collectionCase", state=state, customerId=customerId)))

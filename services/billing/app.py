"""TMFC031 Bill Calculation + TMFC030 Bill Generation + TMFC035 Billing Inquiries - TMF678 Customer Bill.
Deployment decision (from 07_ODA_O2C_component_design.drawio): this deployable OWNS the TMF678 CustomerBill resource.
eTOM (03_billing_invoice.drawio): Perform Rating -> Apply Rate Level Discounts -> Aggregate Items For Charging ->
Apply Pricing/Discounting/Adjustments -> Create Customer Bill Invoice -> Validate [design control] -> Produce & Distribute Bill
-> Bill inquiry -> Assess -> Authorize Adjustment -> Close inquiry.
SID ABEs: Customer Bill, Applied Customer Billing Rate, Customer Bill Inquiry.
Three charge types: one-time (installation/activation), recurring (monthly rental, prorated), usage (overage, intl, SMS)."""
import datetime as dt
from fastapi import HTTPException
from pydantic import BaseModel
from common.app import create_app
from common.client import call, notify, publish
from common.config import GST_RATE
from common.util import money, new_id, now_iso, parse_date, period_bounds, period_of, today

app, store = create_app("billing", "Bill Calculation, Generation & Inquiry", "TMFC031/TMFC030/TMFC035", ["TMF678"])
ADJUSTMENT_AUTO_LIMIT = 500.0      # above this a human must approve (agent guardrail)
DUE_DAYS = 15
USAGE_LABEL = {"data_gb": "Data usage above allowance", "voice_intl_min": "International calls",
               "sms": "SMS above allowance", "voice_local_min": "Local calls"}


def _line(kind, name, qty, unit, rate, amount, product_id=None, period=None, ref=None):
    return {"id": new_id("ACBR"), "chargeType": kind, "name": name, "quantity": round(qty, 3), "unit": unit,
            "unitRate": rate, "amount": money(amount), "productId": product_id, "period": period, "reference": ref}


def _finalise(bill: dict) -> dict:
    """Aggregate items for charging + tax."""
    sub = money(sum(l["amount"] for l in bill["billLines"]))
    tax = money(max(sub, 0) * GST_RATE)
    bill.update({"subTotal": sub, "taxAmount": tax, "taxRate": GST_RATE, "totalAmount": money(sub + tax)})
    paid = money(sum(p["amount"] for p in bill.get("payments", [])))
    bill["amountDue"] = money(max(bill["totalAmount"] - paid, 0))
    bill["chargeSummary"] = {k: money(sum(l["amount"] for l in bill["billLines"] if l["chargeType"] == k))
                             for k in ("oneTime", "recurring", "usage", "discount", "adjustment")}
    return bill


def _validate(bill: dict) -> list[str]:
    """[design control] Validate invoice against source events."""
    errs = []
    if abs(sum(l["amount"] for l in bill["billLines"]) - bill["subTotal"]) > 0.01:
        errs.append("line total does not match subtotal")
    if abs(bill["taxAmount"] - money(max(bill["subTotal"], 0) * GST_RATE)) > 0.01:
        errs.append("tax mismatch")
    for src in bill.get("usageSources", []):
        s = call("usage", "GET", "/usageSummary", params={"productId": src["productId"], "period": src["period"]})
        if s["records"] != src["records"]:
            errs.append(f"usage records changed for {src['productId']} ({src['records']} billed vs {s['records']} now)")
    if bill["totalAmount"] < 0:
        errs.append("negative invoice")
    return errs


def _save_rates(bill):
    for l in bill["billLines"]:
        store.insert("appliedCustomerBillingRate", {**l, "billId": bill["id"], "billingAccountId": bill["billingAccountId"]})


# ---------------- Initial (order-time) invoice ----------------
class InitIn(BaseModel):
    productOrderId: str
    customerId: str
    billingAccountId: str
    items: list[dict]


@app.post("/customerBill/initial", tags=["TMF678"], status_code=201)
def initial_bill(body: InitIn):
    period = period_of(today())
    lines = []
    for it in body.items:
        po = call("catalog", "GET", f"/productOffering/{it['productOfferingId']}")
        for price in po["productOfferingPrice"]:
            if price["priceType"] == "oneTime":
                lines.append(_line("oneTime", f"{po['name']} - {price['name']}", 1, "each", price["amount"], price["amount"]))
            else:
                lines.append(_line("recurring", f"{po['name']} - {price['name']} (advance, {period})", 1, "month",
                                   price["amount"], price["amount"], period=period))
                d = po.get("discount")
                if d and d["appliesTo"] == "recurring":
                    lines.append(_line("discount", f"{d['name']} {d['value']}% (month 1 of {d['months']})", 1, "month",
                                       -price["amount"] * d["value"] / 100, -price["amount"] * d["value"] / 100, period=period))
    bill = {"customerId": body.customerId, "billingAccountId": body.billingAccountId, "productOrderId": body.productOrderId,
            "billType": "initial", "advancePeriod": period, "billDate": today().isoformat(),
            "paymentDueDate": (today() + dt.timedelta(days=3)).isoformat(), "billLines": lines, "payments": [], "state": "new"}
    bill = store.insert("customerBill", _finalise(bill), "INV")
    errs = _validate(bill)
    bill = store.update("customerBill", bill["id"], {"state": "sent" if not errs else "onHold", "validationErrors": errs})
    _save_rates(bill)
    publish("CustomerBillCreateEvent", "billing", {"billId": bill["id"], "billType": "initial", "amount": bill["amountDue"]})
    return bill


# ---------------- Bill run (cycle) ----------------
class BillRunIn(BaseModel):
    period: str                           # YYYY-MM
    billingAccountId: str | None = None
    simulateException: bool = False       # demo: corrupt one invoice to exercise the validation design control


@app.post("/billRun", tags=["TMF678"])
def bill_run(body: BillRunIn):
    p_start, p_end = period_bounds(body.period)
    days_in = (p_end - p_start).days + 1
    accounts = ([call("party", "GET", f"/billingAccount/{body.billingAccountId}")] if body.billingAccountId
                else call("party", "GET", "/billingAccount"))
    run = {"id": new_id("RUN"), "period": body.period, "startedAt": now_iso(), "bills": [], "skipped": [], "exceptions": []}
    initial_bills = store.list("customerBill", billType="initial")
    for acct in accounts:
        if acct["status"] == "writtenOff":
            run["skipped"].append({"billingAccountId": acct["id"], "reason": "account written off"})
            continue
        if any(b for b in store.list("customerBill", billingAccountId=acct["id"], billType="cycle", period=body.period)):
            run["skipped"].append({"billingAccountId": acct["id"], "reason": "already billed for period"})
            continue
        products = [p for p in call("fulfillment", "GET", "/product", params={"billingAccountId": acct["id"]})
                    if p["status"] in ("active", "suspended") and parse_date(p["startDate"]) <= p_end]
        if not products:
            continue
        lines, sources = [], []
        boosters = [p for p in products if p["category"] == "addon" and period_of(p["startDate"]) == body.period]
        for p in products:
            po = call("catalog", "GET", f"/productOffering/{p['productOfferingId']}")
            # --- Recurring charges (Perform Rating on rental, prorated) ---
            for price in po["productOfferingPrice"]:
                if price["priceType"] != "recurring":
                    continue
                adv = [b for b in initial_bills if b.get("productOrderId") == p.get("productOrderId") and b.get("advancePeriod") == body.period]
                if adv:
                    lines.append(_line("recurring", f"{p['name']} - rental {body.period} (billed in advance on {adv[0]['id']})",
                                       1, "month", price["amount"], 0, p["id"], body.period, adv[0]["id"]))
                    continue
                start = max(parse_date(p["startDate"]), p_start)
                frac = ((p_end - start).days + 1) / days_in
                label = f"{p['name']} - rental {body.period}" + (f" (prorated {((p_end - start).days + 1)}/{days_in} days)" if frac < 1 else "")
                lines.append(_line("recurring", label, round(frac, 4), "month", price["amount"], price["amount"] * frac, p["id"], body.period))
                d = po.get("discount")   # Apply Rate Level Discounts
                if d and d["appliesTo"] == "recurring":
                    sp = parse_date(p["startDate"])
                    month_idx = (p_start.year - sp.year) * 12 + p_start.month - sp.month
                    if month_idx < d["months"]:
                        amt = -price["amount"] * frac * d["value"] / 100
                        lines.append(_line("discount", f"{d['name']} {d['value']}% (month {month_idx + 1} of {d['months']})",
                                           1, "month", amt, amt, p["id"], body.period))
            # --- Usage charges (rating against allowance) ---
            if p["category"] in ("mobile", "fiber"):
                s = call("usage", "GET", "/usageSummary", params={"productId": p["id"], "period": body.period})
                sources.append({"productId": p["id"], "period": body.period, "records": s["records"]})
                allow = dict(po.get("allowances", {}))
                if p["category"] == "mobile":
                    allow["data_gb"] = allow.get("data_gb", 0) + 20 * len(boosters)
                for utype, used in s["totals"].items():
                    rate = po.get("usageRates", {}).get(utype, 0)
                    included = allow.get(utype, 0 if utype == "voice_intl_min" else None)
                    billable = used if included == 0 else (0 if included is None else max(used - included, 0))
                    if billable > 0 and rate > 0:
                        lines.append(_line("usage", f"{p['name']} - {USAGE_LABEL[utype]} ({used:.1f} used, {included or 0} incl.)",
                                           billable, utype, rate, billable * rate, p["id"], body.period))
        bill = {"customerId": acct["customerId"], "billingAccountId": acct["id"], "billType": "cycle", "period": body.period,
                "billDate": (p_end + dt.timedelta(days=1)).isoformat(),
                "paymentDueDate": (p_end + dt.timedelta(days=1 + DUE_DAYS)).isoformat(),
                "billLines": lines, "usageSources": sources, "payments": [], "state": "new"}
        bill = _finalise(bill)
        if body.simulateException and not run["exceptions"]:
            bill["subTotal"] = money(bill["subTotal"] + 100)   # corrupted aggregation -> must be caught
        bill = store.insert("customerBill", bill, "INV")
        errs = _validate(bill)
        if errs:
            run["exceptions"].append({"billId": bill["id"], "errors": errs})
            store.update("customerBill", bill["id"], {"state": "onHold", "validationErrors": errs})
            publish("CustomerBillExceptionEvent", "billing", {"billId": bill["id"], "errors": errs})
        else:
            _distribute(bill)
        run["bills"].append(bill["id"])
    run["finishedAt"] = now_iso()
    store.insert("billRun", run)
    return run


def _distribute(bill):
    """Produce & Distribute Bill."""
    bill = store.update("customerBill", bill["id"], {"state": "sent", "validationErrors": [], "sentDate": now_iso()})
    _save_rates(bill)
    publish("CustomerBillStateChangeEvent", "billing", {"billId": bill["id"], "state": "sent", "amount": bill["amountDue"]})
    notify(bill["customerId"], f"Your bill for {bill.get('period', '')} is ready",
           f"Bill {bill['id']}: INR {bill['amountDue']} due by {bill['paymentDueDate']} "
           f"(one-time {bill['chargeSummary']['oneTime']}, recurring {bill['chargeSummary']['recurring']}, "
           f"usage {bill['chargeSummary']['usage']}, GST {bill['taxAmount']}).", "customerBill", bill["id"], "email")
    return bill


@app.post("/customerBill/{id}/reissue", tags=["TMF678"])
def reissue(id: str):
    """Resolve invoice exception [design control] -> recompute from source and re-validate."""
    bill = _get(id)
    if bill["state"] != "onHold":
        raise HTTPException(409, f"bill is {bill['state']}")
    for src in bill.get("usageSources", []):
        s = call("usage", "GET", "/usageSummary", params={"productId": src["productId"], "period": src["period"]})
        src["records"] = s["records"]
    bill = _finalise(bill)
    errs = _validate(bill)
    if errs:
        store.update("customerBill", id, {"validationErrors": errs})
        raise HTTPException(422, f"still invalid: {errs}")
    store.save("customerBill", bill)
    return _distribute(bill)


@app.post("/customerBill/{id}/validate", tags=["TMF678"])
def validate(id: str):
    bill = _get(id)
    return {"billId": id, "valid": not _validate(bill), "errors": _validate(bill)}


@app.get("/customerBill", tags=["TMF678"])
def list_bills(customerId: str | None = None, billingAccountId: str | None = None, state: str | None = None, billType: str | None = None):
    return list(reversed(store.list("customerBill", customerId=customerId, billingAccountId=billingAccountId, state=state, billType=billType)))


@app.get("/customerBill/{id}", tags=["TMF678"])
def get_bill(id: str):
    return _get(id)


def _get(id):
    b = store.get("customerBill", id)
    if not b:
        raise HTTPException(404, f"customerBill {id} not found")
    return b


class PayIn(BaseModel):
    amount: float
    paymentId: str


@app.post("/customerBill/{id}/applyPayment", tags=["TMF678"])
def apply_payment(id: str, body: PayIn):
    bill = _get(id)
    if bill["state"] in ("settled", "writtenOff"):
        raise HTTPException(409, f"bill is {bill['state']}")
    bill["payments"].append({"paymentId": body.paymentId, "amount": body.amount, "date": now_iso()})
    bill = _finalise(bill)
    bill["state"] = "settled" if bill["amountDue"] <= 0.009 else "partiallyPaid"
    store.save("customerBill", bill)
    publish("CustomerBillStateChangeEvent", "billing", {"billId": id, "state": bill["state"]})
    return bill


@app.patch("/customerBill/{id}", tags=["TMF678"])
def patch_bill(id: str, patch: dict):
    _get(id)
    b = store.update("customerBill", id, patch)
    publish("CustomerBillStateChangeEvent", "billing", {"billId": id, "state": b["state"]})
    return b


@app.get("/appliedCustomerBillingRate", tags=["TMF678"])
def list_rates(billId: str | None = None, billingAccountId: str | None = None):
    return store.list("appliedCustomerBillingRate", billId=billId, billingAccountId=billingAccountId)


@app.get("/billRun", tags=["TMF678"])
def list_runs():
    return list(reversed(store.list("billRun")))


# ---------------- Bill inquiry & adjustment ----------------
class InquiryIn(BaseModel):
    billId: str
    customerId: str
    description: str
    disputedAmount: float = 0
    troubleTicketId: str | None = None


@app.post("/billInquiry", tags=["TMF678-inquiry"], status_code=201)
def create_inquiry(body: InquiryIn):
    bill = _get(body.billId)
    q = store.insert("billInquiry", {**body.model_dump(), "billingAccountId": bill["billingAccountId"], "state": "acknowledged",
                                     "log": [{"time": now_iso(), "note": "Create Customer Bill Inquiry Report"}]}, "BIQ")
    publish("BillInquiryCreateEvent", "billing", {"inquiryId": q["id"], "billId": bill["id"]})
    return q


class AssessIn(BaseModel):
    adjustmentAmount: float = 0
    reason: str
    actor: str = "agent"


@app.post("/billInquiry/{id}/assess", tags=["TMF678-inquiry"])
def assess(id: str, body: AssessIn):
    """Assess Customer Bill Inquiry -> Adjustment needed? -> Authorize adjustment (auto up to limit, else human)."""
    q = store.get("billInquiry", id) or _nf("billInquiry", id)
    if q["state"] not in ("acknowledged", "inProgress"):
        raise HTTPException(409, f"inquiry is {q['state']}")
    if body.adjustmentAmount > 0:
        bill = _get(q["billId"])
        if q.get("disputedAmount") and body.adjustmentAmount > q["disputedAmount"] + 0.009:
            raise HTTPException(422, f"adjustment INR {body.adjustmentAmount} exceeds disputed amount INR {q['disputedAmount']}")
        if body.adjustmentAmount > bill["totalAmount"] + 0.009:
            raise HTTPException(422, f"adjustment INR {body.adjustmentAmount} exceeds bill total INR {bill['totalAmount']}")
    q["log"].append({"time": now_iso(), "note": f"Assessed by {body.actor}: {body.reason}"})
    q["assessment"] = body.model_dump()
    if body.adjustmentAmount <= 0:
        q["state"] = "resolved"
        q["resolution"] = f"No adjustment: {body.reason}"
        store.save("billInquiry", q)
        return _close_inquiry(q)
    # the auto limit is per bill, not per inquiry, so a large credit can't be split across several inquiries
    already = _auto_credited(q["billId"])
    if already + body.adjustmentAmount > ADJUSTMENT_AUTO_LIMIT and body.actor != "human":
        q["state"] = "pendingApproval"
        q["log"].append({"time": now_iso(), "note": f"Adjustment INR {body.adjustmentAmount} (INR {already} already auto-credited on this bill) "
                                                    f"exceeds auto limit {ADJUSTMENT_AUTO_LIMIT}; human approval required"})
        store.save("billInquiry", q)
        return q
    return _apply_adjustment(q, body.adjustmentAmount, body.actor)


def _auto_credited(bill_id):
    """Credits on a bill that were applied without a human approver."""
    total = 0.0
    for q in store.list("billInquiry", billId=bill_id):
        a = q.get("assessment") or {}
        if q["state"] in ("resolved", "closed") and a.get("adjustmentAmount", 0) > 0 \
                and not q.get("approvedBy") and a.get("actor") != "human":
            total += a["adjustmentAmount"]
    return money(total)


@app.post("/billInquiry/{id}/approve", tags=["TMF678-inquiry"])
def approve(id: str, approver: str = "billing-supervisor"):
    q = store.get("billInquiry", id) or _nf("billInquiry", id)
    if q["state"] != "pendingApproval":
        raise HTTPException(409, f"inquiry is {q['state']}")
    q["approvedBy"] = approver
    return _apply_adjustment(q, q["assessment"]["adjustmentAmount"], approver)


def _apply_adjustment(q, amount, actor):
    bill = _get(q["billId"])
    net = money(amount / (1 + GST_RATE))     # adjustment is GST-inclusive
    bill["billLines"].append(_line("adjustment", f"Adjustment for inquiry {q['id']}", 1, "each", -net, -net, ref=q["id"]))
    bill = _finalise(bill)
    if bill["state"] == "partiallyPaid" and bill["amountDue"] <= 0.009:
        bill["state"] = "settled"
    store.save("customerBill", bill)
    q["state"] = "resolved"
    q["resolution"] = f"Credit adjustment INR {amount} applied to {bill['id']} (authorized by {actor})"
    q["log"].append({"time": now_iso(), "note": "Authorize Customer Bill Invoice Adjustment: " + q["resolution"]})
    store.save("billInquiry", q)
    return _close_inquiry(q)


def _close_inquiry(q):
    q = store.update("billInquiry", q["id"], {"state": "closed", "closedDate": now_iso()})
    publish("BillInquiryStateChangeEvent", "billing", {"inquiryId": q["id"], "state": "closed"})
    notify(q["customerId"], "Bill query resolved", f"Your query on bill {q['billId']} is resolved: {q['resolution']}", "billInquiry", q["id"])
    if q.get("troubleTicketId"):
        try:
            call("trouble", "POST", f"/troubleTicket/{q['troubleTicketId']}/billingResolved", {"resolution": q["resolution"]})
        except Exception:
            pass
    return q


def _nf(kind, id):
    raise HTTPException(404, f"{kind} {id} not found")


@app.get("/billInquiry", tags=["TMF678-inquiry"])
def list_inquiries(customerId: str | None = None, state: str | None = None):
    return list(reversed(store.list("billInquiry", customerId=customerId, state=state)))


@app.get("/billInquiry/{id}", tags=["TMF678-inquiry"])
def get_inquiry(id: str):
    return store.get("billInquiry", id) or _nf("billInquiry", id)

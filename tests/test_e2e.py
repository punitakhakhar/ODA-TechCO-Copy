"""End-to-end journey tests (run against live services: `python run_all.py --reset` then `pytest -q tests`).
Each test maps to an eTOM flow from the supplied draw.io files."""
import os
import httpx
import pytest

GW = os.environ.get("ODA_GATEWAY", "http://127.0.0.1:8100/api")
c = httpx.Client(base_url=GW, timeout=60)


def api(method, path, **kw):
    r = c.request(method, path, **kw)
    assert r.status_code < 400, f"{method} {path} -> {r.status_code} {r.text}"
    return r.json()


@pytest.fixture(scope="module")
def customer():
    return api("POST", "/party/customer", json={"name": "Test Fiber User", "email": "t@example.com", "phone": "+91-9000000000",
                                                 "city": "Bengaluru", "pincode": "560034", "creditScore": 720})


def place_and_pay(cust_id, offering, **extra):
    o = api("POST", "/ordering/productOrder", json={"customerId": cust_id, "items": [{"productOfferingId": offering}], **extra})
    assert o["state"] == "pendingPayment", o
    bill = api("GET", f"/billing/customerBill/{o['initialBillId']}")
    assert bill["state"] == "sent" and bill["amountDue"] > 0
    api("POST", "/payment/payment", json={"billId": bill["id"], "method": "UPI"})
    return api("GET", f"/ordering/productOrder/{o['id']}"), bill


# ---------- Fulfillment / Order-to-Cash ----------
def test_order_to_activation_fiber(customer):
    order, bill = place_and_pay(customer["id"], "PO-FIB-599")
    # initial invoice = installation 1000 + rental 599 - 10% intro discount 59.9, +18% GST
    assert bill["subTotal"] == pytest.approx(1539.1)
    assert bill["totalAmount"] == pytest.approx(1816.14, abs=0.01)
    assert order["state"] == "completed"
    steps = [s["step"] for s in order["fulfillmentSteps"]]
    for s in ["Design Solution", "Issue Resource Orders", "Test Resource", "Test Service End-to-End", "Close Service Order"]:
        assert s in steps
    prod = api("GET", f"/fulfillment/product/{order['items'][0]['productId']}")
    assert prod["status"] == "active" and "OLT-PORT" in prod["characteristics"]


def test_feasibility_rejected():
    o = api("POST", "/ordering/productOrder", json={"customerId": "CUST-1003", "items": [{"productOfferingId": "PO-FIB-599"}]})
    assert o["state"] == "rejected" and "coverage" in o["fallout"]["reason"]


def test_credit_held():
    o = api("POST", "/ordering/productOrder", json={"customerId": "CUST-1003", "items": [{"productOfferingId": "PO-MOB-299"}]})
    assert o["state"] == "held" and o["fallout"]["step"] == "Authorize Credit"


def test_resource_fallout_and_retry():
    o = api("POST", "/ordering/productOrder", json={"customerId": "CUST-1002", "items": [{"productOfferingId": "PO-MOB-399"}],
                                                     "simulateFailure": "resourceTest"})
    api("POST", "/payment/payment", json={"billId": o["initialBillId"]})
    o = api("GET", f"/ordering/productOrder/{o['id']}")
    assert o["state"] == "held" and o["fallout"]["step"] == "Test Resource"
    o = api("POST", f"/ordering/productOrder/{o['id']}/retry")
    assert o["state"] == "completed"


# ---------- Billing: OTC / RC / usage, inquiry, payment, dunning, bad debt ----------
def test_bill_cycle_with_usage_and_inquiry(customer):
    prods = api("GET", "/fulfillment/product", params={"customerId": customer["id"]})
    pid = prods[0]["id"]
    period = prods[0]["startDate"][:7]
    api("POST", "/usage/usage/simulate", json={"productId": pid, "period": period, "profile": "heavy"})
    run = api("POST", "/billing/billRun", json={"period": period, "billingAccountId": customer["billingAccountId"]})
    bill = api("GET", f"/billing/customerBill/{run['bills'][0]}")
    assert bill["state"] == "sent"
    assert bill["chargeSummary"]["recurring"] == 0        # rental billed in advance on the initial invoice
    assert bill["chargeSummary"]["usage"] > 0              # heavy profile exceeds 1000 GB FUP
    # Next month: full rental (+ intro discount month 2) and usage
    y, m = map(int, period.split("-"))
    nxt = f"{y + (m == 12)}-{m % 12 + 1:02d}"
    api("POST", "/usage/usage/simulate", json={"productId": pid, "period": nxt, "profile": "normal"})
    run2 = api("POST", "/billing/billRun", json={"period": nxt, "billingAccountId": customer["billingAccountId"]})
    bill2 = api("GET", f"/billing/customerBill/{run2['bills'][0]}")
    assert bill2["chargeSummary"]["recurring"] == 599 and bill2["chargeSummary"]["discount"] == pytest.approx(-59.9)
    # Bill inquiry via billing ticket -> small adjustment auto-authorized -> ticket closed
    t = api("POST", "/trouble/troubleTicket", json={"customerId": customer["id"], "category": "billing", "billId": bill["id"],
                                                    "description": "Data overage looks wrong", "disputedAmount": 200})
    inq_id = t["relatedEntity"][0]["id"]
    api("POST", f"/billing/billInquiry/{inq_id}/assess", json={"adjustmentAmount": 200, "reason": "goodwill on overage"})
    assert api("GET", f"/trouble/troubleTicket/{t['id']}")["state"] == "closed"
    adj = api("GET", f"/billing/customerBill/{bill['id']}")
    assert adj["totalAmount"] == pytest.approx(bill["totalAmount"] - 200, abs=0.02)
    # Large adjustment requires human approval
    inq = api("POST", "/billing/billInquiry", json={"billId": bill["id"], "customerId": customer["id"], "description": "x", "disputedAmount": 900})
    inq = api("POST", f"/billing/billInquiry/{inq['id']}/assess", json={"adjustmentAmount": 900, "reason": "big"})
    assert inq["state"] == "pendingApproval"
    # Customer pays everything due (keeps this customer out of the dunning test)
    for b in api("GET", "/billing/customerBill", params={"customerId": customer["id"]}):
        if b["state"] in ("sent", "partiallyPaid"):
            p = api("POST", "/payment/payment", json={"billId": b["id"], "method": "card"})
            assert p["status"] == "succeeded"
    assert all(b["state"] == "settled" for b in api("GET", "/billing/customerBill", params={"customerId": customer["id"]}))


def test_invoice_validation_exception_and_reissue():
    cust = api("POST", "/party/customer", json={"name": "Val Test", "email": "v@example.com", "phone": "1", "pincode": "400001"})
    order, _ = place_and_pay(cust["id"], "PO-MOB-299")
    period = api("GET", "/fulfillment/product", params={"customerId": cust["id"]})[0]["startDate"][:7]
    run = api("POST", "/billing/billRun", json={"period": period, "billingAccountId": cust["billingAccountId"], "simulateException": True})
    assert run["exceptions"]
    bill = api("POST", f"/billing/customerBill/{run['exceptions'][0]['billId']}/reissue")
    assert bill["state"] == "sent"


def test_dunning_suspend_restore_and_bad_debt():
    cust = api("POST", "/party/customer", json={"name": "Late Payer", "email": "l@example.com", "phone": "2", "pincode": "560001"})
    place_and_pay(cust["id"], "PO-FIB-599")
    prod = api("GET", "/fulfillment/product", params={"customerId": cust["id"]})[0]
    period = prod["startDate"][:7]
    api("POST", "/usage/usage/simulate", json={"productId": prod["id"], "period": period, "profile": "heavy"})
    bill = api("GET", f"/billing/customerBill/{api('POST', '/billing/billRun', json={'period': period, 'billingAccountId': cust['billingAccountId']})['bills'][0]}")
    import datetime as dt
    due = dt.date.fromisoformat(bill["paymentDueDate"])
    r = api("POST", "/payment/collections/run", json={"asOf": str(due + dt.timedelta(days=3))})
    assert any(a["billId"] == bill["id"] and a["dunningLevel"] == 1 for a in r["actions"])
    api("POST", "/payment/collections/run", json={"asOf": str(due + dt.timedelta(days=20))})
    assert api("GET", f"/fulfillment/product/{prod['id']}")["status"] == "suspended"
    # assurance sees suspension as root cause
    t = api("POST", "/trouble/troubleTicket", json={"customerId": cust["id"], "productId": prod["id"], "category": "noService", "description": "internet down"})
    t = api("POST", f"/trouble/troubleTicket/{t['id']}/diagnose")
    assert t["diagnosis"]["rootCause"]["type"] == "account"
    # write-off path
    api("POST", "/payment/collections/run", json={"asOf": str(due + dt.timedelta(days=50))})
    assert api("GET", f"/billing/customerBill/{bill['id']}")["state"] == "writtenOff"
    assert api("GET", f"/party/billingAccount/{cust['billingAccountId']}")["status"] == "writtenOff"
    assert any(e["entryType"] == "badDebt" and e["reference"] == bill["id"] for e in api("GET", "/payment/ledger"))


# ---------- Assurance: T2R and P2S ----------
def test_trouble_to_resolve_and_problem_to_solution(customer):
    prod = api("GET", "/fulfillment/product", params={"customerId": customer["id"]})[0]
    for i in range(2):
        api("POST", "/trouble/alarm/simulate", json={"productId": prod["id"]})
        t = api("POST", "/trouble/troubleTicket", json={"customerId": customer["id"], "productId": prod["id"],
                                                        "category": "noService", "description": f"no internet #{i}"})
        t = api("POST", f"/trouble/troubleTicket/{t['id']}/diagnose")
        assert t["diagnosis"]["rootCause"]["type"] == "resource"
        t = api("POST", f"/trouble/troubleTicket/{t['id']}/resolve")
        assert t["state"] == "resolved"
        t = api("POST", f"/trouble/troubleTicket/{t['id']}/close", json={"rating": 5})
        assert t["state"] == "closed"
    notes = api("GET", "/interaction/notification", params={"customerId": customer["id"]})
    assert any("resolved" in n["subject"].lower() for n in notes)
    changes = api("GET", "/trouble/changeRequest", params={"state": "pendingApproval"})
    assert changes, "recurrence should open a P2S change request"
    cr = api("POST", f"/trouble/changeRequest/{changes[0]['id']}/decision", json={"approver": "change-manager", "approve": True})
    assert cr["state"] == "implemented"


# ---------- Agent guardrails enforced in code (not only in prompts) ----------
def _billed_customer(name, pincode="560001"):
    cust = api("POST", "/party/customer", json={"name": name, "email": "g@example.com", "phone": "3", "pincode": pincode})
    _, bill = place_and_pay(cust["id"], "PO-FIB-599")
    return cust, bill


def test_credit_cannot_exceed_disputed_amount():
    cust, bill = _billed_customer("Cap Test")
    q = api("POST", "/billing/billInquiry", json={"billId": bill["id"], "customerId": cust["id"], "description": "x", "disputedAmount": 100})
    r = c.post(f"/billing/billInquiry/{q['id']}/assess", json={"adjustmentAmount": 300, "reason": "too much"})
    assert r.status_code == 422
    assert api("GET", f"/billing/billInquiry/{q['id']}")["state"] == "acknowledged"


def test_auto_credit_limit_is_per_bill_not_per_inquiry():
    cust, bill = _billed_customer("Split Test")
    first = api("POST", "/billing/billInquiry", json={"billId": bill["id"], "customerId": cust["id"], "description": "a", "disputedAmount": 400})
    assert api("POST", f"/billing/billInquiry/{first['id']}/assess", json={"adjustmentAmount": 400, "reason": "goodwill"})["state"] == "closed"
    second = api("POST", "/billing/billInquiry", json={"billId": bill["id"], "customerId": cust["id"], "description": "b", "disputedAmount": 400})
    second = api("POST", f"/billing/billInquiry/{second['id']}/assess", json={"adjustmentAmount": 400, "reason": "goodwill"})
    assert second["state"] == "pendingApproval"     # 400 + 400 > 500 on the same bill


def test_order_fallout_retry_limited_to_one():
    o = api("POST", "/ordering/productOrder", json={"customerId": "CUST-1002", "items": [{"productOfferingId": "PO-MOB-399"}],
                                                     "simulateFailure": "resourceTest"})
    api("POST", "/payment/payment", json={"billId": o["initialBillId"]})
    api("POST", f"/ordering/productOrder/{o['id']}/retry")
    r = c.post(f"/ordering/productOrder/{o['id']}/retry")
    assert r.status_code == 409


def test_mcp_run_collections_requires_preview(monkeypatch):
    import json, datetime as dt
    from mcp_server import server
    as_of = str(dt.date(2000, 1, 1))   # before any due date, so the real run changes nothing
    server._previewed.discard(as_of)
    refused = json.loads(server.run_collections(as_of))
    assert refused["error"] == 412
    assert json.loads(server.preview_collections(as_of))["dryRun"] is True
    assert "actions" in json.loads(server.run_collections(as_of))

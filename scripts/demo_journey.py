"""Narrated end-to-end journey through all three domains (for workshops).
Run after `python run_all.py --reset`:   python scripts/demo_journey.py"""
import datetime as dt, json, os, sys
import httpx

c = httpx.Client(base_url=os.environ.get("ODA_GATEWAY", "http://127.0.0.1:8100/api"), timeout=60)


def call(m, p, body=None, **kw):
    r = c.request(m, p, json=body, **kw)
    r.raise_for_status()
    return r.json()


def say(title, detail=""):
    print(f"\n### {title}\n{detail}".rstrip())


CUST = "CUST-1001"   # Asha Rao, Bengaluru 560034
say("1. ORDER - customer buys Fiber Broadband 100 Mbps (₹599/month, ₹1000 installation)")
o = call("POST", "/ordering/productOrder", {"customerId": CUST, "items": [{"productOfferingId": "PO-FIB-599"}]})
print(f"order {o['id']} -> {o['state']}; milestones: {[m['step'] for m in o['milestones']]}")
inv = call("GET", f"/billing/customerBill/{o['initialBillId']}")
print(f"initial invoice {inv['id']}: " + "; ".join(f"{l['name']} {l['amount']}" for l in inv["billLines"]) + f"; GST {inv['taxAmount']}; total ₹{inv['totalAmount']}")

say("2. PAY initial invoice -> fulfillment starts automatically")
call("POST", "/payment/payment", {"billId": inv["id"], "method": "UPI"})
o = call("GET", f"/ordering/productOrder/{o['id']}")
print(f"order -> {o['state']}")
for s in o["fulfillmentSteps"]:
    print(f"   [{s['lane']}] {s['step']}: {s['detail']}")
prod = o["items"][0]["productId"]

say("3. Second customer buys Mobile 399 + Data Booster; resource test fails -> fallout -> retry")
o2 = call("POST", "/ordering/productOrder", {"customerId": "CUST-1002", "items": [{"productOfferingId": "PO-MOB-399"}], "simulateFailure": "resourceTest"})
call("POST", "/payment/payment", {"billId": o2["initialBillId"]})
o2 = call("GET", f"/ordering/productOrder/{o2['id']}")
print(f"order {o2['id']} -> {o2['state']} ({o2['fallout']['reason']})")
o2 = call("POST", f"/ordering/productOrder/{o2['id']}/retry")
print(f"after fallout management -> {o2['state']}")
o3 = call("POST", "/ordering/productOrder", {"customerId": "CUST-1002", "items": [{"productOfferingId": "PO-DATA-149"}]})
call("POST", "/payment/payment", {"billId": o3["initialBillId"]})
print(f"data booster order {o3['id']} -> {call('GET', f'/ordering/productOrder/{o3[chr(105)+chr(100)]}')['state']}")

say("4. Fallouts at the front door: no coverage / low credit score (Rahul, CUST-1003)")
for po in ("PO-FIB-599", "PO-MOB-299"):
    r = call("POST", "/ordering/productOrder", {"customerId": "CUST-1003", "items": [{"productOfferingId": po}]})
    print(f"{po}: {r['state']} - {r['fallout']['reason']}")

say("5. USAGE + BILL CYCLE - this month and next month")
period = dt.date.today().strftime("%Y-%m")
y, m = map(int, period.split("-"))
nxt = f"{y + (m == 12)}-{m % 12 + 1:02d}"
for p in call("GET", "/fulfillment/product", params={"status": "active"}):
    if p["category"] != "addon":
        for per, prof in ((period, "heavy"), (nxt, "normal")):
            call("POST", "/usage/usage/simulate", {"productId": p["id"], "period": per, "profile": prof})
for per in (period, nxt):
    run = call("POST", "/billing/billRun", {"period": per})
    print(f"bill run {per}: {len(run['bills'])} bills, {len(run['exceptions'])} exceptions")
for b in call("GET", "/billing/customerBill", params={"billType": "cycle"}):
    cs = b["chargeSummary"]
    print(f"  {b['id']} {b['customerId']} {b['period']}: one-time {cs['oneTime']} | recurring {cs['recurring']} | usage {cs['usage']} | "
          f"discount {cs['discount']} | GST {b['taxAmount']} | total ₹{b['totalAmount']} due {b['paymentDueDate']}")

say("6. BILL DISPUTE - Asha queries usage charges; ₹200 goodwill credit (auto-authorised, < ₹500)")
b1 = [b for b in call("GET", "/billing/customerBill", params={"customerId": CUST, "billType": "cycle"}) if b["period"] == period][0]
t = call("POST", "/trouble/troubleTicket", {"customerId": CUST, "category": "billing", "billId": b1["id"], "description": "Overage too high", "disputedAmount": 200})
q = call("POST", f"/billing/billInquiry/{t['relatedEntity'][0]['id']}/assess", {"adjustmentAmount": 200, "reason": "goodwill"})
print(f"inquiry {q['id']} -> {q['state']}: {q['resolution']}; ticket {t['id']} -> {call('GET', f'/trouble/troubleTicket/{t[chr(105)+chr(100)]}')['state']}")

say("7. PAYMENT - Asha pays everything")
for b in call("GET", "/billing/customerBill", params={"customerId": CUST}):
    if b["state"] in ("sent", "partiallyPaid"):
        p = call("POST", "/payment/payment", {"billId": b["id"], "method": "card"})
        print(f"  paid {b['id']} ₹{p['amount']}")

say("8. COLLECTIONS - Vikram (CUST-1002) never pays: reminder -> suspension -> bad debt")
vb = [b for b in call("GET", "/billing/customerBill", params={"customerId": "CUST-1002", "billType": "cycle"}) if b["period"] == period][0]
due = dt.date.fromisoformat(vb["paymentDueDate"])
for days in (5, 20, 50):
    r = call("POST", "/payment/collections/run", {"asOf": str(due + dt.timedelta(days=days))})
    acts = [a for a in r["actions"] if a["customerId"] == "CUST-1002" and "already" not in a["action"]]
    print(f"  as of {due + dt.timedelta(days=days)}: " + ("; ".join(f"{a['billId']} {a['daysOverdue']}d -> {a['action']}" for a in acts) or "no new action"))
print(f"  account status: {call('GET', '/party/billingAccount/BA-1002')['status']}; bad debt ledger: "
      f"₹{sum(e['amount'] for e in call('GET', '/payment/ledger') if e['entryType'] == 'badDebt')}")

say("9. ASSURANCE - fibre port fails for Asha; she raises a ticket; diagnose -> fix -> verify -> notify -> close")
call("POST", "/trouble/alarm/simulate", {"productId": prod})
t = call("POST", "/trouble/troubleTicket", {"customerId": CUST, "productId": prod, "category": "noService", "description": "Internet down"})
t = call("POST", f"/trouble/troubleTicket/{t['id']}/diagnose")
print(f"  {t['id']} root cause: {t['diagnosis']['rootCause']['summary']}")
t = call("POST", f"/trouble/troubleTicket/{t['id']}/resolve")
print(f"  -> {t['state']}: {t['resolution']}")
t = call("POST", f"/trouble/troubleTicket/{t['id']}/close", {"rating": 5})
for w in t["workflow"]:
    print(f"   [{w['lane']}] {w['step']}: {w['detail']}")

say("10. P2S - same port fails again -> recurring problem -> change request waits for HUMAN approval")
call("POST", "/trouble/alarm/simulate", {"productId": prod})
t = call("POST", "/trouble/troubleTicket", {"customerId": CUST, "productId": prod, "category": "noService", "description": "Down again"})
call("POST", f"/trouble/troubleTicket/{t['id']}/resolve")
call("POST", f"/trouble/troubleTicket/{t['id']}/close", {})
for cr in call("GET", "/trouble/changeRequest"):
    print(f"  {cr['id']} {cr['state']}: {cr['description']} (risk {cr['risk']}, rollback: {cr['rollbackPlan']})")

say("11. CRM inbox for Asha")
for n in reversed(call("GET", "/interaction/notification", params={"customerId": CUST})):
    print(f"  [{n['channel']}] {n['subject']}: {n['message']}")

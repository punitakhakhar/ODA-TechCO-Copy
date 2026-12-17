"""Create open work for the three agents (run after demo_journey.py or on a fresh reset)."""
import datetime as dt, os
import httpx

c = httpx.Client(base_url=os.environ.get("ODA_GATEWAY", "http://127.0.0.1:8100/api"), timeout=60)
j = lambda m, p, b=None, **k: c.request(m, p, json=b, **k).raise_for_status().json()

cust = j("POST", "/party/customer", {"name": "Meera Iyer", "email": "meera@example.com", "phone": "+91-9800000004", "city": "Mumbai", "pincode": "400001", "creditScore": 735})
o = j("POST", "/ordering/productOrder", {"customerId": cust["id"], "items": [{"productOfferingId": "PO-FIB-999"}], "simulateFailure": "serviceTest"})
j("POST", "/payment/payment", {"billId": o["initialBillId"]})
print("fulfillment work: held order", o["id"])

m = j("POST", "/ordering/productOrder", {"customerId": cust["id"], "items": [{"productOfferingId": "PO-MOB-299"}]})
j("POST", "/payment/payment", {"billId": m["initialBillId"]})
mob = j("GET", f"/ordering/productOrder/{m['id']}")["items"][0]["productId"]
res = [r for r in j("GET", f"/fulfillment/product/{mob}")["resources"] if r["type"] == "SIM"][0]
a = j("POST", "/trouble/alarm", {"resourceId": res["id"], "severity": "critical", "probableCause": "authenticationFailure",
                                 "specificProblem": "HSS profile out of sync", "createDegradationReport": True})
print("assurance work: network degradation ticket", a.get("troubleTicketId"))

period = dt.date.today().strftime("%Y-%m")
j("POST", "/usage/usage/simulate", {"productId": mob, "period": period, "profile": "heavy"})
run = j("POST", "/billing/billRun", {"period": period, "billingAccountId": cust["billingAccountId"], "simulateException": True})
print("billing work: invoice exception", run["exceptions"])
for b in j("GET", "/billing/customerBill", params={"customerId": "CUST-1001", "billType": "cycle"})[:1]:
    q = j("POST", "/billing/billInquiry", {"billId": b["id"], "customerId": "CUST-1001", "description": "Charged for data I did not use", "disputedAmount": 350})
    print("billing work: bill inquiry", q["id"])

"""TMFC002 Product Order Capture & Validation + TMFC003 Product Order Delivery Orchestration - TMF622.
eTOM (Customer Management lane of 01_fulfillment.drawio):
  Customer order received -> Determine Customer Order Feasibility -> Authorize Credit -> Issue Customer Orders
  -> (initial invoice + payment, Order-to-Cash) -> Track & Manage Customer Order Handling -> Complete / Notify / Close.
SID ABE: Customer Order (ProductOrder, ProductOrderItem)."""
from fastapi import HTTPException
from pydantic import BaseModel
from common.app import create_app
from common.client import call, notify, publish
from common.util import now_iso

MAX_FALLOUT_RETRIES = 1   # one automatic retry of a technical fallout; after that a human decides

app, store = create_app("ordering", "Product Order Capture & Orchestration", "TMFC002/TMFC003", ["TMF622"])


class ItemIn(BaseModel):
    productOfferingId: str
    action: str = "add"


class OrderIn(BaseModel):
    customerId: str
    items: list[ItemIn]
    pincode: str | None = None
    channel: str = "self-care portal"
    simulateFailure: str | None = None   # demo only: "resourceTest" | "serviceTest"


def _m(order, step, status="completed", detail=""):
    order.setdefault("milestones", []).append({"step": step, "lane": "Customer Management", "status": status,
                                               "detail": detail, "time": now_iso()})


def _set(order, state, event=True):
    order["state"] = state
    store.save("productOrder", order)
    if event:
        publish("ProductOrderStateChangeEvent", "ordering", {"productOrderId": order["id"], "state": state,
                                                             "customerId": order["customerId"]})
    return order


@app.post("/productOrder", tags=["TMF622"], status_code=201)
def create_order(body: OrderIn):
    cust = call("party", "GET", f"/customer/{body.customerId}")
    pincode = body.pincode or cust["address"]["pincode"]
    items = []
    for i, it in enumerate(body.items, 1):
        po = call("catalog", "GET", f"/productOffering/{it.productOfferingId}")
        otc = sum(p["amount"] for p in po["productOfferingPrice"] if p["priceType"] == "oneTime")
        rc = sum(p["amount"] for p in po["productOfferingPrice"] if p["priceType"] == "recurring")
        items.append({"id": str(i), "action": it.action, "productOfferingId": po["id"], "name": po["name"],
                      "oneTimePrice": otc, "recurringPrice": rc, "state": "acknowledged"})
    order = store.insert("productOrder", {
        "customerId": cust["id"], "customerName": cust["name"], "billingAccountId": cust["billingAccountId"],
        "pincode": pincode, "channel": body.channel, "items": items, "state": "acknowledged",
        "simulateFailure": body.simulateFailure, "milestones": []}, "ORD")
    _m(order, "Customer order received", detail=f"{len(items)} item(s) via {body.channel}")

    # Determine Customer Order Feasibility (TMF645)
    for it in items:
        q = call("fulfillment", "POST", "/serviceQualification",
                 {"customerId": cust["id"], "productOfferingId": it["productOfferingId"], "pincode": pincode})
        if q["qualificationResult"] != "qualified":
            _m(order, "Determine Customer Order Feasibility", "failed", q["reason"])
            _m(order, "Manage Order Fallout", detail="Order not accepted")
            order["fallout"] = {"step": "Feasibility", "reason": q["reason"]}
            _set(order, "rejected")
            notify(cust["id"], "Order not accepted", f"Sorry, we could not accept order {order['id']}: {q['reason']}.",
                   "productOrder", order["id"])
            return order
    _m(order, "Determine Customer Order Feasibility", detail="all items serviceable")

    # Authorize Credit
    exposure = sum(i["oneTimePrice"] + i["recurringPrice"] for i in items)
    cc = call("party", "POST", "/creditCheck", {"customerId": cust["id"], "amount": exposure})
    if not cc["approved"]:
        _m(order, "Authorize Credit", "failed", "; ".join(cc["reasons"]))
        _m(order, "Manage Order Fallout", detail="Order held or declined")
        order["fallout"] = {"step": "Authorize Credit", "reason": "; ".join(cc["reasons"])}
        _set(order, "held")
        notify(cust["id"], "Order on hold", f"Order {order['id']} is on hold: credit not authorized ({'; '.join(cc['reasons'])}).",
               "productOrder", order["id"])
        return order
    _m(order, "Authorize Credit", detail=f"approved for INR {exposure}")

    # Issue Customer Orders + Order-to-Cash: initial invoice (one-time + first month advance rental)
    bill = call("billing", "POST", "/customerBill/initial", {
        "productOrderId": order["id"], "customerId": cust["id"], "billingAccountId": cust["billingAccountId"],
        "items": [{"productOfferingId": i["productOfferingId"]} for i in items]})
    order["initialBillId"] = bill["id"]
    _m(order, "Issue Customer Orders", detail=f"initial invoice {bill['id']} for INR {bill['amountDue']}")
    _set(order, "pendingPayment")
    notify(cust["id"], "Order received - payment due",
           f"Thanks! Order {order['id']} is confirmed. Please pay invoice {bill['id']} (INR {bill['amountDue']}) to start installation.",
           "customerBill", bill["id"])
    return order


@app.post("/productOrder/{id}/paymentConfirmed", tags=["TMF622"])
def payment_confirmed(id: str, body: dict | None = None):
    """Called by Payment Management once the initial invoice is settled -> start delivery orchestration."""
    order = _get(id)
    if order["state"] != "pendingPayment":
        return order
    _m(order, "Payment received", detail=(body or {}).get("paymentId", ""))
    _set(order, "inProgress")
    return _orchestrate(order)


def _orchestrate(order):
    _m(order, "Track & Manage Customer Order Handling", detail="service order issued to TMFC007")
    so = call("fulfillment", "POST", "/serviceOrder", {
        "productOrderId": order["id"], "customerId": order["customerId"], "billingAccountId": order["billingAccountId"],
        "pincode": order["pincode"], "simulateFailure": order.get("simulateFailure"),
        "items": [{"orderItemId": i["id"], "productOfferingId": i["productOfferingId"]} for i in order["items"]]})
    return _apply_so(order, so)


def _apply_so(order, so):
    order["serviceOrderId"] = so["id"]
    order["fulfillmentSteps"] = so["steps"]
    if so["state"] == "held":
        order["fallout"] = so["fallout"]
        _m(order, "Manage Order Fallout", "failed", f"{so['fallout']['step']}: {so['fallout']['reason']}")
        _set(order, "held")
        notify(order["customerId"], "Installation delayed",
               f"We hit a technical issue on order {order['id']} ({so['fallout']['reason']}). Our team is fixing it.",
               "productOrder", order["id"])
        return order
    for it, soi in zip(order["items"], so["items"]):
        it["state"] = "completed"
        it["productId"] = soi.get("productId")
    order["fallout"] = None
    _m(order, "Complete Customer Order", detail=", ".join(i["productId"] for i in order["items"]))
    _m(order, "Notify Customer")
    _m(order, "Close Customer Order")
    order["completionDate"] = now_iso()
    _set(order, "completed")
    notify(order["customerId"], "Your service is active",
           f"Order {order['id']} is complete. Active: {', '.join(i['name'] for i in order['items'])}.", "productOrder", order["id"])
    return order


@app.post("/productOrder/{id}/retry", tags=["TMF622"])
def retry(id: str):
    """Manage Order Fallout -> remediation and resume (used by ops console and Fulfillment agent)."""
    order = _get(id)
    if order["state"] != "held" or not order.get("serviceOrderId"):
        raise HTTPException(409, f"order {id} is {order['state']}; only fulfillment fallouts can be retried")
    if order.get("falloutRetries", 0) >= MAX_FALLOUT_RETRIES:
        raise HTTPException(409, f"order {id} already retried {order['falloutRetries']} time(s); needs a human (cancel or escalate)")
    order["falloutRetries"] = order.get("falloutRetries", 0) + 1
    _m(order, "Manage Order Fallout", detail="remediation + retry requested")
    so = call("fulfillment", "POST", f"/serviceOrder/{order['serviceOrderId']}/retry")
    order["state"] = "inProgress"
    return _apply_so(order, so)


@app.post("/productOrder/{id}/cancel", tags=["TMF622"])
def cancel(id: str):
    order = _get(id)
    if order["state"] in ("completed", "cancelled"):
        raise HTTPException(409, f"order is {order['state']}")
    _m(order, "Order cancelled")
    return _set(order, "cancelled")


def _get(id):
    o = store.get("productOrder", id)
    if not o:
        raise HTTPException(404, f"productOrder {id} not found")
    return o


@app.get("/productOrder", tags=["TMF622"])
def list_orders(customerId: str | None = None, state: str | None = None):
    return list(reversed(store.list("productOrder", customerId=customerId, state=state)))


@app.get("/productOrder/{id}", tags=["TMF622"])
def get_order(id: str):
    return _get(id)

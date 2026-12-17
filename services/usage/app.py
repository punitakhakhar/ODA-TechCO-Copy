"""TMFC040 Product Usage Management - TMF635 Usage.
eTOM: Mediate Billing Events -> Enrich Billing Events -> Guide Billing Events (03_billing_invoice.drawio).
SID ABE: Product Usage / Service Usage."""
import datetime as dt
import random
from fastapi import HTTPException
from pydantic import BaseModel
from common.app import create_app
from common.client import call, publish
from common.util import parse_date, period_bounds, today

app, store = create_app("usage", "Product Usage Management", "TMFC040", ["TMF635"])
UNITS = {"data_gb": "GB", "voice_local_min": "min", "voice_intl_min": "min", "sms": "msg"}


class UsageIn(BaseModel):
    productId: str
    usageType: str
    quantity: float
    usageDate: str | None = None


def _mediate_enrich(u: dict) -> dict:
    """Mediation (validate/normalise) + enrichment (attach customer/account/offering) + guiding (to account)."""
    if u["usageType"] not in UNITS:
        raise HTTPException(422, f"unknown usageType {u['usageType']}")
    if u["quantity"] < 0:
        raise HTTPException(422, "negative quantity")
    p = call("fulfillment", "GET", f"/product/{u['productId']}")
    u.update({"unit": UNITS[u["usageType"]], "customerId": p["customerId"], "billingAccountId": p["billingAccountId"],
              "productOfferingId": p["productOfferingId"], "status": "guided", "period": (u.get("usageDate") or today().isoformat())[:7]})
    u.setdefault("usageDate", today().isoformat())
    return u


@app.post("/usage", tags=["TMF635"], status_code=201)
def create_usage(body: UsageIn):
    u = store.insert("usage", _mediate_enrich(body.model_dump()), "USG")
    publish("UsageCreateEvent", "usage", {"usageId": u["id"], "productId": u["productId"]})
    return u


class SimIn(BaseModel):
    productId: str
    period: str               # YYYY-MM
    profile: str = "normal"   # light | normal | heavy (heavy -> overage)


@app.post("/usage/simulate", tags=["TMF635"])
def simulate(body: SimIn):
    """Generates a month of network usage records (CDR/IPDR) for a product - demo data feed."""
    p = call("fulfillment", "GET", f"/product/{body.productId}")
    start, end = period_bounds(body.period)
    po = call("catalog", "GET", f"/productOffering/{p['productOfferingId']}")
    # profile = share of the plan's data allowance consumed in the active part of the period (heavy -> overage)
    factor = {"light": 0.4, "normal": 0.75, "heavy": 1.3}[body.profile]
    rnd = random.Random(f"{body.productId}{body.period}{body.profile}")
    first = max(start, parse_date(p["startDate"]))     # no usage before activation
    if first > end:
        return {"productId": p["id"], "period": body.period, "recordsCreated": 0}
    active_days = (end - first).days + 1
    daily_gb = po.get("allowances", {}).get("data_gb", 30) * factor / active_days
    created = 0
    for d in range(active_days):
        date = (first + dt.timedelta(days=d)).isoformat()
        recs = [("data_gb", daily_gb * rnd.uniform(0.7, 1.3))]
        if p["category"] == "mobile":
            recs += [("voice_local_min", rnd.randint(10, 60)), ("sms", rnd.randint(0, 6))]
            if rnd.random() < 0.15 * factor:
                recs.append(("voice_intl_min", rnd.randint(3, 25)))
        elif rnd.random() < 0.05:
            recs.append(("voice_intl_min", rnd.randint(5, 30)))
        for t, q in recs:
            store.insert("usage", _mediate_enrich({"productId": p["id"], "usageType": t, "quantity": round(q, 3), "usageDate": date}), "USG")
            created += 1
    publish("UsageBatchEvent", "usage", {"productId": p["id"], "period": body.period, "records": created})
    return {"productId": p["id"], "period": body.period, "recordsCreated": created}


@app.get("/usage", tags=["TMF635"])
def list_usage(productId: str | None = None, period: str | None = None, billingAccountId: str | None = None, limit: int = 500):
    return store.list("usage", productId=productId, period=period, billingAccountId=billingAccountId)[-limit:]


@app.get("/usageSummary", tags=["TMF677"])
def summary(productId: str, period: str):
    recs = store.list("usage", productId=productId, period=period)
    agg = {}
    for r in recs:
        agg[r["usageType"]] = round(agg.get(r["usageType"], 0) + r["quantity"], 3)
    return {"productId": productId, "period": period, "records": len(recs), "totals": agg}

"""TMFC028 Party Management + TMFC024 Billing Account Management.
TMF632 Party, TMF629 Customer, TMF666 Account. SID ABEs: Party, Customer, Customer Account.
Also provides credit authorization used by 'Authorize Credit' (eTOM 1.1.1.5.x)."""
from fastapi import HTTPException
from pydantic import BaseModel
from common.app import create_app
from common.client import publish
from common.util import new_id

SEED = [
    {"id": "CUST-1001", "name": "Asha Rao", "email": "asha.rao@example.com", "phone": "+91-9800000001",
     "address": {"street": "12 MG Road", "city": "Bengaluru", "pincode": "560034"}, "creditScore": 760, "segment": "consumer"},
    {"id": "CUST-1002", "name": "Vikram Singh", "email": "vikram.singh@example.com", "phone": "+91-9800000002",
     "address": {"street": "5 Marine Drive", "city": "Mumbai", "pincode": "400001"}, "creditScore": 690, "segment": "consumer"},
    {"id": "CUST-1003", "name": "Rahul Mehta", "email": "rahul.mehta@example.com", "phone": "+91-9800000003",
     "address": {"street": "88 Lake View", "city": "Shillong", "pincode": "793001"}, "creditScore": 540, "segment": "consumer"},
]


def _create(store, c: dict) -> dict:
    cust = store.insert("customer", {**c, "status": "active", "kycStatus": "verified"}, "CUST")
    acct = store.insert("billingAccount", {
        "id": "BA-" + cust["id"].split("-", 1)[1], "customerId": cust["id"], "name": f"{cust['name']} - billing",
        "billCycleDay": 1, "paymentMethod": c.get("paymentMethod", "UPI"), "autopay": False,
        "status": "active", "creditLimit": 5000 if cust.get("creditScore", 650) >= 650 else 1500, "currency": "INR"})
    cust["billingAccountId"] = acct["id"]
    return store.update("customer", cust["id"], {"billingAccountId": acct["id"]})


def seed(store):
    if store.count("customer") == 0:
        for c in SEED:
            _create(store, c)


app, store = create_app("party", "Party & Billing Account Management", "TMFC028/TMFC024", ["TMF632", "TMF629", "TMF666"], seed)


class CustomerIn(BaseModel):
    name: str
    email: str
    phone: str
    street: str = ""
    city: str = ""
    pincode: str
    creditScore: int = 700
    paymentMethod: str = "UPI"


@app.post("/customer", tags=["TMF629"], status_code=201)
def create_customer(body: CustomerIn):
    c = _create(store, {"name": body.name, "email": body.email, "phone": body.phone, "creditScore": body.creditScore,
                        "paymentMethod": body.paymentMethod, "segment": "consumer",
                        "address": {"street": body.street, "city": body.city, "pincode": body.pincode}})
    publish("CustomerCreateEvent", "party", {"customerId": c["id"]})
    return c


@app.get("/customer", tags=["TMF629"])
def list_customers():
    return store.list("customer")


@app.get("/customer/{id}", tags=["TMF629"])
def get_customer(id: str):
    c = store.get("customer", id)
    if not c:
        raise HTTPException(404, f"customer {id} not found")
    c["billingAccount"] = store.get("billingAccount", c["billingAccountId"])
    return c


@app.get("/billingAccount", tags=["TMF666"])
def list_accounts(customerId: str | None = None, status: str | None = None):
    return store.list("billingAccount", customerId=customerId, status=status)


@app.get("/billingAccount/{id}", tags=["TMF666"])
def get_account(id: str):
    a = store.get("billingAccount", id)
    if not a:
        raise HTTPException(404, f"billingAccount {id} not found")
    return a


@app.patch("/billingAccount/{id}", tags=["TMF666"])
def patch_account(id: str, patch: dict):
    a = store.update("billingAccount", id, patch)
    if not a:
        raise HTTPException(404, f"billingAccount {id} not found")
    publish("BillingAccountAttributeValueChangeEvent", "party", {"billingAccountId": id, "patch": patch})
    return a


class CreditCheck(BaseModel):
    customerId: str
    amount: float


@app.post("/creditCheck", tags=["credit"])
def credit_check(body: CreditCheck):
    """Authorize Credit: score threshold, account standing, exposure vs credit limit."""
    c = store.get("customer", body.customerId)
    if not c:
        raise HTTPException(404, "customer not found")
    acct = store.get("billingAccount", c["billingAccountId"])
    reasons = []
    if c.get("creditScore", 0) < 600:
        reasons.append(f"credit score {c['creditScore']} below 600")
    if acct["status"] in ("collection", "writtenOff"):
        reasons.append(f"billing account in status '{acct['status']}'")
    if body.amount > acct["creditLimit"]:
        reasons.append(f"order value {body.amount} exceeds credit limit {acct['creditLimit']}")
    res = {"id": new_id("CRD"), "customerId": body.customerId, "amount": body.amount,
           "approved": not reasons, "reasons": reasons, "creditScore": c.get("creditScore")}
    store.insert("creditCheck", res)
    return res

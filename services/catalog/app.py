"""TMFC001 Product Catalog Management - TMF620 Product Catalog.
SID ABEs: Product Offering, Product Offering Price, Product Specification."""
from fastapi import HTTPException
from common.app import create_app

OFFERINGS = [
    {
        "id": "PO-MOB-299", "name": "Mobile Postpaid 299", "category": "mobile", "lifecycleStatus": "Launched",
        "description": "30 GB data, unlimited local calls, 3000 SMS per month",
        "productSpecification": {"id": "PS-MOBILE", "name": "Mobile Voice & Data",
                                 "cfs": "CFS-MOBILE-VOICE-DATA", "rfs": ["RFS-SIM", "RFS-HSS-PROFILE", "RFS-PCRF-POLICY"]},
        "productOfferingPrice": [
            {"name": "SIM activation", "priceType": "oneTime", "amount": 99},
            {"name": "Monthly rental", "priceType": "recurring", "recurringChargePeriod": "month", "amount": 299},
        ],
        "allowances": {"data_gb": 30, "voice_local_min": None, "sms": 3000},
        "usageRates": {"data_gb": 10.0, "voice_intl_min": 6.0, "sms": 1.0, "voice_local_min": 0.0},
        "discount": None,
    },
    {
        "id": "PO-MOB-399", "name": "Mobile Postpaid 399", "category": "mobile", "lifecycleStatus": "Launched",
        "description": "75 GB data, unlimited local calls, 3000 SMS, OTT bundle",
        "productSpecification": {"id": "PS-MOBILE", "name": "Mobile Voice & Data",
                                 "cfs": "CFS-MOBILE-VOICE-DATA", "rfs": ["RFS-SIM", "RFS-HSS-PROFILE", "RFS-PCRF-POLICY"]},
        "productOfferingPrice": [
            {"name": "SIM activation", "priceType": "oneTime", "amount": 99},
            {"name": "Monthly rental", "priceType": "recurring", "recurringChargePeriod": "month", "amount": 399},
        ],
        "allowances": {"data_gb": 75, "voice_local_min": None, "sms": 3000},
        "usageRates": {"data_gb": 8.0, "voice_intl_min": 5.0, "sms": 1.0, "voice_local_min": 0.0},
        "discount": None,
    },
    {
        "id": "PO-FIB-599", "name": "Fiber Broadband 100 Mbps", "category": "fiber", "lifecycleStatus": "Launched",
        "description": "100 Mbps unlimited* (1000 GB FUP), free Wi-Fi router. Intro offer: 10% off rental for 3 months",
        "productSpecification": {"id": "PS-FIBER", "name": "FTTH Internet",
                                 "cfs": "CFS-FTTH-INTERNET", "rfs": ["RFS-OLT-PORT", "RFS-ONT", "RFS-BNG-SESSION"]},
        "productOfferingPrice": [
            {"name": "Installation charge", "priceType": "oneTime", "amount": 1000},
            {"name": "Monthly rental", "priceType": "recurring", "recurringChargePeriod": "month", "amount": 599},
        ],
        "allowances": {"data_gb": 1000},
        "usageRates": {"data_gb": 5.0},
        "discount": {"name": "Intro offer", "type": "percent", "value": 10, "appliesTo": "recurring", "months": 3},
    },
    {
        "id": "PO-FIB-999", "name": "Fiber Broadband 300 Mbps + OTT", "category": "fiber", "lifecycleStatus": "Launched",
        "description": "300 Mbps, 3300 GB FUP, OTT bundle, landline with unlimited local calls",
        "productSpecification": {"id": "PS-FIBER", "name": "FTTH Internet",
                                 "cfs": "CFS-FTTH-INTERNET", "rfs": ["RFS-OLT-PORT", "RFS-ONT", "RFS-BNG-SESSION"]},
        "productOfferingPrice": [
            {"name": "Installation charge", "priceType": "oneTime", "amount": 1500},
            {"name": "Monthly rental", "priceType": "recurring", "recurringChargePeriod": "month", "amount": 999},
        ],
        "allowances": {"data_gb": 3300, "voice_local_min": None},
        "usageRates": {"data_gb": 3.0, "voice_intl_min": 4.0},
        "discount": None,
    },
    {
        "id": "PO-DATA-149", "name": "Data Booster 20 GB", "category": "addon", "lifecycleStatus": "Launched",
        "description": "Add-on: extra 20 GB for the current bill cycle. Needs an active mobile plan",
        "productSpecification": {"id": "PS-DATA-ADDON", "name": "Data Add-on", "cfs": "CFS-DATA-ADDON", "rfs": ["RFS-PCRF-POLICY"]},
        "productOfferingPrice": [{"name": "Data booster", "priceType": "oneTime", "amount": 149}],
        "allowances": {"data_gb": 20},
        "usageRates": {},
        "discount": None,
        "prerequisiteCategory": "mobile",
    },
]


def seed(store):
    if store.count("productOffering") == 0:
        for o in OFFERINGS:
            store.insert("productOffering", o)


app, store = create_app("catalog", "Product Catalog Management", "TMFC001", ["TMF620"], seed)


@app.get("/productOffering", tags=["TMF620"])
def list_offerings(category: str | None = None):
    return store.list("productOffering", category=category)


@app.get("/productOffering/{id}", tags=["TMF620"])
def get_offering(id: str):
    o = store.get("productOffering", id)
    if not o:
        raise HTTPException(404, f"productOffering {id} not found")
    return o

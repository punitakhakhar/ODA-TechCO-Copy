"""Service & Resource fulfillment + inventories.
ODA components (collapsed into one deployable for the demo; split along the routers in production):
  TMFC009 Service Qualification  - TMF645  (feasibility)
  TMFC007 Service Order Mgmt     - TMF641  (design, allocate parameters, issue/close service order)
  TMFC011 Resource Order Mgmt    - TMF652  (allocate & install, configure & activate, test resource)
  TMFC005 Product Inventory      - TMF637
  TMFC008 Service Inventory      - TMF638
  TMFC012 Resource Inventory     - TMF639
  TMFC055 Service Test Mgmt      - TMF653
  TMFC062 Resource Config & Act. - TMF702 (reset / reconfigure used by assurance)
eTOM: 1.1.1 Fulfillment flow from 01_fulfillment.drawio (Service + Resource Operations lanes)."""
import random
from fastapi import HTTPException
from pydantic import BaseModel
from common.app import create_app
from common.client import call, publish
from common.util import new_id, now_iso, today

FIBER_PINCODES = {"560034": "OLT-BLR-KOR-01", "560001": "OLT-BLR-MG-01", "400001": "OLT-MUM-FORT-01",
                  "110001": "OLT-DEL-CP-01", "560099": "OLT-BLR-EC-02"}
OLT_CAPACITY = 16

app, store = create_app("fulfillment", "Service & Resource Order Management + Inventories",
                        "TMFC007/TMFC011/TMFC005/TMFC008/TMFC012/TMFC055/TMFC009",
                        ["TMF645", "TMF641", "TMF652", "TMF637", "TMF638", "TMF639", "TMF653"])


# ---------------- TMF645 Service Qualification ----------------
class QualIn(BaseModel):
    customerId: str
    productOfferingId: str
    pincode: str


@app.post("/serviceQualification", tags=["TMF645"])
def qualify(body: QualIn):
    po = call("catalog", "GET", f"/productOffering/{body.productOfferingId}")
    ok, reason = True, "serviceable"
    if po["category"] == "fiber":
        olt = FIBER_PINCODES.get(body.pincode)
        if not olt:
            ok, reason = False, f"no FTTH coverage at pincode {body.pincode}"
        else:
            used = len([r for r in store.list("resource", type="OLT-PORT") if r.get("olt") == olt and r["status"] != "released"])
            if used >= OLT_CAPACITY:
                ok, reason = False, f"no free ports on {olt}"
    elif po.get("prerequisiteCategory"):
        active = [p for p in store.list("product", customerId=body.customerId, status="active")
                  if p.get("category") == po["prerequisiteCategory"]]
        if not active:
            ok, reason = False, f"requires an active {po['prerequisiteCategory']} plan"
    q = store.insert("serviceQualification", {"customerId": body.customerId, "productOfferingId": body.productOfferingId,
                                              "pincode": body.pincode, "qualificationResult": "qualified" if ok else "unqualified",
                                              "reason": reason}, "SQ")
    return q


# ---------------- TMF641 / TMF652 Service & Resource ordering ----------------
class SOItem(BaseModel):
    orderItemId: str
    productOfferingId: str


class SOIn(BaseModel):
    productOrderId: str
    customerId: str
    billingAccountId: str
    pincode: str
    items: list[SOItem]
    simulateFailure: str | None = None   # "resourceTest" | "serviceTest" (demo fallout)


def _step(so, name, lane, status="completed", detail=""):
    so["steps"].append({"step": name, "lane": lane, "status": status, "detail": detail, "time": now_iso()})


def _allocate_resources(po, pincode, customer_id):
    spec = po["productSpecification"]
    res = []
    if po["category"] == "fiber":
        olt = FIBER_PINCODES[pincode]
        port_no = len(store.list("resource", type="OLT-PORT")) + 1
        res.append(store.insert("resource", {"type": "OLT-PORT", "name": f"{olt}/1/{port_no}", "olt": olt, "pincode": pincode,
                                             "status": "reserved", "operationalState": "enable", "customerId": customer_id}, "RES"))
        res.append(store.insert("resource", {"type": "ONT", "name": f"ONT-{random.randint(100000, 999999)}", "status": "reserved",
                                             "operationalState": "enable", "customerId": customer_id}, "RES"))
        res.append(store.insert("resource", {"type": "IP-ADDRESS", "name": f"100.64.{random.randint(1, 254)}.{random.randint(1, 254)}",
                                             "status": "reserved", "operationalState": "enable", "customerId": customer_id}, "RES"))
    elif po["category"] == "mobile":
        res.append(store.insert("resource", {"type": "SIM", "name": f"8991{random.randint(10**14, 10**15 - 1)}", "status": "reserved",
                                             "operationalState": "enable", "customerId": customer_id}, "RES"))
        res.append(store.insert("resource", {"type": "MSISDN", "name": f"+91-9{random.randint(100000000, 999999999)}",
                                             "status": "reserved", "operationalState": "enable", "customerId": customer_id}, "RES"))
    else:
        res.append(store.insert("resource", {"type": "PCRF-POLICY", "name": f"BOOST-{random.randint(1000, 9999)}",
                                             "status": "reserved", "operationalState": "enable", "customerId": customer_id}, "RES"))
    return res


def _run_service_order(so: dict, failure: str | None):
    """Executes the Service Operations + Resource Operations lanes of the fulfillment flow."""
    for it in so["items"]:
        if it.get("state") == "completed":
            continue
        po = call("catalog", "GET", f"/productOffering/{it['productOfferingId']}")
        spec = po["productSpecification"]
        lane_s, lane_r = "Service Operations", "Resource Operations"
        if not it.get("resourceIds"):
            _step(so, "Design Solution", lane_s, detail=f"{spec['cfs']} realised by {', '.join(spec['rfs'])}")
            resources = _allocate_resources(po, so["pincode"], so["customerId"])
            it["resourceIds"] = [r["id"] for r in resources]
            _step(so, "Allocate Specific Service Parameters to Services", lane_s,
                  detail=", ".join(f"{r['type']}={r['name']}" for r in resources))
            _step(so, "Issue Service Orders", lane_s, detail=f"service order item for {spec['cfs']}")
            ro = store.insert("resourceOrder", {"serviceOrderId": so["id"], "resourceIds": it["resourceIds"], "state": "inProgress"}, "RO")
            it["resourceOrderId"] = ro["id"]
            _step(so, "Issue Resource Orders", lane_r, detail=ro["id"])
            for rid in it["resourceIds"]:
                store.update("resource", rid, {"status": "installed"})
            _step(so, "Allocate & Install Resource", lane_r, detail=("field engineer visit + ONT install" if po["category"] == "fiber" else "SIM dispatched"))
            for rid in it["resourceIds"]:
                store.update("resource", rid, {"status": "active"})
            _step(so, "Configure & Activate Resource", lane_r, detail="TMF702 activation sent to network")
        # Test resource
        if failure == "resourceTest":
            store.update("resource", it["resourceIds"][0], {"operationalState": "disable"})
            _step(so, "Test Resource", lane_r, "failed", "loss of signal on first resource - remediation required")
            store.update("resourceOrder", it["resourceOrderId"], {"state": "held"})
            it["state"] = "fallout"
            so["state"] = "held"
            so["fallout"] = {"step": "Test Resource", "reason": "Resource test failed (loss of signal)", "remediation": "reset resource and retry"}
            return so
        _step(so, "Test Resource", lane_r, detail="all resource tests passed")
        store.update("resourceOrder", it["resourceOrderId"], {"state": "completed"})
        _step(so, "Close Resource Order", lane_r, detail=it["resourceOrderId"])
        svc = store.insert("service", {"name": spec["cfs"], "customerId": so["customerId"], "state": "active",
                                       "supportingResourceIds": it["resourceIds"], "rfs": spec["rfs"]}, "SVC")
        it["serviceId"] = svc["id"]
        _step(so, "Implement Configure & Activate Service", lane_s, detail=svc["id"])
        if failure == "serviceTest":
            _step(so, "Test Service End-to-End", lane_s, "failed", "end-to-end throughput test failed")
            it["state"] = "fallout"
            so["state"] = "held"
            so["fallout"] = {"step": "Test Service End-to-End", "reason": "Service test failed", "remediation": "reprovision service and retry"}
            return so
        _step(so, "Test Service End-to-End", lane_s, detail="E2E test passed")
        resources = [store.get("resource", r) for r in it["resourceIds"]]
        chars = {r["type"]: r["name"] for r in resources}
        prod = store.insert("product", {
            "name": po["name"], "productOfferingId": po["id"], "category": po["category"], "customerId": so["customerId"],
            "billingAccountId": so["billingAccountId"], "productOrderId": so["productOrderId"], "status": "active",
            "startDate": today().isoformat(), "serviceIds": [svc["id"]], "resourceIds": it["resourceIds"],
            "characteristics": chars, "pincode": so["pincode"]}, "PRD")
        store.update("service", svc["id"], {"productId": prod["id"]})
        for rid in it["resourceIds"]:
            store.update("resource", rid, {"productId": prod["id"], "serviceId": svc["id"]})
        it["productId"] = prod["id"]
        it["state"] = "completed"
    _step(so, "Close Service Order", "Service Operations", detail=so["id"])
    so["state"] = "completed"
    so["fallout"] = None
    return so


@app.post("/serviceOrder", tags=["TMF641"], status_code=201)
def create_service_order(body: SOIn):
    so = store.insert("serviceOrder", {**body.model_dump(exclude={"simulateFailure", "items"}),
                                       "items": [i.model_dump() for i in body.items], "state": "inProgress", "steps": [],
                                       "attempts": 1}, "SO")
    so = _run_service_order(so, body.simulateFailure)
    store.save("serviceOrder", so)
    publish("ServiceOrderStateChangeEvent", "fulfillment", {"serviceOrderId": so["id"], "state": so["state"]})
    return so


@app.post("/serviceOrder/{id}/retry", tags=["TMF641"])
def retry_service_order(id: str):
    """Manage Order Fallout: remediate (reset faulty resources) then resume from the failed step."""
    so = store.get("serviceOrder", id)
    if not so:
        raise HTTPException(404, "serviceOrder not found")
    if so["state"] != "held":
        raise HTTPException(409, f"serviceOrder is {so['state']}, only held orders can be retried")
    for it in so["items"]:
        for rid in it.get("resourceIds", []):
            store.update("resource", rid, {"operationalState": "enable"})
    _step(so, "Manage Order Fallout", "Customer Management", detail=f"remediation applied: {so['fallout']['remediation']}")
    so["attempts"] = so.get("attempts", 1) + 1
    so = _run_service_order(so, None)
    store.save("serviceOrder", so)
    publish("ServiceOrderStateChangeEvent", "fulfillment", {"serviceOrderId": so["id"], "state": so["state"]})
    return so


@app.get("/serviceOrder", tags=["TMF641"])
def list_service_orders(state: str | None = None, productOrderId: str | None = None):
    return store.list("serviceOrder", state=state, productOrderId=productOrderId)


@app.get("/serviceOrder/{id}", tags=["TMF641"])
def get_service_order(id: str):
    return store.get("serviceOrder", id) or _404("serviceOrder", id)


@app.get("/resourceOrder", tags=["TMF652"])
def list_resource_orders(state: str | None = None):
    return store.list("resourceOrder", state=state)


def _404(kind, id):
    raise HTTPException(404, f"{kind} {id} not found")


# ---------------- TMF637 / TMF638 / TMF639 inventories ----------------
@app.get("/product", tags=["TMF637"])
def list_products(customerId: str | None = None, billingAccountId: str | None = None, status: str | None = None):
    return store.list("product", customerId=customerId, billingAccountId=billingAccountId, status=status)


@app.get("/product/{id}", tags=["TMF637"])
def get_product(id: str):
    p = store.get("product", id) or _404("product", id)
    p["services"] = [store.get("service", s) for s in p.get("serviceIds", [])]
    p["resources"] = [store.get("resource", r) for r in p.get("resourceIds", [])]
    return p


class StatusIn(BaseModel):
    status: str   # active | suspended | terminated
    reason: str = ""


@app.patch("/product/{id}", tags=["TMF637"])
def set_product_status(id: str, body: StatusIn):
    p = store.get("product", id) or _404("product", id)
    p = store.update("product", id, {"status": body.status, "statusReason": body.reason})
    svc_state = {"active": "active", "suspended": "inactive", "terminated": "terminated"}[body.status]
    for s in p.get("serviceIds", []):
        store.update("service", s, {"state": svc_state})
    publish("ProductStateChangeEvent", "fulfillment", {"productId": id, "status": body.status, "reason": body.reason})
    return p


@app.get("/service", tags=["TMF638"])
def list_services(customerId: str | None = None):
    return store.list("service", customerId=customerId)


@app.post("/service/{id}/reprovision", tags=["TMF638"])
def reprovision_service(id: str):
    s = store.get("service", id) or _404("service", id)
    return store.update("service", id, {"state": "active", "configIssue": None, "lastReprovisioned": now_iso()})


@app.patch("/service/{id}", tags=["TMF638"])
def patch_service(id: str, patch: dict):
    return store.update("service", id, patch) or _404("service", id)


@app.get("/resource", tags=["TMF639"])
def list_resources(type: str | None = None, customerId: str | None = None):
    return store.list("resource", type=type, customerId=customerId)


@app.get("/resource/{id}", tags=["TMF639"])
def get_resource(id: str):
    return store.get("resource", id) or _404("resource", id)


@app.patch("/resource/{id}", tags=["TMF639"])
def patch_resource(id: str, patch: dict):
    r = store.update("resource", id, patch) or _404("resource", id)
    publish("ResourceAttributeValueChangeEvent", "fulfillment", {"resourceId": id, "patch": patch})
    return r


@app.post("/resource/{id}/reset", tags=["TMF702"])
def reset_resource(id: str):
    """Correct & Resolve Resource Trouble: remote reset / reconfigure."""
    store.get("resource", id) or _404("resource", id)
    return store.update("resource", id, {"operationalState": "enable", "lastReset": now_iso()})


# ---------------- TMF653 Service Test ----------------
class TestIn(BaseModel):
    productId: str


@app.post("/serviceTest", tags=["TMF653"])
def service_test(body: TestIn):
    p = store.get("product", body.productId) or _404("product", body.productId)
    results = []
    for rid in p.get("resourceIds", []):
        r = store.get("resource", rid)
        results.append({"resourceId": rid, "type": r["type"], "name": r["name"], "operationalState": r["operationalState"],
                        "result": "pass" if r["operationalState"] == "enable" else "fail"})
    svc_issues = [s for s in (store.get("service", x) for x in p.get("serviceIds", [])) if s.get("configIssue")]
    for s in svc_issues:
        results.append({"serviceId": s["id"], "type": "service-config", "result": "fail", "detail": s["configIssue"]})
    if p["status"] != "active":
        results.append({"type": "product-status", "result": "fail", "detail": f"product is {p['status']}"})
    t = store.insert("serviceTest", {"productId": p["id"], "results": results,
                                     "overall": "pass" if all(x["result"] == "pass" for x in results) else "fail"}, "TST")
    return t

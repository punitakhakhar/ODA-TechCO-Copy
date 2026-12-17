"""Assurance: Trouble-to-Resolve (T2R) and Problem-to-Solution (P2S).
Components (08_ODA_T2R_P2S_component_design.drawio):
  T2R case coordination      - TMF621 Trouble Ticket (customer problem / degradation report)
  TMFC043 Fault Management   - TMF642 Alarm, TMF656 Service Problem (+ resource trouble)
  TMFC055 Service Test       - TMF653 (called on fulfillment deployable)
  TMFC062 Resource Config    - TMF702 reset (called on fulfillment deployable)
  P2S root-cause & change    - Problem + TMF655 Change Request, human approval gate (GUARDRAIL)
eTOM flow: 02_assurance.drawio. SID ABEs: Customer Problem, Service Problem, Resource Trouble, Trouble Ticket."""
import datetime as dt
from fastapi import HTTPException
from pydantic import BaseModel
from common.app import create_app
from common.client import call, notify, publish
from common.util import now, now_iso, period_of, today

app, store = create_app("trouble", "Trouble Ticket, Fault & Problem Management", "T2R/TMFC043/P2S",
                        ["TMF621", "TMF642", "TMF656", "TMF655"])
RECURRENCE_THRESHOLD = 2     # resource troubles on the same resource within 30 days -> P2S problem
KEY_RESOURCE = {"fiber": "OLT-PORT", "mobile": "SIM", "addon": "PCRF-POLICY"}


def _log(t, step, lane, detail=""):
    t.setdefault("workflow", []).append({"step": step, "lane": lane, "detail": detail, "time": now_iso()})


def _nf(kind, id):
    raise HTTPException(404, f"{kind} {id} not found")


# ---------------- TMF642 Alarm (Fault Management) ----------------
class AlarmIn(BaseModel):
    resourceId: str
    severity: str = "critical"            # critical | major | minor
    probableCause: str = "lossOfSignal"
    specificProblem: str = "LOS on PON port"
    createDegradationReport: bool = True  # network-detected path (Customer reported? = No)


@app.post("/alarm", tags=["TMF642"], status_code=201)
def raise_alarm(body: AlarmIn):
    r = call("fulfillment", "GET", f"/resource/{body.resourceId}")
    call("fulfillment", "PATCH", f"/resource/{r['id']}", {"operationalState": "disable" if body.severity == "critical" else "degraded"})
    a = store.insert("alarm", {**body.model_dump(), "resourceName": r["name"], "productId": r.get("productId"),
                               "customerId": r.get("customerId"), "state": "raised", "raisedTime": now_iso()}, "ALM")
    publish("AlarmCreateEvent", "trouble", {"alarmId": a["id"], "resourceId": r["id"], "severity": body.severity})
    if body.createDegradationReport and r.get("productId"):
        t = _new_ticket(r["customerId"], r["productId"], "noService" if body.severity == "critical" else "slowSpeed",
                        f"Network alarm {a['id']}: {body.specificProblem} on {r['name']}", "network", customer_reported=False)
        store.update("alarm", a["id"], {"troubleTicketId": t["id"]})
        a["troubleTicketId"] = t["id"]
    return a


class SimAlarm(BaseModel):
    productId: str
    severity: str = "critical"


@app.post("/alarm/simulate", tags=["TMF642"], status_code=201)
def simulate_alarm(body: SimAlarm):
    """Demo helper: break the key resource of a customer's product (e.g. OLT port for fiber)."""
    p = call("fulfillment", "GET", f"/product/{body.productId}")
    res = next((r for r in p["resources"] if r["type"] == KEY_RESOURCE.get(p["category"])), p["resources"][0])
    cause = {"OLT-PORT": ("lossOfSignal", "LOS on PON port"), "SIM": ("authenticationFailure", "HSS profile out of sync"),
             "PCRF-POLICY": ("configurationError", "policy not applied")}.get(res["type"], ("equipmentFailure", "unknown"))
    return raise_alarm(AlarmIn(resourceId=res["id"], severity=body.severity, probableCause=cause[0], specificProblem=cause[1],
                               createDegradationReport=False))


@app.get("/alarm", tags=["TMF642"])
def list_alarms(state: str | None = None, productId: str | None = None):
    return list(reversed(store.list("alarm", state=state, productId=productId)))


# ---------------- TMF621 Trouble Ticket ----------------
class TicketIn(BaseModel):
    customerId: str
    category: str                      # noService | slowSpeed | billing | other
    description: str
    productId: str | None = None
    billId: str | None = None
    disputedAmount: float = 0
    channel: str = "self-care portal"


def _new_ticket(customer_id, product_id, category, description, channel, customer_reported=True, bill_id=None, disputed=0):
    t = {"customerId": customer_id, "productId": product_id, "category": category, "description": description,
         "channel": channel, "ticketType": "customerProblem" if customer_reported else "serviceDegradationReport",
         "customerReported": customer_reported, "state": "acknowledged", "severity": "major" if category == "noService" else "minor",
         "attempts": 0, "workflow": [], "relatedEntity": []}
    if customer_reported:
        _log(t, "Create Customer Problem Report", "Customer Management", f"via {channel}: {description}")
    else:
        _log(t, "Create Service Performance Degradation Report", "Service Operations", description)
    t = store.insert("troubleTicket", t, "TT")
    if category == "billing":
        if not bill_id:
            raise HTTPException(422, "billId is required for billing tickets")
        inq = call("billing", "POST", "/billInquiry", {"billId": bill_id, "customerId": customer_id, "description": description,
                                                      "disputedAmount": disputed, "troubleTicketId": t["id"]})
        t["relatedEntity"].append({"type": "billInquiry", "id": inq["id"]})
        t["state"] = "inProgress"
        _log(t, "Create Customer Bill Inquiry Report", "Customer Management", f"routed to billing as {inq['id']}")
    else:
        if not product_id:
            raise HTTPException(422, "productId is required for service tickets")
        sp = store.insert("serviceProblem", {"troubleTicketId": t["id"], "productId": product_id, "customerId": customer_id,
                                             "state": "submitted", "originatorParty": "customer" if customer_reported else "network"}, "SP")
        t["relatedEntity"].append({"type": "serviceProblem", "id": sp["id"]})
        t["serviceProblemId"] = sp["id"]
        _log(t, "Create Service Trouble Report", "Service Operations", sp["id"])
        _log(t, "Track & Manage Service Problem", "Service Operations", "queued for diagnosis")
    store.save("troubleTicket", t)
    publish("TroubleTicketCreateEvent", "trouble", {"troubleTicketId": t["id"], "category": category, "customerId": customer_id})
    if customer_reported:
        notify(customer_id, "We've received your complaint", f"Ticket {t['id']} ({category}) is open. We'll keep you posted.",
               "troubleTicket", t["id"], "sms")
    return t


@app.post("/troubleTicket", tags=["TMF621"], status_code=201)
def create_ticket(body: TicketIn):
    call("party", "GET", f"/customer/{body.customerId}")
    return _new_ticket(body.customerId, body.productId, body.category, body.description, body.channel,
                       True, body.billId, body.disputedAmount)


@app.get("/troubleTicket", tags=["TMF621"])
def list_tickets(customerId: str | None = None, state: str | None = None, category: str | None = None):
    return list(reversed(store.list("troubleTicket", customerId=customerId, state=state, category=category)))


@app.get("/troubleTicket/{id}", tags=["TMF621"])
def get_ticket(id: str):
    return store.get("troubleTicket", id) or _nf("troubleTicket", id)


@app.post("/troubleTicket/{id}/diagnose", tags=["TMF621"])
def diagnose(id: str):
    """Diagnose Service Problem: inventory + alarms + service test + usage -> root cause."""
    t = get_ticket(id)
    if t["category"] == "billing":
        raise HTTPException(409, "billing tickets are handled by the bill inquiry process")
    if t["state"] in ("resolved", "closed"):
        raise HTTPException(409, f"ticket is {t['state']}")
    p = call("fulfillment", "GET", f"/product/{t['productId']}")
    test = call("fulfillment", "POST", "/serviceTest", {"productId": p["id"]})
    rids = set(p.get("resourceIds", []))
    alarms = [a for a in store.list("alarm", state="raised") if a["resourceId"] in rids]
    evidence = {"productStatus": p["status"], "serviceTest": test["overall"], "testId": test["id"],
                "activeAlarms": [a["id"] for a in alarms]}
    if p["status"] in ("suspended", "terminated"):
        cause = {"type": "account", "summary": f"Service {p['status']}: {p.get('statusReason', 'non-payment')}",
                 "fix": "customer must clear overdue bill; services resume automatically"}
    elif alarms:
        a = alarms[0]
        cause = {"type": "resource", "resourceId": a["resourceId"], "resourceName": a["resourceName"], "alarmId": a["id"],
                 "summary": f"{a['probableCause']} on {a['resourceName']} ({a['specificProblem']})", "fix": "remote reset of resource"}
    elif test["overall"] == "fail":
        bad = next(r for r in test["results"] if r["result"] == "fail")
        if bad.get("resourceId"):
            cause = {"type": "resource", "resourceId": bad["resourceId"], "resourceName": bad["name"],
                     "summary": f"{bad['type']} {bad['name']} operationally {bad['operationalState']}", "fix": "remote reset of resource"}
        else:
            cause = {"type": "service", "serviceId": bad.get("serviceId"), "summary": bad.get("detail", "service config"), "fix": "reprovision service"}
    elif t["category"] == "slowSpeed" and p["category"] in ("mobile", "fiber"):
        s = call("usage", "GET", "/usageSummary", params={"productId": p["id"], "period": period_of(today())})
        po = call("catalog", "GET", f"/productOffering/{p['productOfferingId']}")
        used, allow = s["totals"].get("data_gb", 0), po["allowances"].get("data_gb", 0)
        if allow and used > allow:
            cause = {"type": "policy", "summary": f"Fair-usage limit reached ({used:.0f} of {allow} GB)", "fix": "offer Data Booster / plan upgrade"}
        else:
            cause = {"type": "none", "summary": "No fault found; line and service tests pass", "fix": "line refresh + monitor"}
    else:
        cause = {"type": "none", "summary": "No fault found; line and service tests pass", "fix": "line refresh + monitor"}
    t["diagnosis"] = {"rootCause": cause, "evidence": evidence, "time": now_iso()}
    t["state"] = "inProgress"
    _log(t, "Diagnose Service Problem", "Service Operations", f"{cause['type']}: {cause['summary']}")
    store.save("troubleTicket", t)
    if t.get("serviceProblemId"):
        store.update("serviceProblem", t["serviceProblemId"], {"state": "inProgress", "rootCause": cause})
    return t


@app.post("/troubleTicket/{id}/resolve", tags=["TMF621"])
def resolve(id: str):
    """Correct & Resolve (resource/service) -> Monitor/Analyze quality (service test) -> Service restored?"""
    t = get_ticket(id)
    if "diagnosis" not in t:
        t = diagnose(id)
    if t["state"] in ("resolved", "closed"):
        raise HTTPException(409, f"ticket is {t['state']}")
    cause = t["diagnosis"]["rootCause"]
    t["attempts"] = t.get("attempts", 0) + 1
    if cause["type"] == "account":
        t["state"] = "pending"
        t["statusChangeReason"] = "awaiting customer payment"
        _log(t, "Track & Manage Service Problem", "Service Operations", "pending: " + cause["fix"])
        store.save("troubleTicket", t)
        notify(t["customerId"], "Update on your complaint", f"Ticket {t['id']}: {cause['summary']}. {cause['fix']}.", "troubleTicket", t["id"])
        return t
    if cause["type"] == "resource":
        rt = store.insert("resourceTrouble", {"troubleTicketId": t["id"], "resourceId": cause["resourceId"],
                                              "resourceName": cause["resourceName"], "state": "inProgress", "cause": cause["summary"]}, "RT")
        _log(t, "Create Resource Trouble Report", "Resource Operations", rt["id"])
        _log(t, "Localize Resource Trouble", "Resource Operations", cause["resourceName"])
        call("fulfillment", "POST", f"/resource/{cause['resourceId']}/reset")
        for a in store.list("alarm", state="raised"):
            if a["resourceId"] == cause["resourceId"]:
                store.update("alarm", a["id"], {"state": "cleared", "clearedTime": now_iso()})
        _log(t, "Correct & Resolve Resource Trouble", "Resource Operations", "TMF702 remote reset executed, alarm cleared")
        store.update("resourceTrouble", rt["id"], {"state": "closed"})
        _log(t, "Close Resource Trouble Report", "Resource Operations", rt["id"])
        t["resourceTroubleId"] = rt["id"]
    elif cause["type"] == "service":
        call("fulfillment", "POST", f"/service/{cause['serviceId']}/reprovision")
        _log(t, "Correct & Resolve Service Problem", "Service Operations", "service reprovisioned")
    else:
        _log(t, "Correct & Resolve Service Problem", "Service Operations", cause["fix"])
    test = call("fulfillment", "POST", "/serviceTest", {"productId": t["productId"]})
    _log(t, "Monitor Service Quality", "Service Operations", f"service test {test['id']}")
    _log(t, "Analyze Service Quality", "Service Operations", f"result: {test['overall']}")
    if test["overall"] != "pass":
        t["state"] = "inProgress" if t["attempts"] < 2 else "pending"
        if t["state"] == "pending":
            t["statusChangeReason"] = "escalated to field engineering"
        _log(t, "Track & Manage Service Problem", "Service Operations", "not restored - " + ("retry" if t["attempts"] < 2 else "escalated"))
        t.pop("diagnosis", None)
        store.save("troubleTicket", t)
        return t
    t["resolution"] = f"{cause['summary']} -> {cause['fix']}. Service test passed."
    t["state"] = "resolved"
    t["resolutionDate"] = now_iso()
    _log(t, "Report Service Problem", "Service Operations", t["resolution"])
    _log(t, "Close Service Trouble Report", "Service Operations", t.get("serviceProblemId", ""))
    if t.get("serviceProblemId"):
        store.update("serviceProblem", t["serviceProblemId"], {"state": "resolved", "resolution": t["resolution"]})
    if t["customerReported"]:
        _log(t, "Correct & Recover Customer Problem", "Customer Management", "customer informed")
    store.save("troubleTicket", t)
    publish("TroubleTicketResolvedEvent", "trouble", {"troubleTicketId": t["id"], "resolution": t["resolution"]})
    notify(t["customerId"], "Your issue is resolved", f"Ticket {t['id']}: {t['resolution']} Reply if the problem persists.",
           "troubleTicket", t["id"], "sms")
    if cause["type"] == "resource":
        _p2s_check(cause["resourceId"], cause["resourceName"])
    return t


class CloseIn(BaseModel):
    feedback: str | None = None
    rating: int | None = None


@app.post("/troubleTicket/{id}/close", tags=["TMF621"])
def close(id: str, body: CloseIn | None = None):
    t = get_ticket(id)
    if t["state"] != "resolved":
        raise HTTPException(409, f"ticket is {t['state']}; resolve it first")
    t["state"] = "closed"
    t["closedDate"] = now_iso()
    if body:
        t["customerFeedback"] = body.model_dump()
    _log(t, "Close Customer Problem Report" if t["customerReported"] else "Close Service Performance Degradation Report",
         "Customer Management", "assurance case closed")
    store.save("troubleTicket", t)
    publish("TroubleTicketStateChangeEvent", "trouble", {"troubleTicketId": id, "state": "closed"})
    notify(t["customerId"], "Ticket closed", f"Ticket {id} is closed. Thank you for your patience.", "troubleTicket", id)
    return t


@app.post("/troubleTicket/{id}/billingResolved", tags=["TMF621"])
def billing_resolved(id: str, body: dict):
    t = get_ticket(id)
    t.update({"state": "resolved", "resolution": body.get("resolution"), "resolutionDate": now_iso()})
    _log(t, "Track & Manage Customer Bill Inquiry Resolution", "Customer Management", body.get("resolution", ""))
    store.save("troubleTicket", t)
    return close(id)


# ---------------- P2S: problem & change ----------------
def _p2s_check(resource_id, resource_name):
    since = (now() - dt.timedelta(days=30)).isoformat()
    hits = [r for r in store.list("resourceTrouble", resourceId=resource_id) if r["createdDate"] >= since]
    if len(hits) < RECURRENCE_THRESHOLD:
        return None
    if any(p for p in store.list("problem", resourceId=resource_id) if p["state"] != "closed"):
        return None
    prob = store.insert("problem", {"resourceId": resource_id, "resourceName": resource_name, "state": "rootCauseIdentified",
                                    "occurrences": len(hits), "relatedTroubles": [h["id"] for h in hits],
                                    "rootCause": f"Recurring faults on {resource_name}: likely degraded optics/firmware"}, "PRB")
    cr = store.insert("changeRequest", {"problemId": prob["id"], "resourceId": resource_id, "state": "pendingApproval",
                                        "description": f"Replace optics + upgrade firmware on {resource_name}",
                                        "risk": "medium", "rollbackPlan": "swap back to previous card; restore config backup",
                                        "window": "02:00-04:00 next night", "impact": "~5 min outage on one PON port"}, "CHG")
    store.update("problem", prob["id"], {"changeRequestId": cr["id"]})
    publish("ProblemCreateEvent", "trouble", {"problemId": prob["id"], "changeRequestId": cr["id"]})
    return prob


@app.get("/problem", tags=["P2S"])
def list_problems(state: str | None = None):
    return list(reversed(store.list("problem", state=state)))


@app.get("/changeRequest", tags=["TMF655"])
def list_changes(state: str | None = None):
    return list(reversed(store.list("changeRequest", state=state)))


class ApproveIn(BaseModel):
    approver: str
    approve: bool = True
    comment: str = ""


@app.post("/changeRequest/{id}/decision", tags=["TMF655"])
def decide(id: str, body: ApproveIn):
    """Change authority / HUMAN approval gate. Agents are not allowed to call this (enforced in MCP server)."""
    cr = store.get("changeRequest", id) or _nf("changeRequest", id)
    if cr["state"] != "pendingApproval":
        raise HTTPException(409, f"change is {cr['state']}")
    if not body.approve:
        store.update("problem", cr["problemId"], {"state": "deferred"})
        return store.update("changeRequest", id, {"state": "rejected", "approver": body.approver, "comment": body.comment})
    call("fulfillment", "PATCH", f"/resource/{cr['resourceId']}", {"operationalState": "enable", "firmware": "v2.4.1", "opticsReplaced": now_iso()})
    cr = store.update("changeRequest", id, {"state": "implemented", "approver": body.approver, "comment": body.comment, "implementedDate": now_iso()})
    store.update("problem", cr["problemId"], {"state": "closed", "resolution": "durable fix implemented; post-change monitoring OK"})
    publish("ChangeRequestStateChangeEvent", "trouble", {"changeRequestId": id, "state": "implemented"})
    return cr


@app.get("/serviceProblem", tags=["TMF656"])
def list_sp(state: str | None = None):
    return list(reversed(store.list("serviceProblem", state=state)))


@app.get("/resourceTrouble", tags=["TMF656"])
def list_rt():
    return list(reversed(store.list("resourceTrouble")))

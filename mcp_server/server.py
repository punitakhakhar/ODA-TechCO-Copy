"""ODA TechCo MCP server - exposes the telco microservices as tools for AI agents.
Transport: stdio (default) or streamable-http (`python -m mcp_server.server --http`).
Guardrails are enforced HERE, not in prompts:
  * no tool approves a P2S change request (human change authority only)
  * bill adjustments above INR 500 go to pendingApproval in the billing service
  * write-offs only happen through the dunning policy; run_collections is refused until the same date was previewed
  * a held order can be retried once (ordering service); credits can't exceed the disputed amount or the bill."""
import datetime, json, os, sys
import httpx, logging
logging.getLogger("httpx").setLevel(logging.WARNING)

try:                                   # mcp >= 2.0
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:                    # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

GW = os.environ.get("ODA_GATEWAY", "http://127.0.0.1:8100/api")
_http = httpx.Client(timeout=60)
mcp = _Server("oda-techco", instructions="Telco BSS/OSS tools (TM Forum ODA): ordering, fulfillment, billing, payments, collections, assurance.")


def _call(method, path, body=None, params=None, limit=12000):
    r = _http.request(method, GW + path, json=body, params={k: v for k, v in (params or {}).items() if v not in (None, "")})
    text = r.text if r.status_code < 400 else json.dumps({"error": r.status_code, "detail": r.text[:800]})
    return text[:limit]


def _slim(path, keys, params=None):
    r = _http.get(GW + path, params={k: v for k, v in (params or {}).items() if v not in (None, "")})
    if r.status_code >= 400:
        return json.dumps({"error": r.status_code, "detail": r.text[:500]})
    return json.dumps([{k: o.get(k) for k in keys} for o in r.json()][:60])


# ---------------- shared / CRM ----------------
@mcp.tool()
def list_customers() -> str:
    """List all customers with id, name, billing account and credit score."""
    return _slim("/party/customer", ["id", "name", "billingAccountId", "creditScore", "address"])


@mcp.tool()
def get_customer_360(customer_id: str) -> str:
    """Customer 360 view: profile, billing account, products, orders, bills, tickets and last notifications."""
    out = {"customer": json.loads(_call("GET", f"/party/customer/{customer_id}"))}
    out["products"] = json.loads(_slim("/fulfillment/product", ["id", "name", "status", "startDate", "characteristics"], {"customerId": customer_id}))
    out["orders"] = json.loads(_slim("/ordering/productOrder", ["id", "state", "items", "fallout"], {"customerId": customer_id}))
    out["bills"] = json.loads(_slim("/billing/customerBill", ["id", "billType", "period", "state", "totalAmount", "amountDue", "paymentDueDate"], {"customerId": customer_id}))
    out["tickets"] = json.loads(_slim("/trouble/troubleTicket", ["id", "category", "state", "resolution"], {"customerId": customer_id}))
    out["notifications"] = json.loads(_slim("/interaction/notification", ["createdDate", "subject"], {"customerId": customer_id}))[:8]
    return json.dumps(out)[:15000]


@mcp.tool()
def notify_customer(customer_id: str, subject: str, message: str, channel: str = "app") -> str:
    """Send a message to the customer through the CRM / party interaction component (app, sms or email)."""
    return _call("POST", "/interaction/notification", {"customerId": customer_id, "subject": subject, "message": message, "channel": channel})


@mcp.tool()
def get_recent_events(limit: int = 30, event_type: str = "") -> str:
    """Recent business events from the event hub (order, bill, payment, ticket, alarm state changes)."""
    return _slim("/interaction/events", ["createdDate", "eventType", "source", "event"], {"limit": limit, "eventType": event_type})


# ---------------- Fulfillment (TMF622 / TMF641) ----------------
@mcp.tool()
def list_orders(state: str = "") -> str:
    """List product orders. state: acknowledged | pendingPayment | inProgress | held | rejected | completed | cancelled."""
    return _slim("/ordering/productOrder", ["id", "customerId", "state", "items", "fallout", "createdDate", "serviceOrderId"], {"state": state})


@mcp.tool()
def get_order(order_id: str) -> str:
    """Full product order with milestones (eTOM steps) and fulfillment step log."""
    return _call("GET", f"/ordering/productOrder/{order_id}")


@mcp.tool()
def retry_order_fallout(order_id: str) -> str:
    """Manage Order Fallout: remediate faulty resources of a HELD order (fulfillment fallout only) and resume delivery.
    One retry per order; a second retry is refused and the order needs a human."""
    return _call("POST", f"/ordering/productOrder/{order_id}/retry")


@mcp.tool()
def list_products(customer_id: str = "", status: str = "") -> str:
    """Product inventory (TMF637). status: active | suspended | terminated."""
    return _slim("/fulfillment/product", ["id", "name", "customerId", "billingAccountId", "status", "startDate", "category"],
                 {"customerId": customer_id, "status": status})


# ---------------- Billing / payments / collections ----------------
@mcp.tool()
def generate_usage(product_id: str, period: str, profile: str = "normal") -> str:
    """Simulate network usage records (CDR/IPDR) for a product for a period YYYY-MM. profile: light | normal | heavy."""
    return _call("POST", "/usage/usage/simulate", {"productId": product_id, "period": period, "profile": profile})


@mcp.tool()
def run_bill_cycle(period: str, billing_account_id: str = "") -> str:
    """Run the bill cycle for a period YYYY-MM (all accounts, or one). Rates one-time, recurring and usage charges,
    validates each invoice and distributes valid ones. Returns bill ids, skipped accounts and validation exceptions."""
    body = {"period": period}
    if billing_account_id:
        body["billingAccountId"] = billing_account_id
    return _call("POST", "/billing/billRun", body)


@mcp.tool()
def list_bills(state: str = "", customer_id: str = "") -> str:
    """List customer bills. state: new | onHold | sent | partiallyPaid | settled | writtenOff."""
    return _slim("/billing/customerBill", ["id", "customerId", "billType", "period", "state", "totalAmount", "amountDue",
                                           "paymentDueDate", "chargeSummary", "validationErrors"], {"state": state, "customerId": customer_id})


@mcp.tool()
def get_bill(bill_id: str) -> str:
    """Full bill with line items (applied customer billing rates), tax, payments and validation errors."""
    return _call("GET", f"/billing/customerBill/{bill_id}")


@mcp.tool()
def reissue_bill(bill_id: str) -> str:
    """Resolve invoice exception: recompute an onHold bill from source usage, re-validate and distribute it."""
    return _call("POST", f"/billing/customerBill/{bill_id}/reissue")


@mcp.tool()
def list_bill_inquiries(state: str = "") -> str:
    """Bill inquiries (disputes). state: acknowledged | pendingApproval | resolved | closed."""
    return _slim("/billing/billInquiry", ["id", "billId", "customerId", "description", "disputedAmount", "state", "resolution"], {"state": state})


@mcp.tool()
def assess_bill_inquiry(inquiry_id: str, adjustment_amount: float, reason: str) -> str:
    """Assess a bill inquiry. adjustment_amount 0 = no adjustment (the inquiry is closed as rejected).
    Credit may not exceed the disputed amount or the bill total. If auto credits on the same bill would total more
    than INR 500, the credit is parked for human approval instead of applied."""
    return _call("POST", f"/billing/billInquiry/{inquiry_id}/assess", {"adjustmentAmount": adjustment_amount, "reason": reason, "actor": "billing-agent"})


_previewed: set[str] = set()   # as_of dates previewed in this server session (guardrail for run_collections)


def _as_of(as_of: str) -> str:
    return as_of or datetime.date.today().isoformat()


@mcp.tool()
def preview_collections(as_of: str = "") -> str:
    """DRY RUN of the dunning policy as of a date (YYYY-MM-DD): which overdue bills get reminder / suspension / write-off.
    Required before run_collections for the same date."""
    out = _call("POST", "/payment/collections/run", {"asOf": _as_of(as_of), "dryRun": True})
    if '"error"' not in out[:20]:
        _previewed.add(_as_of(as_of))
    return out


@mcp.tool()
def run_collections(as_of: str = "") -> str:
    """Execute the dunning policy as of a date: 1-14 days overdue reminder, 15-44 suspend services, 45+ write off bad debt.
    Refused unless preview_collections was run for the same date first."""
    if _as_of(as_of) not in _previewed:
        return json.dumps({"error": 412, "detail": f"run preview_collections for {_as_of(as_of)} first"})
    return _call("POST", "/payment/collections/run", {"asOf": _as_of(as_of), "dryRun": False})


@mcp.tool()
def list_payments(customer_id: str = "") -> str:
    """Payments received (TMF676)."""
    return _slim("/payment/payment", ["id", "billId", "customerId", "amount", "method", "status", "createdDate"], {"customerId": customer_id})


# ---------------- Assurance (TMF621 / TMF642 / TMF656 / TMF655) ----------------
@mcp.tool()
def list_tickets(state: str = "") -> str:
    """Trouble tickets. state: acknowledged | inProgress | pending | resolved | closed."""
    return _slim("/trouble/troubleTicket", ["id", "customerId", "productId", "category", "ticketType", "state", "description",
                                            "attempts", "resolution", "statusChangeReason"], {"state": state})


@mcp.tool()
def get_ticket(ticket_id: str) -> str:
    """Full trouble ticket with diagnosis and eTOM workflow log."""
    return _call("GET", f"/trouble/troubleTicket/{ticket_id}")


@mcp.tool()
def diagnose_ticket(ticket_id: str) -> str:
    """Diagnose Service Problem: runs service test, checks alarms, inventory and usage; returns root cause."""
    return _call("POST", f"/trouble/troubleTicket/{ticket_id}/diagnose")


@mcp.tool()
def resolve_ticket(ticket_id: str) -> str:
    """Correct & resolve the diagnosed cause (resource reset / service reprovision), re-test, and inform the customer if restored."""
    return _call("POST", f"/trouble/troubleTicket/{ticket_id}/resolve")


@mcp.tool()
def close_ticket(ticket_id: str) -> str:
    """Close a RESOLVED ticket and send the closure notice to the customer (CRM)."""
    return _call("POST", f"/trouble/troubleTicket/{ticket_id}/close", {})


@mcp.tool()
def list_alarms(state: str = "raised") -> str:
    """Network alarms (TMF642). state: raised | cleared."""
    return _slim("/trouble/alarm", ["id", "resourceName", "productId", "severity", "probableCause", "state", "troubleTicketId"], {"state": state})


@mcp.tool()
def list_problems_and_changes() -> str:
    """P2S: recurring problems and their change requests. Change approval is a HUMAN decision - no tool can approve."""
    return json.dumps({"problems": json.loads(_slim("/trouble/problem", ["id", "resourceName", "state", "occurrences", "rootCause", "changeRequestId"])),
                       "changeRequests": json.loads(_slim("/trouble/changeRequest", ["id", "problemId", "state", "description", "risk", "window"]))})


if __name__ == "__main__":
    if "--http" in sys.argv:
        mcp.run(transport="streamable-http")
    else:
        mcp.run()

"""Agent definitions: role prompt, tool allow-list (least privilege) and a deterministic playbook.
The same MCP tools are used by both modes:
  claude mode - Claude (claude-opus-5-5) plans and calls tools itself
  rules mode  - the playbook below runs offline (no API key) so the demo always works."""
import datetime as dt
import json

COMMON = """You are an operations agent for TechCo, an Indian telco running TM Forum ODA components.
Work only through the tools you are given. Be precise with ids and amounts (INR).
Never invent data. When an action fails, read the error, decide whether a retry makes sense, and report it.
Finish with a short operator report: what you found, what you did, what still needs a human."""

AGENTS = {
    "fulfillment": {
        "title": "Fulfillment agent (Order-to-Activate)",
        "tools": ["list_orders", "get_order", "retry_order_fallout", "list_products", "get_customer_360", "notify_customer", "get_recent_events"],
        "system": COMMON + """
Your scope is eTOM Fulfillment (01_fulfillment.drawio): order feasibility, credit, delivery orchestration and order fallout.
Rules:
- Orders in state 'held' with a fallout at 'Test Resource' or 'Test Service End-to-End' are technical fallouts: retry them once.
- Orders held at 'Authorize Credit' or 'rejected' for feasibility are business decisions: do NOT retry; list them for a human.
- Orders 'pendingPayment' older than today: remind the customer to pay the initial invoice (one notification per order).""",
        "goal": "Review all product orders, fix technical fallouts, and report anything that needs a human.",
    },
    "assurance": {
        "title": "Assurance agent (Trouble-to-Resolve / Problem-to-Solution)",
        "tools": ["list_tickets", "get_ticket", "diagnose_ticket", "resolve_ticket", "close_ticket", "list_alarms",
                  "list_problems_and_changes", "get_customer_360", "notify_customer"],
        "system": COMMON + """
Your scope is eTOM Assurance (02_assurance.drawio) and the T2R/P2S loops (08_ODA_T2R_P2S_component_design.drawio).
Rules:
- For each open service ticket (acknowledged / inProgress): diagnose, then resolve. A ticket may be retried once.
- If the root cause is 'account' (suspended for non-payment) do not attempt technical fixes; the resolve tool parks it.
- Close tickets that are resolved (closure notifies the customer through CRM).
- Billing tickets are owned by the billing agent - skip them.
- You may NOT approve change requests. List pending P2S change requests for the change manager with risk and window.""",
        "goal": "Work the open trouble ticket queue end to end, then report network alarms and P2S changes awaiting approval.",
    },
    "billing": {
        "title": "Billing agent (Bill-to-Cash / collections)",
        "tools": ["list_bills", "get_bill", "reissue_bill", "list_bill_inquiries", "assess_bill_inquiry", "preview_collections",
                  "run_collections", "list_payments", "list_products", "generate_usage", "run_bill_cycle", "get_customer_360", "notify_customer"],
        "system": COMMON + """
Your scope is eTOM Billing & Revenue (03_billing_invoice.drawio) and Order-to-Cash (07_ODA_O2C_component_design.drawio).
Rules:
- Bills 'onHold' failed invoice validation: reissue them (recompute from source events).
- Bill inquiries 'acknowledged': read the bill; if the disputed amount is <= INR 500 and relates to usage charges, grant it as goodwill;
  otherwise assess with the disputed amount so it is parked for human approval. Never split amounts to dodge the limit.
- Collections: ALWAYS run preview_collections first, summarise it, then run_collections for the same date.
- Report revenue at risk: total amountDue of overdue bills, and any write-offs.""",
        "goal": "Clear invoice exceptions, handle open bill inquiries, then run collections as of today and report revenue at risk.",
    },
}


# ---------------- deterministic playbooks (rules mode) ----------------
async def playbook_fulfillment(t, log):
    orders = await t("list_orders")
    held = [o for o in orders if o["state"] == "held"]
    log(f"{len(orders)} orders, {len(held)} held")
    human = []
    for o in held:
        step = (o.get("fallout") or {}).get("step")
        if step in ("Test Resource", "Test Service End-to-End"):
            r = await t("retry_order_fallout", order_id=o["id"])
            log(f"retried {o['id']} ({step}) -> {r.get('state', r)}")
        else:
            human.append(f"{o['id']}: {step} - {(o.get('fallout') or {}).get('reason')}")
    for o in orders:
        if o["state"] == "rejected":
            human.append(f"{o['id']}: rejected - {(o.get('fallout') or {}).get('reason')}")
        if o["state"] == "pendingPayment" and o["createdDate"][:10] < dt.date.today().isoformat():
            await t("notify_customer", customer_id=o["customerId"], subject="Reminder: complete your payment",
                    message=f"Order {o['id']} is waiting for payment of the initial invoice.")
            log(f"payment reminder sent for {o['id']}")
    log("Needs a human: " + ("; ".join(human) if human else "nothing"))


async def playbook_assurance(t, log):
    tickets = await t("list_tickets")
    open_t = [x for x in tickets if x["state"] in ("acknowledged", "inProgress") and x["category"] != "billing"]
    log(f"{len(open_t)} open service tickets")
    for x in open_t:
        d = await t("diagnose_ticket", ticket_id=x["id"])
        rc = (d.get("diagnosis") or {}).get("rootCause", {})
        log(f"{x['id']} diagnosis: {rc.get('type')} - {rc.get('summary')}")
        r = await t("resolve_ticket", ticket_id=x["id"])
        if r.get("state") == "inProgress":
            await t("diagnose_ticket", ticket_id=x["id"])
            r = await t("resolve_ticket", ticket_id=x["id"])
        log(f"{x['id']} -> {r.get('state')} {r.get('resolution') or r.get('statusChangeReason') or ''}")
        if r.get("state") == "resolved":
            c = await t("close_ticket", ticket_id=x["id"])
            log(f"{x['id']} -> {c.get('state')} (customer informed)")
    alarms = await t("list_alarms", state="raised")
    pc = await t("list_problems_and_changes")
    pend = [c for c in pc["changeRequests"] if c["state"] == "pendingApproval"]
    log(f"active alarms: {len(alarms)}; P2S changes awaiting human approval: "
        + ("; ".join(f"{c['id']} {c['description']} (risk {c['risk']}, window {c['window']})" for c in pend) if pend else "none"))


async def playbook_billing(t, log):
    for b in await t("list_bills", state="onHold"):
        r = await t("reissue_bill", bill_id=b["id"])
        log(f"reissued {b['id']} -> {r.get('state', r)}")
    for q in await t("list_bill_inquiries", state="acknowledged"):
        bill = await t("get_bill", bill_id=q["billId"])
        amt = q.get("disputedAmount") or 0
        usage = bill.get("chargeSummary", {}).get("usage", 0)
        if 0 < amt <= 500 and usage > 0:
            r = await t("assess_bill_inquiry", inquiry_id=q["id"], adjustment_amount=amt, reason="goodwill credit on usage dispute")
        elif amt > 500:
            r = await t("assess_bill_inquiry", inquiry_id=q["id"], adjustment_amount=amt, reason="large dispute - needs supervisor")
        else:
            r = await t("assess_bill_inquiry", inquiry_id=q["id"], adjustment_amount=0, reason="charges verified against usage records")
        log(f"inquiry {q['id']} on {q['billId']} (INR {amt}) -> {r.get('state')}")
    today = dt.date.today().isoformat()
    prev = await t("preview_collections", as_of=today)
    log(f"collections preview {today}: {len(prev['actions'])} actions")
    run = await t("run_collections", as_of=today)
    for a in run["actions"]:
        log(f"  {a['billId']} {a['daysOverdue']}d overdue INR {a['amountDue']} -> {a['action']}")
    open_bills = [b for b in await t("list_bills") if b["state"] in ("sent", "partiallyPaid")]
    overdue = [b for b in open_bills if b["paymentDueDate"] < today]
    log(f"revenue at risk: INR {sum(b['amountDue'] for b in overdue):.2f} across {len(overdue)} overdue bills; "
        f"open receivables INR {sum(b['amountDue'] for b in open_bills):.2f}")


PLAYBOOKS = {"fulfillment": playbook_fulfillment, "assurance": playbook_assurance, "billing": playbook_billing}

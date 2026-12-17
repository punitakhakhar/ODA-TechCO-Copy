# Test report

Generated 2026-12-16 on Python 3.13.18. Services started with `python run_all.py --reset`.

## 1. Automated acceptance tests (`pytest -v tests`) — maps to intent.md §8
```
tests/test_e2e.py::test_order_to_activation_fiber PASSED                 [  8%]
tests/test_e2e.py::test_feasibility_rejected PASSED                      [ 16%]
tests/test_e2e.py::test_credit_held PASSED                               [ 25%]
tests/test_e2e.py::test_resource_fallout_and_retry PASSED                [ 33%]
tests/test_e2e.py::test_bill_cycle_with_usage_and_inquiry PASSED         [ 41%]
tests/test_e2e.py::test_invoice_validation_exception_and_reissue PASSED  [ 50%]
tests/test_e2e.py::test_dunning_suspend_restore_and_bad_debt PASSED      [ 58%]
tests/test_e2e.py::test_trouble_to_resolve_and_problem_to_solution PASSED [ 66%]
tests/test_e2e.py::test_credit_cannot_exceed_disputed_amount PASSED      [ 75%]
tests/test_e2e.py::test_auto_credit_limit_is_per_bill_not_per_inquiry PASSED [ 83%]
tests/test_e2e.py::test_order_fallout_retry_limited_to_one PASSED        [ 91%]
tests/test_e2e.py::test_mcp_run_collections_requires_preview PASSED      [100%]
============================== 12 passed in 2.12s ==============================
```

## 2. Narrated end-to-end journey (`python scripts/demo_journey.py`)
```

### 1. ORDER - customer buys Fiber Broadband 100 Mbps (₹599/month, ₹1000 installation)
order ORD-LQOLXZ -> pendingPayment; milestones: ['Customer order received', 'Determine Customer Order Feasibility', 'Authorize Credit', 'Issue Customer Orders']
initial invoice INV-WH5OAF: Fiber Broadband 100 Mbps - Installation charge 1000.0; Fiber Broadband 100 Mbps - Monthly rental (advance, 2026-12) 599.0; Intro offer 10% (month 1 of 3) -59.9; GST 277.04; total ₹1816.14

### 2. PAY initial invoice -> fulfillment starts automatically
order -> completed
   [Service Operations] Design Solution: CFS-FTTH-INTERNET realised by RFS-OLT-PORT, RFS-ONT, RFS-BNG-SESSION
   [Service Operations] Allocate Specific Service Parameters to Services: OLT-PORT=OLT-BLR-KOR-01/1/1, ONT=ONT-762037, IP-ADDRESS=100.64.4.228
   [Service Operations] Issue Service Orders: service order item for CFS-FTTH-INTERNET
   [Resource Operations] Issue Resource Orders: RO-2VYAQX
   [Resource Operations] Allocate & Install Resource: field engineer visit + ONT install
   [Resource Operations] Configure & Activate Resource: TMF702 activation sent to network
   [Resource Operations] Test Resource: all resource tests passed
   [Resource Operations] Close Resource Order: RO-2VYAQX
   [Service Operations] Implement Configure & Activate Service: SVC-XFP5SO
   [Service Operations] Test Service End-to-End: E2E test passed
   [Service Operations] Close Service Order: SO-5ZDJS2

### 3. Second customer buys Mobile 399 + Data Booster; resource test fails -> fallout -> retry
order ORD-QLSJ7R -> held (Resource test failed (loss of signal))
after fallout management -> completed
data booster order ORD-ETVKV6 -> completed

### 4. Fallouts at the front door: no coverage / low credit score (Rahul, CUST-1003)
PO-FIB-599: rejected - no FTTH coverage at pincode 793001
PO-MOB-299: held - credit score 540 below 600

### 5. USAGE + BILL CYCLE - this month and next month
bill run 2026-12: 2 bills, 0 exceptions
bill run 2027-01: 2 bills, 0 exceptions
  INV-UMWWI2 CUST-1002 2027-01: one-time 0.0 | recurring 399.0 | usage 230.0 | discount 0.0 | GST 113.22 | total ₹742.22 due 2027-02-16
  INV-8C00XO CUST-1001 2027-01: one-time 0.0 | recurring 599.0 | usage 0.0 | discount -59.9 | GST 97.04 | total ₹636.14 due 2027-02-16
  INV-01D0G5 CUST-1002 2026-12: one-time 0.0 | recurring 0.0 | usage 443.61 | discount 0.0 | GST 79.85 | total ₹523.46 due 2027-01-16
  INV-HVMMEY CUST-1001 2026-12: one-time 0.0 | recurring 0.0 | usage 1376.24 | discount 0.0 | GST 247.72 | total ₹1623.96 due 2027-01-16

### 6. BILL DISPUTE - Asha queries usage charges; ₹200 goodwill credit (auto-authorised, < ₹500)
inquiry BIQ-RGYEWG -> closed: Credit adjustment INR 200.0 applied to INV-HVMMEY (authorized by agent); ticket TT-61HIHF -> closed

### 7. PAYMENT - Asha pays everything
  paid INV-8C00XO ₹636.14
  paid INV-HVMMEY ₹1423.97

### 8. COLLECTIONS - Vikram (CUST-1002) never pays: reminder -> suspension -> bad debt
  as of 2027-01-21: INV-01D0G5 5d -> reminder
  as of 2027-02-05: INV-01D0G5 20d -> suspend services
  as of 2027-03-07: INV-UMWWI2 19d -> suspend services; INV-01D0G5 50d -> write off bad debt
  account status: writtenOff; bad debt ledger: ₹523.46

### 9. ASSURANCE - fibre port fails for Asha; she raises a ticket; diagnose -> fix -> verify -> notify -> close
  TT-PAMS98 root cause: lossOfSignal on OLT-BLR-KOR-01/1/1 (LOS on PON port)
  -> resolved: lossOfSignal on OLT-BLR-KOR-01/1/1 (LOS on PON port) -> remote reset of resource. Service test passed.
   [Customer Management] Create Customer Problem Report: via self-care portal: Internet down
   [Service Operations] Create Service Trouble Report: SP-W0AU68
   [Service Operations] Track & Manage Service Problem: queued for diagnosis
   [Service Operations] Diagnose Service Problem: resource: lossOfSignal on OLT-BLR-KOR-01/1/1 (LOS on PON port)
   [Resource Operations] Create Resource Trouble Report: RT-0QVG4V
   [Resource Operations] Localize Resource Trouble: OLT-BLR-KOR-01/1/1
   [Resource Operations] Correct & Resolve Resource Trouble: TMF702 remote reset executed, alarm cleared
   [Resource Operations] Close Resource Trouble Report: RT-0QVG4V
   [Service Operations] Monitor Service Quality: service test TST-5V6YHJ
   [Service Operations] Analyze Service Quality: result: pass
   [Service Operations] Report Service Problem: lossOfSignal on OLT-BLR-KOR-01/1/1 (LOS on PON port) -> remote reset of resource. Service test passed.
   [Service Operations] Close Service Trouble Report: SP-W0AU68
   [Customer Management] Correct & Recover Customer Problem: customer informed
   [Customer Management] Close Customer Problem Report: assurance case closed

### 10. P2S - same port fails again -> recurring problem -> change request waits for HUMAN approval
  CHG-JK8YVG pendingApproval: Replace optics + upgrade firmware on OLT-BLR-KOR-01/1/1 (risk medium, rollback: swap back to previous card; restore config backup)

### 11. CRM inbox for Asha
  [app] Order received - payment due: Thanks! Order ORD-LQOLXZ is confirmed. Please pay invoice INV-WH5OAF (INR 1816.14) to start installation.
  [app] Payment received: We received INR 1816.14 for bill INV-WH5OAF (ref PG-Z3D7S2). Balance due: INR 0.0.
  [app] Your service is active: Order ORD-LQOLXZ is complete. Active: Fiber Broadband 100 Mbps.
  [email] Your bill for 2026-12 is ready: Bill INV-HVMMEY: INR 1623.96 due by 2027-01-16 (one-time 0.0, recurring 0.0, usage 1376.24, GST 247.72).
  [email] Your bill for 2027-01 is ready: Bill INV-8C00XO: INR 636.14 due by 2027-02-16 (one-time 0.0, recurring 599.0, usage 0.0, GST 97.04).
  [sms] We've received your complaint: Ticket TT-61HIHF (billing) is open. We'll keep you posted.
  [app] Bill query resolved: Your query on bill INV-HVMMEY is resolved: Credit adjustment INR 200.0 applied to INV-HVMMEY (authorized by agent)
  [app] Ticket closed: Ticket TT-61HIHF is closed. Thank you for your patience.
  [app] Payment received: We received INR 636.14 for bill INV-8C00XO (ref PG-L4K178). Balance due: INR 0.0.
  [app] Payment received: We received INR 1423.97 for bill INV-HVMMEY (ref PG-737IIC). Balance due: INR 0.0.
  [sms] We've received your complaint: Ticket TT-PAMS98 (noService) is open. We'll keep you posted.
  [sms] Your issue is resolved: Ticket TT-PAMS98: lossOfSignal on OLT-BLR-KOR-01/1/1 (LOS on PON port) -> remote reset of resource. Service test passed. Reply if the problem persists.
  [app] Ticket closed: Ticket TT-PAMS98 is closed. Thank you for your patience.
  [sms] We've received your complaint: Ticket TT-72W53U (noService) is open. We'll keep you posted.
  [sms] Your issue is resolved: Ticket TT-72W53U: lossOfSignal on OLT-BLR-KOR-01/1/1 (LOS on PON port) -> remote reset of resource. Service test passed. Reply if the problem persists.
  [app] Ticket closed: Ticket TT-72W53U is closed. Thank you for your patience.
```

## 3. Agents over MCP, rules mode (after `python scripts/seed_agent_work.py`)
```
fulfillment work: held order ORD-Q4G5SC
assurance work: network degradation ticket TT-6J2BAP
billing work: invoice exception [{'billId': 'INV-IBIUB5', 'errors': ['line total does not match subtotal', 'tax mismatch']}]
billing work: bill inquiry BIQ-PLPM1D

== Fulfillment agent (Order-to-Activate) | MCP tools: get_customer_360, notify_customer, get_recent_events, list_orders, get_order, retry_order_fallout, list_products
== mode: rules (deterministic playbook)
  -> list_orders()
7 orders, 2 held
  -> retry_order_fallout(order_id=ORD-Q4G5SC)
retried ORD-Q4G5SC (Test Service End-to-End) -> completed
Needs a human: ORD-WGOFVN: Authorize Credit - credit score 540 below 600; ORD-ZFJBLP: rejected - no FTTH coverage at pincode 793001

== Assurance agent (Trouble-to-Resolve / Problem-to-Solution) | MCP tools: get_customer_360, notify_customer, list_tickets, get_ticket, diagnose_ticket, resolve_ticket, close_ticket, list_alarms, list_problems_and_changes
== mode: rules (deterministic playbook)
  -> list_tickets()
1 open service tickets
  -> diagnose_ticket(ticket_id=TT-6J2BAP)
TT-6J2BAP diagnosis: resource - authenticationFailure on 8991799263899954686 (HSS profile out of sync)
  -> resolve_ticket(ticket_id=TT-6J2BAP)
TT-6J2BAP -> resolved authenticationFailure on 8991799263899954686 (HSS profile out of sync) -> remote reset of resource. Service test passed.
  -> close_ticket(ticket_id=TT-6J2BAP)
TT-6J2BAP -> closed (customer informed)
  -> list_alarms(state=raised)
  -> list_problems_and_changes()
active alarms: 0; P2S changes awaiting human approval: CHG-JK8YVG Replace optics + upgrade firmware on OLT-BLR-KOR-01/1/1 (risk medium, window 02:00-04:00 next night)

== Billing agent (Bill-to-Cash / collections) | MCP tools: get_customer_360, notify_customer, list_products, generate_usage, run_bill_cycle, list_bills, get_bill, reissue_bill, list_bill_inquiries, assess_bill_inquiry, preview_collections, run_collections, list_payments
== mode: rules (deterministic playbook)
  -> list_bills(state=onHold)
  -> reissue_bill(bill_id=INV-IBIUB5)
reissued INV-IBIUB5 -> sent
  -> list_bill_inquiries(state=acknowledged)
  -> get_bill(bill_id=INV-8C00XO)
  -> assess_bill_inquiry(inquiry_id=BIQ-PLPM1D, adjustment_amount=0, reason=charges verified against usage records)
inquiry BIQ-PLPM1D on INV-8C00XO (INR 350.0) -> closed
  -> preview_collections(as_of=2026-12-16)
collections preview 2026-12-16: 0 actions
  -> run_collections(as_of=2026-12-16)
  -> list_bills()
revenue at risk: INR 0.00 across 0 overdue bills; open receivables INR 1157.44
```

## 4. Not verified here
- Claude mode of the agents (no API credentials in the build environment) — run `ant auth login` then `python -m agents.run_agent assurance --mode claude`.
- `docker compose` deployment (Docker not available in the build environment).

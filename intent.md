# intent.md — TechCo Order, Billing & Ticketing (TM Forum ODA)

> The single source of truth for *what* we are building and *why*. Every design doc, service, agent and test in this repo
> traces back to a line in this file. Change the intent first, then let Claude regenerate the impacted artefacts.

## 1. Business intent
TechCo, an Indian telco, wants one digital journey in which a customer can **buy a plan, pay, get activated, be billed
every month for what they use, pay or fall into collections, and get problems fixed with proactive updates** — built on
TM Forum Open Digital Architecture (ODA) components so it can later be swapped for or integrated with commercial BSS/OSS.

## 2. Goals (measurable)
| # | Goal | Measure of success |
|---|------|--------------------|
| G1 | Self-service ordering for mobile, fibre and add-on plans | Order captured → feasibility → credit → invoice in one API call; customer sees every eTOM step |
| G2 | Pay-before-activate Order-to-Cash | Initial invoice (one-time + first month rental + GST) must be settled before fulfillment starts |
| G3 | Zero-touch fulfillment with fallout handling | Service + resource orders, tests, inventory records created automatically; technical fallouts can be retried |
| G4 | Monthly billing with 3 charge types | One-time, recurring (prorated, discounts) and usage (allowance, overage, international) on one validated invoice |
| G5 | Bill disputes & adjustments with controls | Inquiry → assessment → adjustment; credits > ₹500 need a human approver |
| G6 | Collections to bad debt | Dunning: reminder (1–14 days), suspension (15–44), write-off + ledger entry (45+); service resumes when paid |
| G7 | Trouble-to-Resolve with customer feedback loop | Ticket → diagnosis (alarms, tests, usage, account) → fix → re-test → notify customer → close |
| G8 | Problem-to-Solution | Recurring resource faults raise a problem + change request that only a human can approve |
| G9 | AI operations agents over MCP | Fulfillment, Assurance and Billing agents use MCP tools (least privilege), work offline (rules) or with Claude |
| G10 | Teachable SDLC | Every SDLC artefact (requirements, HLD, LLD, code, tests, deployment, runbook) generated and traceable |

## 3. Personas & channels
* **Customer** (self-care portal): browse plans, order, pay, see services/usage, bills, raise tickets/bill queries, inbox.
* **Operations user** (ops console): order fallouts, bill runs, invoice exceptions, disputes, collections, alarms, tickets, change approval.
* **AI agents** (MCP clients): Fulfillment, Assurance, Billing — work queues, act within guardrails, report what needs a human.

## 4. Product catalogue (sample data)
| Offering | Category | Recurring | One-time | Allowance | Usage rates |
|---|---|---|---|---|---|
| Mobile Postpaid 299 | mobile | ₹299/mo | ₹99 SIM | 30 GB, unlimited local, 3000 SMS | ₹10/GB, ₹6/min intl, ₹1/SMS |
| Mobile Postpaid 399 | mobile | ₹399/mo | ₹99 SIM | 75 GB, unlimited local, 3000 SMS, OTT | ₹8/GB, ₹5/min intl, ₹1/SMS |
| Fiber Broadband 100 Mbps | fiber | ₹599/mo (10% off × 3 months) | ₹1000 install | 1000 GB FUP | ₹5/GB |
| Fiber Broadband 300 Mbps + OTT | fiber | ₹999/mo | ₹1500 install | 3300 GB FUP | ₹3/GB, ₹4/min intl |
| Data Booster 20 GB | add-on | – | ₹149 | +20 GB this cycle (needs active mobile) | – |
GST 18% on all charges. Bill cycle = calendar month, bill date = 1st, due in 15 days.

## 5. In-scope end-to-end flows (from the supplied draw.io files)
* `01_fulfillment.drawio` — customer order → activated service (Customer / Service / Resource Operations lanes).
* `02_assurance.drawio` — customer problem or degradation → resolution.
* `03_billing_invoice.drawio` — events → bill → inquiry → payment → debt collection.
* `07_ODA_O2C_component_design.drawio` — Order-to-Cash ODA components and API dependencies.
* `08_ODA_T2R_P2S_component_design.drawio` — Trouble-to-Resolve and Problem-to-Solution closed loops.

## 6. Constraints & assumptions
* No access to real TM Forum reference implementations or a network: TMF APIs are **implemented as TMF-shaped REST
  resources** (names, states, key attributes) — not full conformance. Network, payment gateway and finance ledger are simulated.
* Python 3.11+, FastAPI, SQLite (database per service), vanilla HTML/JS UI, MCP Python SDK, Anthropic SDK. Runs on a laptop.
* Each microservice owns its data; integration only through APIs and events (TMF688-style hub).
* Directory decision from the O2C design: **one** provider (billing service) owns TMF678 CustomerBill.
* Guardrails from the T2R/P2S design are enforced in code: no automated change approval; adjustments over ₹500 and
  write-offs follow policy; agents only get the tools of their domain.
* Demo hooks (failure injection, simulated dates) exist and are labelled as such.

## 7. Out of scope (v1)
Number portability, KYC document capture, real payment gateway, tax engine beyond flat GST, multi-currency, partner
settlement, network inventory discovery, authentication/authorisation (add OAuth2/OIDC at the gateway before any real use).

## 8. Acceptance (automated in `tests/test_e2e.py`)
1. Fibre order → initial invoice ₹1,816.14 (1000 + 599 − 59.90 + 18% GST) → payment → order `completed`, product active.
2. Uncovered pincode → `rejected`; credit score < 600 → `held` at Authorize Credit.
3. Resource-test fallout → `held` → retry → `completed`.
4. Bill cycle: month 1 rental billed in advance (0 on cycle bill), usage overage billed; month 2 full rental + intro discount.
5. Billing ticket → inquiry → ₹200 credit auto-approved → ticket closed; ₹900 credit → `pendingApproval`.
6. Invoice exception detected by validation → reissue → `sent`.
7. Dunning: reminder → suspension (ticket diagnosis says “account”) → write-off with bad-debt ledger entry.
8. Two resource faults on the same port → T2R resolved & closed twice → P2S change request → human approval → implemented.
9. Agent guardrails hold in code: credit ≤ disputed amount; auto-credit limit ₹500 is per bill; one fallout retry per order;
   `run_collections` (MCP) refused until previewed for the same date.

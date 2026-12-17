---
name: telco-oda-process-to-microservice
description: Turn telco process flows (eTOM draw.io, ODA component designs, SID/TMF posters) into intent.md, process-to-data mapping, data model, TMF-shaped Python microservices, MCP tools, agents and tests.
---

# Telco ODA: process → data → microservice

Use this when someone gives you telecom process material (eTOM / BPF flows in draw.io, ODA component designs,
SID or TMF Open API posters, the ODA component directory) and wants working software, or wants to change existing
software built this way. Reference build: the `oda-techco` repo (order, billing, ticketing).

## 0. Inputs to collect
- Process flows (`*.drawio`): lanes (Customer / Service / Resource / Billing Operations), activity boxes, decisions, edge labels.
- Component designs: ODA component ids (TMFCxxx), exposed and consumed TMF APIs, SID ABEs, `[design control]` boxes, guardrail notes.
- Directory / posters: confirm component names and API numbers. If a PDF has no text layer, read it visually.
- The user's intent: products, prices, channels, personas, constraints, what is out of scope.

Extract draw.io text with a small parser: read `diagram` → `mxGraphModel` (decompress base64 + raw deflate + URL-decode
when compressed), strip HTML from `value`, and print edges as `source -> target [label]`. Decisions are the diamonds; their
edge labels (Yes/No/Retry/Reissue) become state transitions.

## 1. Write intent.md first
Sections: business intent, measurable goals (one per flow), personas & channels, sample catalogue with all three charge
types (one-time, recurring, usage) and tax, in-scope flows (name each draw.io file), constraints & assumptions (no real TMF
reference implementation → "TMF-shaped" APIs; simulated network / payment / ledger), out of scope, numbered acceptance
criteria that become tests. Every later artefact must trace back to a line here.

## 2. Process → data mapping table
For every activity box write one row: `eTOM activity | lane | SID entity | TMF API | service · function`.
Rules:
- Decision diamonds become entity states or validation results, not separate services.
- `[design control]` boxes become explicit code (validation, approval gates) and a test.
- "Manage … Fallout", "Resolve exception", "Authorize adjustment" are always reachable by API and by an agent tool.
- "Notify Customer" always lands in a party-interaction / CRM inbox entity.

## 3. Data model
- One owner service per SID entity (database per service). Name entities with SID / TMF names (ProductOrder, CustomerBill,
  AppliedCustomerBillingRate, TroubleTicket, ServiceProblem, Alarm, ChangeRequest…).
- List states for every entity from the decisions in the flow. Keep a mermaid ER diagram and a PostgreSQL DDL file.
- Keep a `workflow` / `milestones` array on long-running entities, one element per eTOM step (step, lane, status, detail,
  time) — this is what the UI timeline, the agents and the trainers read.

## 4. Microservices (Python FastAPI, or Node/Express)
- Group ODA components into deployables by bounded context: catalog, party (+billing account, credit), ordering
  (capture + orchestration), fulfillment (qualification, service/resource order, inventories, test), usage, billing
  (rating, bill generation, inquiries), payment (+collections, ledger), trouble (T2R + fault + P2S), interaction (CRM + event hub).
  Keep routers grouped per TMF API so a deployable can be split later.
- Shared `common/`: config (ports / env URLs), store, inter-service client that maps errors, `publish(event)` to the hub, `notify(customer)`.
- Every service exposes `/health` and `/admin/reset` and seeds idempotent sample data.
- One owner for each TMF resource (e.g. TMF678 CustomerBill belongs to billing only).
- Simulation hooks are explicit and labelled: `simulateFailure`, `simulateException`, `asOf`, `period`, usage `profile`.
- Charge logic: one-time on the initial invoice; recurring prorated by active days, with discounts by month index; usage =
  max(used − allowance, 0) × rate; tax on the subtotal; validate against source events before distribution.
- Collections: aged by `asOf`; reminder → suspend → write-off with ledger entry; restore when paid.
- Assurance: diagnose in the order account → alarms → service test → policy (fair use) → none; fix → re-test → notify → close;
  recurrence → problem → change request that only a human can approve.

## 5. UI
One static page served by the gateway: customer portal (plans, order + journey timeline, services + usage, bills + pay +
query, tickets, inbox), operations console (KPIs, fallouts, bill run, exceptions, disputes, collections, alarms, tickets,
change approval), agents panel, events & health.

## 6. MCP server and agents
- MCP server wraps the gateway; one tool per operator action, with docstrings that state states and limits.
- Guardrails live in the server and the services, not only in prompts: no approval tools; monetary limits enforced by the service.
- One agent per domain (fulfillment, assurance, billing): system prompt with scope (name the draw.io file), rules, and a
  tool allow-list. Two modes: Claude (`claude-opus-5-5`, manual tool loop over MCP tools, adaptive thinking, effort set explicitly)
  and a deterministic rules playbook that calls the same tools offline.

## 7. Verify
- `tests/test_e2e.py`: one test per acceptance criterion in intent.md, run against live services.
- `scripts/demo_journey.py`: narrated journey printing every eTOM step — run it after every change.
- Render the UI headless and look at it; run each agent in rules mode.

## 8. Change requests (the AI-native CR loop)
1. Edit intent.md (the new requirement and its acceptance criterion).
2. Find impacted rows in the process → data mapping table; that list is the impact assessment.
3. Change data model → service → MCP tool → agent rule → UI, in that order.
4. Add or adjust the test, run the suite and the demo journey, then update docs/05_test_report.md.

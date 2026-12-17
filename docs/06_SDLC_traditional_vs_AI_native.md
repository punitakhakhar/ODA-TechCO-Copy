# Traditional SDLC vs AI-native development — TechCo telco case study

> Living version (editable, with diagram): Claude Doc "Traditional SDLC vs AI-native development: TechCo telco case study".
> This file is a repo copy for offline use.

## Purpose
AI-native development turned one written intent and five TM Forum process diagrams into a tested telco system (order
entry, billing, collections, ticketing) in about 20 minutes of build time. A traditional SDLC typically needs 5–7 months
for the same scope. Traditional figures below are indicative estimates for a team of 5–7, not measurements; AI-native
figures were measured in the build session on 16 Dec 2026 (request 11:53 UTC, 8/8 tests passing ≈12:12 UTC).

## Phase-by-phase mapping
| SDLC phase | Traditional (who / how) | Traditional effort | AI-native in this build | Human role | Artefact |
|---|---|---|---|---|---|
| Intent & requirements | BA workshops, BRD, sign-off loops | 2–3 wks | Claude read 5 diagrams + 4 posters; wrote goals, catalogue, constraints, 8 testable criteria | State intent; correct goals, prices, scope | `intent.md` |
| High-level design | Architect maps eTOM/ODA, integration views, design board | 2–3 wks | 9 services grouped by TMFC id / TMF API; sequences from O2C and T2R/P2S designs | Approve boundaries & ownership | `docs/01` |
| Process→data mapping, data model | Data modeller maps eTOM→SID by hand | 1–2 wks | Every activity box → SID entity → TMF API → function; ER + DDL | Check ownership & states | `docs/02`, `docs/03` |
| Low-level design | API specs, algorithms, PM approval | 2–3 wks | API catalogue; rating, dunning, diagnosis rules | Agree business rules (GST, dunning days, ₹500 limit) | `docs/04` |
| Build | 4–6 devs: backend, UI, integration | 8–12 wks | 9 services, gateway, UI, MCP server, 3 agents | Code / security review | `services/` `ui/` `mcp_server/` `agents/` |
| Unit / system / integration test | QA cases, SIT cycles, triage | 4–6 wks | 8 E2E tests from criteria; 3 defects found and fixed in-session | Edge cases; own UAT | `tests/`, `docs/05` |
| Deployment | Pipelines, environments | 1–2 wks | Launcher, Dockerfile, compose, MCP client config | Choose platform; release | `run_all.py`, `deploy/` |
| Maintenance & support | L2/L3 read code & logs | ongoing | Ops agents work queues via MCP; every entity logs its eTOM steps | Approve what agents cannot | `agents/` |
| Change requests | Impact assessment, CR board, full cycle | 2–6 wks / CR | Edit intent → trace mapping rows → regenerate → re-test | Approve intent change + diff | `intent.md` |

## Time and effort
| Milestone | Traditional (indicative) | AI-native |
|---|---|---|
| Idea → tested, demoable system | 20–31 weeks, team of 5–7 | ≈20 minutes, one engineer + Claude |
| Idea → production (estimate) | 6–8 months | 2–4 weeks (review, security, TMF conformance, performance, UAT) |
| One change request (estimate) | 2–6 weeks | hours to a few days |

Caveats: the 20 minutes excludes stakeholder review; APIs are TMF-shaped, not certified; network/payment/ledger simulated; no auth yet.

## Change-request loop (worked example: 5% autopay discount on rental)
1. **Intent** — add the rule to `intent.md` §4 and acceptance criterion 9.
2. **Impact** — mapping rows hit: Apply Rate Level Discounts (`billing.bill_run`), Customer Account (`autopay`, already modelled), bill view. Not hit: ordering, fulfillment, assurance.
3. **Regenerate** — rating rule → MCP `get_customer_360` → UI toggle.
4. **Verify** — new test, full suite, narrated journey, billing agent run.
5. **Approve** — person reviews diff + test report, releases.

## What does not change
| Risk | Control in this build | Team still owns |
|---|---|---|
| Wrong business rules | Rules in intent + tests (initial invoice ₹1,816.14) | Product/finance sign-off |
| Unsafe agent actions | Per-agent tool allow-list; no approval tool; credits > ₹500 parked; collections preview | Which actions agents may take |
| Standards drift | ODA/TMF named per service; mapping table | TM Forum conformance testing |
| Security & privacy | Not in v1 | Identity, secrets, PII, pen test |
| Unreviewed code | Small services, tests, narrated journey | Code + architecture review |
| Accountability | Each artefact traces to intent | Named release approver |

## Role shifts
BA → owns `intent.md` and acceptance criteria · Architect → boundaries, API ownership, guardrails · Developer → reviews and
steers · Tester → criteria-to-tests, UAT evidence · Ops → supervises agents, handles escalations · PM → approves intent changes and releases from evidence.

## Workshop exercises
1. Run `run_all.py --reset` + `scripts/demo_journey.py`; match steps to diagram boxes.
2. Force a resource-test fallout; fix from the console, then with the fulfillment agent.
3. Bill to bad debt: heavy usage, two cycles, ₹200 and ₹900 queries, collections at +5/+20/+50 days.
4. Trouble to resolve: alarm → ticket → assurance agent → CRM inbox; repeat → approve P2S change.
5. Implement the autopay CR with Claude; time it vs your last real CR.
6. Apply the `telco-oda-process-to-microservice` skill to a new flow (e.g. number portability).

## Benefits
Cycle time (minutes vs months; CRs in hours/days) · traceability (code ↔ eTOM ↔ SID ↔ TMF ↔ criterion) · consistency
(one intent drives docs, code, tests) · AI operations within coded guardrails · reuse through the skill. Humans keep
intent, business rules, approvals, security and accountability.

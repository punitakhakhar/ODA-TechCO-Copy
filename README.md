# TechCo ODA — order entry, billing and ticketing for a telco

A working reference build of three TM Forum ODA journeys — **Order-to-Cash**, **Bill-to-Cash/collections** and
**Trouble-to-Resolve / Problem-to-Solution** — generated end to end with Claude from `intent.md` and the supplied
eTOM draw.io flows and ODA component designs.

| What | Where |
|---|---|
| Requirement / goal | [`intent.md`](intent.md) |
| HLD (components, sequences) | [`docs/01_architecture_HLD.md`](docs/01_architecture_HLD.md) |
| Process → data → API → code traceability | [`docs/02_process_to_data_mapping.md`](docs/02_process_to_data_mapping.md) |
| Data model (ER + PostgreSQL DDL) | [`docs/03_data_model.md`](docs/03_data_model.md), [`docs/03_data_model.sql`](docs/03_data_model.sql) |
| LLD / API catalogue | [`docs/04_api_LLD.md`](docs/04_api_LLD.md) |
| Test report + narrated journey | [`docs/05_test_report.md`](docs/05_test_report.md) |
| Traditional SDLC vs AI-native | [`docs/06_SDLC_traditional_vs_AI_native.md`](docs/06_SDLC_traditional_vs_AI_native.md) |
| Reusable Claude skill | [`skills/telco-oda-process-to-microservice/SKILL.md`](skills/telco-oda-process-to-microservice/SKILL.md) |
| 9 microservices + gateway | `services/*`, `gateway/` (Python, FastAPI, SQLite per service) |
| UI (customer portal + ops console + agents) | `ui/` |
| MCP server | `mcp_server/server.py` (24 tools) |
| Agents | `agents/` — fulfillment, assurance, billing |

## Run it (Python 3.11+)
```bash
pip install -r requirements.txt
python run_all.py --reset           # starts 9 services + gateway; Ctrl+C stops
# open http://localhost:8100        # customer portal, operations console, AI agents, events
python scripts/demo_journey.py      # narrated end-to-end journey (in another terminal)
pytest -q tests                     # 12 end-to-end acceptance + guardrail tests
```
Docker: `docker compose -f deploy/docker-compose.yml up --build`.

## Agents over MCP
```bash
python -m agents.run_agent fulfillment --mode rules   # offline deterministic playbook
python -m agents.run_agent assurance                  # auto: uses Claude if credentials exist
python -m agents.run_agent billing --mode claude      # Claude (claude-opus-5-5) plans the tool calls
```
For Claude mode run `ant auth login` (or set `ANTHROPIC_API_KEY`). Each agent starts the MCP server over stdio and only
sees its allow-listed tools. Claude Desktop / Claude Code can use the same server: see `deploy/claude_desktop_config.json`
(or `claude mcp add oda-techco -- python -m mcp_server.server` from the repo root). Agent runs from the UI use the
gateway's `/api/agents/run`.

Guardrails (enforced in code, not only in prompts): no tool can approve a P2S change request; auto credits above ₹500
per bill wait for a supervisor and no credit can exceed the disputed amount; a held order can be retried once; the MCP
server refuses `run_collections` until the same date was previewed; agents report what needs a human.

## Demo script (UI)
1. **Customer portal** as Asha → buy *Fiber 100 Mbps* → pay the initial invoice → watch the 20-step order journey.
2. Tick *make the resource test fail* and buy *Mobile 399* as Vikram → order `held` → **Ops console → Fix & retry** (or run the Fulfillment agent).
3. Switch to Rahul → orders are rejected (no fibre coverage) or held (credit score 540).
4. **Ops → Billing**: generate *heavy* usage → *Run bill cycle* for this month (usage) and next month (rental + discount); tick *inject invoice exception* to see validation + reissue.
5. Customer → *Query* a bill for ₹200 → credited automatically; ₹900 → supervisor approval.
6. **Ops → Collections**: set the business date 5 / 20 / 50 days after the due date → reminder → suspension → bad debt.
7. **Ops → Assurance**: *Raise alarm* on a product → customer raises a ticket → *Diagnose* → *Resolve* → customer inbox shows the update → *Confirm fixed*.
   Repeat on the same product to open a P2S change → approve it as the change manager.
8. **AI agents** tab: run Fulfillment / Assurance / Billing agents against whatever is open.

## Limits (be explicit in training)
TMF APIs are TMF-*shaped* (resource names, states, main attributes), not certified conformance. Network, payment gateway
and finance ledger are simulated. No authentication — put OAuth2/OIDC on the gateway before any real use.

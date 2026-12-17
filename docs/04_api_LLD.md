# Low-level design — API catalogue

All services expose OpenAPI/Swagger at `http://localhost:<port>/docs`; through the gateway they are under `/api/<service>/…`.

| Service (port) | Endpoint | Purpose |
|---|---|---|
| catalog (8101) | `GET /productOffering[?category]`, `GET /productOffering/{id}` | TMF620 plans, prices, allowances, rates |
| party (8102) | `POST/GET /customer`, `GET /customer/{id}`, `GET/PATCH /billingAccount/{id}`, `POST /creditCheck` | TMF629/666 + credit authorisation |
| ordering (8103) | `POST /productOrder`, `GET /productOrder[?customerId&state]`, `POST /productOrder/{id}/paymentConfirmed`, `/retry`, `/cancel` | TMF622 capture + orchestration |
| fulfillment (8104) | `POST /serviceQualification` · `POST /serviceOrder`, `/serviceOrder/{id}/retry` · `GET /resourceOrder` · `GET/PATCH /product/{id}` · `GET /service`, `POST /service/{id}/reprovision` · `GET/PATCH /resource/{id}`, `POST /resource/{id}/reset` · `POST /serviceTest` | TMF645/641/652/637/638/639/702/653 |
| usage (8105) | `POST /usage`, `POST /usage/simulate`, `GET /usage`, `GET /usageSummary` | TMF635 mediation + TMF677-style summary |
| billing (8106) | `POST /customerBill/initial`, `POST /billRun`, `GET /customerBill[/{id}]`, `POST /customerBill/{id}/validate|reissue|applyPayment`, `PATCH /customerBill/{id}`, `GET /appliedCustomerBillingRate`, `POST/GET /billInquiry`, `POST /billInquiry/{id}/assess|approve` | TMF678 |
| payment (8107) | `POST/GET /payment`, `GET /ledger`, `POST /collections/run {asOf, dryRun}`, `GET /collectionCase` | TMF676 + dunning |
| trouble (8108) | `POST /alarm`, `POST /alarm/simulate`, `GET /alarm` · `POST/GET /troubleTicket`, `POST /troubleTicket/{id}/diagnose|resolve|close|billingResolved` · `GET /serviceProblem`, `/resourceTrouble`, `/problem`, `/changeRequest`, `POST /changeRequest/{id}/decision` | TMF642/621/656/655 |
| interaction (8109) | `POST /hub/events`, `GET /events`, `POST/GET /notification` | TMF688 hub, TMF681/683 |
| gateway (8100) | `/api/<svc>/<path>` proxy, `GET /api/health`, `POST /api/agents/run {agent, mode}`, `/ui/*` | edge |

## Key algorithms
* **Rating** (`billing.bill_run`): RC prorated by active days; rental of the activation month skipped when billed in advance;
  intro discount by month index since activation; usage = max(used − allowance, 0) × rate (international minutes have no allowance;
  data boosters add 20 GB); GST 18%; validation re-counts usage records and recomputes totals before distribution.
* **Dunning** (`payment.collections_run`): days overdue = asOf − dueDate; level 1 reminder, level 2 suspend all active products and set
  account `collection`, level 3 write off bill, account `writtenOff`, terminate products, post `6900-BadDebtExpense`. Full payment of overdue bills restores service.
* **Diagnosis** (`trouble.diagnose`): order of checks = account status → active alarms on the product's resources → service test → fair-usage → no fault found.
* **P2S trigger**: ≥ 2 resource troubles on the same resource within 30 days, no open problem → problem + change request `pendingApproval`.

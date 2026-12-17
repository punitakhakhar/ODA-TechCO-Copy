# Process → data → API → service traceability

Each row is one activity box from the supplied draw.io flows. "Entity" is the SID ABE stored by the service; "Code" is where it lives.

## Fulfillment (01_fulfillment.drawio)
| eTOM activity | Lane | SID entity | TMF API | Service · code |
|---|---|---|---|---|
| Customer order received | Customer Mgmt | Customer Order | TMF622 POST /productOrder | ordering · `create_order` |
| Determine Customer Order Feasibility | Customer Mgmt | Service Qualification | TMF645 | fulfillment · `qualify` |
| Authorize Credit | Customer Mgmt | Customer, Customer Account | TMF666 (+credit) | party · `credit_check` |
| Manage Order Fallout | Customer Mgmt | Customer Order (fallout) | TMF622 retry/cancel | ordering · `retry`, fulfillment · `retry_service_order` |
| Issue Customer Orders | Customer Mgmt | Customer Order, Customer Bill | TMF622 → TMF678 | ordering → billing · `initial_bill` |
| Track & Manage Customer Order Handling | Customer Mgmt | Customer Order milestones | TMF622 | ordering · `_orchestrate` |
| Design Solution | Service Ops | Service Specification (CFS/RFS) | TMF641 | fulfillment · `_run_service_order` |
| Allocate Specific Service Parameters | Service Ops | Resource (port, ONT, IP, SIM, MSISDN) | TMF639 | fulfillment · `_allocate_resources` |
| Issue Service Orders / Close Service Order | Service Ops | Service Order | TMF641 | fulfillment |
| Issue Resource Orders / Close Resource Order | Resource Ops | Resource Order | TMF652 | fulfillment |
| Allocate & Install / Configure & Activate Resource | Resource Ops | Resource (status) | TMF652/TMF702 | fulfillment |
| Test Resource / Test Service End-to-End | Resource/Service Ops | Service Test | TMF653 | fulfillment · `service_test` |
| Implement Configure & Activate Service | Service Ops | Service, Product | TMF638/TMF637 | fulfillment |
| Complete / Notify / Close Customer Order | Customer Mgmt | Customer Order, Party Interaction | TMF622, TMF681 | ordering · `_apply_so`, interaction |

## Billing & invoice (03_billing_invoice.drawio)
| eTOM activity | SID entity | TMF API | Service · code |
|---|---|---|---|
| Mediate / Enrich / Guide Billing Events | Product Usage | TMF635 | usage · `_mediate_enrich` |
| Perform Rating | Applied Customer Billing Rate | TMF678 | billing · `bill_run` |
| Apply Rate Level Discounts | ACBR (discount) | TMF678 | billing · `bill_run` (intro offer) |
| Aggregate Items For Charging | Customer Bill | TMF678 | billing · `_finalise` |
| Apply Pricing, Discounting, Adjustments & Rebates | ACBR (adjustment) | TMF678 | billing · `_apply_adjustment` |
| Create Customer Bill Invoice | Customer Bill | TMF678 | billing |
| Validate invoice against source events [control] | Customer Bill.validationErrors | TMF678 | billing · `_validate` |
| Resolve invoice exception [control] | Customer Bill (onHold → sent) | TMF678 | billing · `reissue` |
| Produce & Distribute Bill | Customer Bill, Party Interaction | TMF678, TMF681 | billing · `_distribute` |
| Create / Assess Customer Bill Inquiry | Customer Bill Inquiry | TMF678 (inquiry) | billing · `create_inquiry`, `assess` |
| Authorize Customer Bill Invoice Adjustment | Customer Bill Inquiry, ACBR | TMF678 | billing · `assess` / `approve` |
| Manage Customer Payments | Customer Payment, Ledger | TMF676 | payment · `pay` |
| Manage Customer Debt Collection | Collection Case, Ledger | TMF676 (+dunning) | payment · `collections_run` |

## Assurance (02_assurance.drawio + 08 design)
| eTOM activity | SID entity | TMF API | Service · code |
|---|---|---|---|
| Create Customer Problem Report | Trouble Ticket (customerProblem) | TMF621 | trouble · `_new_ticket` |
| Create Service Performance Degradation Report | Trouble Ticket (degradation), Alarm | TMF621, TMF642 | trouble · `raise_alarm` |
| Create Service Trouble Report / Track & Manage | Service Problem | TMF656 | trouble |
| Diagnose Service Problem | Service Test, Alarm, Product, Usage | TMF653, TMF642, TMF637, TMF635 | trouble · `diagnose` |
| Create / Localize / Correct / Close Resource Trouble | Resource Trouble | TMF656, TMF702 | trouble · `resolve` |
| Correct & Resolve Service Problem | Service | TMF638 | fulfillment · `reprovision_service` |
| Monitor / Analyze Service Quality · Service restored? | Service Test | TMF653 | trouble · `resolve` |
| Report / Close Service Trouble Report | Service Problem | TMF656 | trouble |
| Correct & Recover / Close Customer Problem | Trouble Ticket, Party Interaction | TMF621, TMF681 | trouble · `close` |
| P2S: recurrence → root cause → change → approval | Problem, Change Request | TMF655 | trouble · `_p2s_check`, `decide` |

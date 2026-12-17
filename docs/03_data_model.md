# Data model (SID-aligned)

Runtime storage is a JSON document per entity in each service's own SQLite DB (`common/store.py`). The relational target
model below is what you would deploy on PostgreSQL — the JSON fields map 1:1.

```mermaid
erDiagram
  CUSTOMER ||--|| BILLING_ACCOUNT : has
  CUSTOMER ||--o{ PRODUCT_ORDER : places
  PRODUCT_ORDER ||--|{ PRODUCT_ORDER_ITEM : contains
  PRODUCT_ORDER_ITEM }o--|| PRODUCT_OFFERING : references
  PRODUCT_OFFERING ||--|{ PRODUCT_OFFERING_PRICE : priced_by
  PRODUCT_ORDER ||--o| SERVICE_ORDER : delivered_by
  SERVICE_ORDER ||--|{ RESOURCE_ORDER : decomposes_to
  PRODUCT_ORDER_ITEM ||--o| PRODUCT : creates
  PRODUCT ||--|{ SERVICE : realised_by
  SERVICE ||--|{ RESOURCE : supported_by
  PRODUCT ||--o{ USAGE : generates
  BILLING_ACCOUNT ||--o{ CUSTOMER_BILL : billed_on
  CUSTOMER_BILL ||--|{ APPLIED_CUSTOMER_BILLING_RATE : itemised_by
  CUSTOMER_BILL ||--o{ PAYMENT : settled_by
  CUSTOMER_BILL ||--o{ BILL_INQUIRY : disputed_by
  CUSTOMER_BILL ||--o| COLLECTION_CASE : chased_by
  PAYMENT ||--o{ LEDGER_ENTRY : posts
  CUSTOMER ||--o{ TROUBLE_TICKET : raises
  TROUBLE_TICKET ||--o| SERVICE_PROBLEM : tracked_as
  RESOURCE ||--o{ ALARM : raises
  RESOURCE ||--o{ RESOURCE_TROUBLE : has
  RESOURCE_TROUBLE }o--o| PROBLEM : grouped_into
  PROBLEM ||--o| CHANGE_REQUEST : fixed_by
  CUSTOMER ||--o{ PARTY_INTERACTION : notified_by
```

| Entity (SID ABE) | Owner service | Key attributes | States |
|---|---|---|---|
| Customer / Party | party | id, name, email, phone, address.pincode, creditScore, billingAccountId | active |
| Billing Account (Customer Account) | party | id, customerId, billCycleDay, paymentMethod, creditLimit, dunningLevel | active, collection, writtenOff |
| Product Offering (+Price, Spec) | catalog | id, category, productOfferingPrice[oneTime/recurring], allowances, usageRates, discount, productSpecification{cfs, rfs[]} | Launched |
| Product Order (+Items, milestones) | ordering | id, customerId, items[], pincode, initialBillId, serviceOrderId, fallout, milestones[] | acknowledged, rejected, held, pendingPayment, inProgress, completed, cancelled |
| Service Qualification | fulfillment | productOfferingId, pincode, qualificationResult, reason | qualified, unqualified |
| Service Order / Resource Order | fulfillment | productOrderId, items[], steps[], fallout, attempts | inProgress, held, completed |
| Product (inventory) | fulfillment | productOfferingId, customerId, billingAccountId, startDate, characteristics, serviceIds, resourceIds | active, suspended, terminated |
| Service / Resource (inventory) | fulfillment | type (OLT-PORT, ONT, IP, SIM, MSISDN, PCRF), name, operationalState | reserved, installed, active · enable/degraded/disable |
| Service Test | fulfillment | productId, results[], overall | pass, fail |
| Usage | usage | productId, usageType, quantity, unit, usageDate, period, billingAccountId | guided |
| Customer Bill | billing | billType (initial/cycle), period, billLines[], subTotal, taxAmount, totalAmount, amountDue, paymentDueDate, chargeSummary, validationErrors | new, onHold, sent, partiallyPaid, settled, writtenOff |
| Applied Customer Billing Rate | billing | chargeType (oneTime/recurring/usage/discount/adjustment), quantity, unitRate, amount, productId | – |
| Bill Inquiry | billing | billId, disputedAmount, assessment, resolution, troubleTicketId | acknowledged, pendingApproval, resolved, closed |
| Payment | payment | billId, amount, method, gatewayRef | succeeded, declined |
| Collection Case | payment | billId, dunningLevel, history[] | open, closed (paid / writtenOff) |
| Ledger Entry (Finance) | payment | entryType (payment/badDebt), glAccount, amount, reference | – |
| Trouble Ticket | trouble | ticketType, category, productId, diagnosis.rootCause, workflow[], resolution | acknowledged, inProgress, pending, resolved, closed |
| Alarm | trouble | resourceId, severity, probableCause | raised, cleared |
| Service Problem / Resource Trouble | trouble | troubleTicketId, rootCause / resourceId | submitted, inProgress, resolved / closed |
| Problem / Change Request | trouble | occurrences, rootCause / description, risk, rollbackPlan, window, approver | rootCauseIdentified, closed / pendingApproval, implemented, rejected |
| Party Interaction / Event | interaction | customerId, channel, subject, message / eventType, source, event | delivered |

See `docs/03_data_model.sql` for the PostgreSQL DDL.

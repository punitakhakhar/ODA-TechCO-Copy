# High-level design — TechCo ODA reference build

## 1. Component map (ODA components → deployables)
```mermaid
flowchart LR
  subgraph Engagement
    UI[Customer portal + Ops console<br/>ui/]:::eng --> GW[API gateway :8100]
    AG[AI agents<br/>fulfillment / assurance / billing]:::ai --> MCP[MCP server<br/>mcp_server/server.py]:::ai --> GW
  end
  subgraph Core Commerce
    CAT[catalog :8101<br/>TMFC001 · TMF620]
    ORD[ordering :8103<br/>TMFC002/003 · TMF622]
    USG[usage :8105<br/>TMFC040 · TMF635]
    BIL[billing :8106<br/>TMFC031/030/035 · TMF678]
  end
  subgraph Party
    PTY[party :8102<br/>TMFC028/024 · TMF632/629/666]
    PAY[payment :8107<br/>TMFC029/036 · TMF676]
    INT[interaction :8109<br/>TMFC023 · TMF683/681 + event hub]
  end
  subgraph Production
    FUL[fulfillment :8104<br/>TMFC007/011/005/008/012/055/009<br/>TMF641/652/637/638/639/653/645]
    TRB[trouble :8108<br/>T2R · TMFC043 · P2S<br/>TMF621/642/656/655]
  end
  GW --> CAT & ORD & USG & BIL & PTY & PAY & INT & FUL & TRB
  ORD -->|TMF645 / TMF641| FUL
  ORD -->|credit| PTY
  ORD -->|initial invoice| BIL
  PAY -->|apply payment| BIL
  PAY -->|paymentConfirmed| ORD
  PAY -->|suspend / terminate| FUL
  BIL -->|TMF637 products| FUL
  BIL -->|TMF677 usage summary| USG
  TRB -->|TMF653 test / TMF702 reset| FUL
  TRB -->|bill inquiry| BIL
  classDef ai fill:#efe9ff,stroke:#5b3cc4
  classDef eng fill:#eef6ff,stroke:#175cd3
```
Production split: `fulfillment` and `trouble` each bundle several ODA components so the demo runs as 10 processes; their
routers are already grouped per TMF API, so they can be split into separate deployables without changing contracts.

## 2. Order-to-Cash sequence (07_ODA_O2C_component_design)
```mermaid
sequenceDiagram
  actor C as Customer
  participant O as ordering (TMF622)
  participant F as fulfillment (TMF645/641/652)
  participant P as party (TMF666)
  participant B as billing (TMF678)
  participant Pay as payment (TMF676)
  participant I as interaction (CRM)
  C->>O: POST productOrder
  O->>F: serviceQualification (feasibility)
  O->>P: creditCheck
  O->>B: customerBill/initial (OTC + advance rental + GST)
  O-->>I: notify "payment due"
  C->>Pay: POST payment
  Pay->>B: applyPayment → settled
  Pay->>O: paymentConfirmed
  O->>F: serviceOrder → design, allocate, resource order, install, activate, test, inventory
  F-->>O: completed (product ids) / held (fallout)
  O-->>I: notify "service active"
  Note over B: monthly: billRun → rate RC + usage → validate → distribute
  Note over Pay: collections/run → reminder → suspend → write-off + ledger
```

## 3. Trouble-to-Resolve / Problem-to-Solution (08_ODA_T2R_P2S_component_design)
```mermaid
sequenceDiagram
  actor C as Customer
  participant T as trouble (TMF621/642/656)
  participant F as fulfillment (TMF653/702/639)
  participant I as interaction (CRM)
  actor H as Change manager
  C->>T: POST troubleTicket
  T-->>I: "we received your complaint"
  T->>F: serviceTest + inventory; T checks alarms, usage, account
  T->>T: root cause (resource / service / policy / account / none)
  T->>F: resource reset (TMF702) or service reprovision
  T->>F: re-test → pass
  T-->>I: "your issue is resolved"
  C->>T: confirm → close → "ticket closed"
  T->>T: recurrence ≥ 2 on same resource → problem + change request (pendingApproval)
  H->>T: approve (no agent tool exists for this)
  T->>F: durable change (optics/firmware)
```

## 4. Cross-cutting decisions
| Concern | Decision |
|---|---|
| Data ownership | Database per service (SQLite file under `data/`), JSON documents per SID entity |
| Integration | Synchronous REST for commands; events to the hub for audit/notifications (best-effort) |
| Bill ownership | Billing service is the single TMF678 provider (O2C design note) |
| Time travel | `asOf` / `period` parameters let you run future cycles and dunning in a demo |
| AI safety | Agents are MCP clients with per-domain tool allow-lists; approvals are human-only endpoints |
| Observability | Every business step is logged as an eTOM milestone on the entity + a hub event |
| Security (to add) | OAuth2/OIDC at gateway, mTLS between services, PII masking in events |

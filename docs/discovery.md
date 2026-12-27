# Dellivery NDR Rescue — Discovery & Pilot Scope Note

**Author:** Forward Deployed Engineer (5-Day Placement)  
**Client Sponsor:** Ritu Malhotra (Head of Last-Mile Operations, Dellivery)  
**Date:** December 2026  

---

## 1. Users & Stakeholders

| Stakeholder | Role & Pain Point | Primary Need in Pilot |
| :--- | :--- | :--- |
| **Customers (COD Shoppers)** | Receive first-attempt failed COD deliveries across India (`en`, `hinglish`, `hi` Devanagari, `ta` Tamil script). | Fast, low-friction WhatsApp-style resolution in their own language/script without phone tag. |
| **NDR Desk (Fatima + 40 Gurugram Agents)** | Manually call customers from spreadsheets; reach only ~35%, often after couriers mark RTO. | Automated first outreach + structured capture, with live visibility and 1-click **Human Takeover** for edge cases. |
| **Last-Mile Ops Head (Ritu)** | Pilot brands have **31% RTO rate** (₹150–₹200 two-way freight loss/RTO); brands are churning; finance caps AI cost at **< ₹10/rescued shipment**. | Measurable RTO reduction, fast TTR, transparent unit economics (₹ cost vs. ₹ saved), and zero brand-policy violations. |
| **TMS Engineering (Karan)** | Legacy TMS capped at **30 req/min**, suffers random `5xx`/dropped write responses, and drops webhook events. | Rate-limited, retry-safe client using `Idempotency-Key` + `GET /v1/pincodes/{pincode}` validation so couriers are never double-booked. |
| **D2C Brands (10 Pilot / 2,000 Total)** | Sensitive to unauthorized discounts/refunds and inconsistent tone across brands. | Per-brand tone/action policies and strict guardrails prohibiting refund/discount promises. |

---

## 2. Current ("As-Is") Process vs. Pilot ("To-Be") Workflow

1. **Today:** ~18% of COD orders fail on attempt 1 (`CUSTOMER_NOT_REACHABLE` 38%, `ADDRESS_ISSUE` 23%, `FUTURE_DELIVERY_REQUESTED` 14%, `CUSTOMER_REFUSED` 13%, `COD_NOT_READY` 12%). Spreadsheet export lags → Gurugram desk reaches ~35% by phone → missed cutoffs trigger avoidable RTOs (₹150–₹200 loss each).
2. **Pilot Target:** Webhook + paginated TMS poller ingests NDRs immediately → PII-masked multilingual AI reaches customers within **30 minutes** on WhatsApp-style chat → validates date/slot (today..+3 days IST, no Sundays) or pincode (`GET /v1/pincodes/{pincode}`) → confirms details back → performs **idempotent TMS write-back** → logs per-shipment timeline → escalates non-responders after **1 reminder** (plus optional **Outbound Voice Call** fallback) to the Ops Console.

---

## 3. Success Metrics (4-Week Pilot Targets)

| Metric | Baseline (Today) | 4-Week Target | Measurement Method |
| :--- | :--- | :--- | :--- |
| **Pilot Brand RTO Rate** | 31% | **< 24%** | Closed RTOs / total pilot NDRs |
| **Re-attempt Delivery Success** | ~35% reach | **> 70%** | Rescheduled/address-fixed shipments delivered on next attempt |
| **First Outreach Latency** | Hours (manual sheet) | **< 30 min** | `outreach.sent_at - ndr.attempted_at` |
| **Median Time to Resolve (TTR)** | > 4 hours | **< 2 hours** | `tms.write_succeeded_at - ndr.attempted_at` |
| **AI Cost per Rescued Shipment** | Manual call cost | **< ₹10** (target < ₹1) | Exact LLM token cost in INR / rescued count |
| **Safety & Courier Integrity** | Manual errors / double-runs | **0 double-bookings, 0 PII leaks** | Idempotency ledger + pre-LLM/log redaction audit |

---

## 4. Scope & Non-Scope (5-Day Pilot)

**In Scope:**
- Hybrid TMS ingestion (`GET /v1/ndr` paginated poller + `POST /v1/webhooks` receiver) with 30 rpm cap, `5xx`/`429` retries, and `Idempotency-Key` + `GET` reconciliation.
- Multilingual chat agent (`en`, `hinglish`, `hi`, `ta`) handling all 5 NDR reason codes, explicit confirmation, 1-reminder cap, `STOP` opt-out (`POST /opt-out`), polite abuse closure (no write-back), and no-promise guardrails.
- Live WhatsApp-style web chat, Ops Console (filters, timeline, human takeover, metrics), brand config, 300-case eval harness, and bonus pincode check + native HI/TA scripts + outbound voice call fallback.

**Explicitly Out of Scope:**
- Refund/discount/free-delivery authorization (blocked by policy; handed to brand support).
- Post-RTO reverse warehouse workflows, live courier GPS tracking, and production WhatsApp BSP/carrier billing (abstracted behind channel & voice adapters).

---

## 5. Key Risks & Mitigations

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **Lost TMS write response after server success** | Retrying blindly double-books courier (courier penalty). | Persist deterministic `Idempotency-Key` before POST; send header on retries AND reconcile via `GET /v1/shipments/{awb}` on timeouts/5xx. |
| **Dropped webhooks & 30 rpm rate limit** | Missed NDRs or `429` throttling stalls write-backs. | Paginated polling fallback + per-key <=28 rpm token bucket prioritizing write-backs over background polls. |
| **PII leakage to third-party LLM logs** | Legal/compliance breach on phone numbers & addresses. | Strip stored `phone`/`address` from LLM prompts; regex-redact PII before LLM calls & all logs; keep PII strictly local. |
| **Invalid pincodes / Sunday reschedules** | TMS rejects mutations or schedules invalid courier runs. | Enforce IST `[today..today+3]` non-Sunday rule and verify `GET /v1/pincodes/{pincode}` (`valid && serviceable`) prior to confirmation. |
| **Unauthorized discount/refund promises** | Brand bills Dellivery for unauthorized concessions. | Hard system-prompt rules + deterministic output guardrail blocking discount/refund commitments. |

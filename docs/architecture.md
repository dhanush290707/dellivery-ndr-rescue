# Architecture & Operations Guide

## 1. End-to-End Architecture

```text
  TMS Sandbox (30 rpm, 5xx, dropped responses)
       │  (1) Poll GET /v1/ndr + Webhook POST /api/webhooks/tms
       ▼
  Conversation Orchestrator (FastAPI)
       ├─► Pre-LLM Guardrails: STOP opt-out, abuse de-escalation, discount trap
       ├─► PII Masker: strips stored phone/address before LLM & redacts all logs
       ├─► Multilingual NLU (Gemini 2.5 Flash / OpenAI / Heuristic fallback)
       ├─► Validators: IST [today..today+3] non-Sunday + GET /v1/pincodes/{pin}
       └─► Confirmation State Machine ──► IdempotentWriteBackManager
                                                ├─► Persists WriteBackJob + Idempotency-Key
                                                ├─► Sends Idempotency-Key header to TMS
                                                └─► Reconciles via GET /v1/shipments/{awb} on dropped response
```

## 2. Idempotency Strategy (Zero Double Reschedules)
1. Before calling any TMS write endpoint, `IdempotentWriteBackManager` computes a deterministic `Idempotency-Key` (`dlv_<action>_<sha256(awb:action:canonical_payload)[:28]>`) and persists a `WriteBackJob` row inside SQLite under a per-AWB async lock.
2. Every `POST` write attaches `Idempotency-Key` so the TMS server deduplicates identical retries.
3. If the TMS drops the HTTP response after committing the write (e.g., `ReadTimeout` / `500`), `_reconcile()` queries `GET /v1/shipments/{awb}` and verifies whether `status`, `next_attempt`, `address`, `payment_mode`, or `opted_out` already reflects the target state. If so, it marks the job `CONFIRMED` (`WRITEBACK_RECONCILED`) and returns without issuing duplicate writes.

## 3. Walkthrough Preparation (Ops Head Role-Play & Rollout)
- **Explaining a wrong reschedule to Ritu:** Show the `TimelineEvent` ledger and `WriteBackJob` table—every reschedule requires explicit customer confirmation (`AWAITING_CONFIRMATION`), validates IST non-Sunday dates, and binds an `Idempotency-Key` so network retries cannot double-book a courier. If an ops agent or customer needs a correction, Human Takeover pauses AI immediately and issues an audited override.
- **5-Day Scoping Trade-offs:** Built a WhatsApp-style web simulator + DTMF/Web Speech voice fallback instead of waiting on Meta BSP template approvals or carrier SIP trunks, while keeping the channel/voice interfaces decoupled for Week-2 production wiring.
- **Week-1 Rollout Metrics:** Track (1) outreach latency `< 30m`, (2) customer response & confirmation rate by language/script, (3) pincode rejection rate, (4) TMS `429`/`5xx`/reconciled write ratio, (5) Human Takeover rate, and (6) live AI ₹ cost per rescued shipment (`< ₹10` target).

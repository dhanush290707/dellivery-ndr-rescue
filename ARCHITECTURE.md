# Architecture — Dellivery NDR Rescue

## 1. System Diagram

```text
  Dellivery TMS Sandbox (30 rpm, flaky 5xx, dropped write responses)
       │  (1) Paginated Poll (GET /v1/ndr) + Webhook (POST /api/webhooks/tms)
       ▼
  FastAPI Orchestrator (backend/app/agent/orchestrator.py)
       ├─► Pre-LLM Guardrails: STOP opt-out, abuse de-escalation, discount/refund block
       ├─► Entity-Aware PII Masker: strips customer name/phone/address before LLM & logs
       ├─► Multilingual NLU (Gemini 3.5 Flash Lite + deterministic fallback)
       ├─► Validators: IST [today..+3d] non-Sunday + live GET /v1/pincodes/{pincode}
       └─► Confirmation State Machine ──► IdempotentWriteBackManager
                                                ├─► Persists WriteBackJob + Idempotency-Key
                                                ├─► Sends Idempotency-Key header to TMS
                                                └─► Reconciles via GET /v1/shipments/{awb} on dropped responses
       │
       ├──► WhatsApp-Style Web Chat + Outbound AI Voice Fallback (TTS/DTMF)
       ├──► Automated Eval Hooks (/api/eval/conversations & /messages)
       └──► Ops Console (Filters, Slide-over Drawer, Human Takeover, Timeline, Metrics)
```

---

## 2. Data Model (`backend/app/db/models.py`)

| Table | Key Columns | Purpose |
| :--- | :--- | :--- |
| **`shipments`** | `awb` (PK), `ndr_id`, `tms_api_key`, `brand`, `reason_code`, `payment_mode`, `cod_amount`, `customer_name`, `customer_phone`, `preferred_language`, `address_*`, `status`, `next_attempt_date`, `next_attempt_slot`, `payment_link`, `opted_out`, `resolved_at` | Canonical shipment state synced from TMS NDRs and updated upon verified write-backs. |
| **`conversations`** | `id` (PK), `awb` (FK), `tms_api_key`, `state`, `detected_language`, `human_takeover`, `reminder_sent`, `voice_call_triggered`, `pending_action_json`, `input_tokens`, `output_tokens`, `cost_inr` | Per-thread state machine, language tracking, pending confirmation payload, and LLM token/₹ cost ledger. |
| **`messages`** | `id` (PK), `conversation_id` (FK), `sender` (`agent\|customer\|ops\|voice`), `text`, `masked_text`, `language`, `created_at` | Stores both Ops display transcript and PII-masked audit log text. |
| **`timeline_events`** | `id` (PK), `awb` (FK), `conversation_id`, `event_type`, `detail`, `masked_detail`, `metadata_json`, `created_at` | Immutable per-shipment audit trail of ingestion, outreach, pincode checks, reminders, voice calls, takeovers, and TMS writes. |
| **`writeback_jobs`** | `id` (PK), `awb`, `action_type`, `idempotency_key` (UNIQUE), `payload_json`, `status` (`PENDING\|SENT\|CONFIRMED\|FAILED`), `attempts`, `last_error`, `response_json` | Guarantees zero double-reschedules across retries and dropped TMS HTTP responses. |
| **`brand_configs`** | `brand_name` (PK), `tone`, `allowed_actions_json`, `supported_languages_json`, `max_reminders`, `custom_instructions` | Per-brand policies for all 10 pilot D2C brands. |

---

## 3. Idempotency & Dropped-Response Reconciliation
1. Before calling any TMS write endpoint, `IdempotentWriteBackManager` computes `dlv_<action>_<sha256(awb:action:canonical_payload)[:28]>` and persists a `WriteBackJob` row under a per-AWB async lock.
2. Every `POST` write attaches `Idempotency-Key` so the TMS server deduplicates identical retries.
3. If the TMS drops the response or returns `5xx`/timeout after committing the write, `_reconcile()` queries `GET /v1/shipments/{awb}` and checks whether `status`, `next_attempt`, `address`, `payment_mode`, or `opted_out` already reflects the target state—marking the job `CONFIRMED` (`WRITEBACK_RECONCILED`) without issuing duplicate courier runs.

---

## 4. Scoping Trade-Offs & Week-1 Rollout Plan
- **5-Day Trade-Offs:** Used a WhatsApp-style web simulator + browser TTS/DTMF voice fallback instead of waiting on Meta Business BSP template approvals or carrier SIP trunks, and SQLite for single-container Cloud Run portability (swappable to Postgres via `DATABASE_URL` + Redis queues in production).
- **Week-1 Rollout Metrics:** Monitor (1) outreach latency `< 30m`, (2) response & confirmation rate by language/script, (3) pincode rejection rate, (4) TMS `429`/`5xx`/reconciled write ratio, (5) Human Takeover rate, and (6) live AI ₹ cost per rescued shipment (`< ₹10` finance cap).

# Dellivery NDR Rescue — AI WhatsApp Agent & Ops Console

Multilingual AI NDR (Non-Delivery Report) recovery agent for Dellivery D2C COD shipments, built with FastAPI, Gemini 2.5 Flash (with OpenAI & deterministic fallback support), SQLite/SQLAlchemy, and a React + Tailwind Ops Console & WhatsApp Simulator.

## Live Deployment & Repo Docs
- **Live App:** https://dellivery-ndr-rescue-128807472952.us-central1.run.app/
- **Architecture & Data Model:** [`ARCHITECTURE.md`](ARCHITECTURE.md)
- **Discovery Note:** [`docs/discovery.md`](docs/discovery.md)
- **TMS API Spec:** [`docs/tms_api_spec.md`](docs/tms_api_spec.md)

## Feature Status & AI Usage Summary
| Area | Status | Notes |
| :--- | :--- | :--- |
| M1–M6 Core (Discovery, TMS Client, Agent, Write-Back, Ops Console, Safety) | Implemented | Full `<=28 rpm` rate limiting, `Idempotency-Key` + `GET` reconciliation, PII masking, `STOP` opt-out |
| G1 Eval Harness (`eval/run_eval.py`) | Implemented | **300/300 (100%)** across EN, Hinglish, Hindi, Tamil; `0` PII leaks, `0` false promises |
| G2 Brand Config | Implemented | Live tone, allowed actions, and supported languages for 10 pilot D2C brands |
| Bonus (+30) | Implemented | Live `GET /v1/pincodes/{pin}` check, native Hindi & Tamil scripts, Outbound Voice TTS/DTMF fallback |
| LLM Provider & Usage | Active | `gemini-3.5-flash-lite` (~₹0.017/turn, well below ₹10/rescue cap) with automatic `_heuristic_parse` fallback |

*(No login required: open the live URL, click **Provision Demo Tenant & Sync** in the Ops Console to auto-generate a sandbox key, or inspect preloaded eval metrics under **300-Case Eval**.)*

## Features Implemented
- **M1 Discovery Note:** [`docs/discovery.md`](docs/discovery.md) (users, current spreadsheet process, 4-week metrics, scope/non-scope, risks).
- **M2 Resilient TMS Client:** Per-key `<= 28 req/min` sliding-window rate limiter, `429 Retry-After` & `5xx` exponential backoff, paginated `GET /v1/ndr` poller + `POST /api/webhooks/tms`, and `Idempotency-Key` + `GET /v1/shipments/{awb}` dropped-response reconciliation.
- **M3 Multilingual Conversation Agent:** Reason-specific openers for all 5 NDR codes (`CUSTOMER_NOT_REACHABLE`, `ADDRESS_ISSUE`, `FUTURE_DELIVERY_REQUESTED`, `CUSTOMER_REFUSED`, `COD_NOT_READY`), replies in **English, Hinglish, Hindi (Devanagari), and Tamil (Tamil script)**, IST `[today..+3d]` non-Sunday date check, confirmation turn before write-back, max 1 reminder, polite abuse closure (no write-back), and off-topic redirection.
- **M4 Write-Back & Timeline:** Idempotent mutations for `/reattempt`, `/address`, `/payment-mode`, `/rto`, and `/opt-out` with full per-shipment `TimelineEvent` ledger.
- **M5 Ops Console & WhatsApp Chat:** Live KPI metrics, filterable NDR queue, PII-masked log toggle, 1-click **Human Takeover**, manual TMS overrides, and realistic WhatsApp Customer Simulator.
- **M6 Safety & PII Masking:** Zero stored phone/address in LLM prompts, regex + logging filter PII scrubbing, `STOP` opt-out lock + TMS `/opt-out`, and zero refund/discount promises.
- **G1 & G2:** 300-conversation eval harness (`eval/run_eval.py` — **300/300 = 100.0%**) with ₹ cost/rescue tracking, plus live per-brand configuration for all 10 pilot brands.
- **Bonus (+30):** Live `GET /v1/pincodes/{pincode}` serviceability check, native Hindi & Tamil script replies, and interactive **Outbound AI Voice Call** (TTS + DTMF IVR fallback) for non-responders.

## Automated Eval Hooks
Guarded by `ENABLE_EVAL_HOOKS=true`:
- `POST /api/eval/conversations` with `{"awb", "tms_api_key"}` -> `{"conversation_id", "messages": [{"text"}]}`
- `POST /api/eval/conversations/{id}/messages` with `{"text"}` -> `{"messages": [{"text"}]}` (synchronously completes TMS write-backs before returning).

## Local Setup

```bash
# 1. Backend
cp .env.example .env
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
cd backend && uvicorn app.main:app --reload --port 8000

# 2. Frontend (separate terminal for dev, or build into frontend/dist)
cd frontend
npm install
npm run build   # served automatically by FastAPI on http://localhost:8000
```

## Tests & 300-Conversation Eval

```bash
backend/.venv/bin/pytest backend/tests -v
backend/.venv/bin/python eval/run_eval.py
```

## Docker Deployment

```bash
docker build -t dellivery-ndr-rescue .
docker run -p 8000:8000 -e ENABLE_EVAL_HOOKS=true -e GEMINI_API_KEY=... dellivery-ndr-rescue
```

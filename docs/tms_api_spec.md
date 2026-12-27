# Dellivery TMS Sandbox API Specification (Ground Truth)

- **Base URL:** `https://d2fx6o52qv8n2b.cloudfront.net`
- **Authentication:** `Authorization: Bearer <key>` (create a tenant key via `POST /v1/sandbox/tenants` with `{"name": "..."}`)
- **Limits & Reliability:**
  - Rate limit: **30 requests per minute per key** (`429` + `Retry-After` header)
  - Service is flaky: random `5xx` errors (retry with exponential backoff) and occasional dropped HTTP responses on writes that succeeded.
- **Idempotency:**
  - All `POST` write endpoints accept an `Idempotency-Key` header.
  - Persist deterministic `Idempotency-Key` before calling TMS, attach it on all retries, and reconcile via `GET /v1/shipments/{awb}` on dropped responses/timeouts.
- **Re-attempt Date & Slot Rules:**
  - Dates MUST be between **today and 3 days ahead in IST (`Asia/Kolkata`)**, and **NEVER Sunday**.
  - Valid slots: `morning | afternoon | evening`.

## Endpoints

| Method | Path | Request / Query | Purpose |
| :--- | :--- | :--- | :--- |
| `POST` | `/v1/sandbox/tenants` | `{"name": "..."}` | Create sandbox tenant & receive `api_key` |
| `POST` | `/v1/sandbox/ndr` | `{"reason_code": "...", "language": "...", "customer_name": "..."}` | Create a fresh test NDR |
| `GET` | `/v1/ndr` | `?status=open\|closed&page=1&per_page=50` or `?awb=...` | Paginated NDR list (`next_page` is `null` at end) |
| `GET` | `/v1/shipments/{awb}` | — | Shipment details, status, and timeline |
| `GET` | `/v1/pincodes/{pincode}` | — | Live pincode serviceability (`valid`, `serviceable`) |
| `POST` | `/v1/shipments/{awb}/reattempt` | `{"date": "YYYY-MM-DD", "slot": "morning\|afternoon\|evening", "note": "..."}` | Schedule delivery re-attempt |
| `POST` | `/v1/shipments/{awb}/address` | `{"line1": "...", "landmark": "...", "city": "...", "pincode": "..."}` | Update delivery address |
| `POST` | `/v1/shipments/{awb}/payment-mode` | `{"mode": "prepaid"}` | Switch COD shipment to prepaid (returns `payment_link`) |
| `POST` | `/v1/shipments/{awb}/rto` | `{"reason": "..."}` | Confirm Return-to-Origin (RTO) |
| `POST` | `/v1/shipments/{awb}/opt-out` | `{}` | Opt customer out of further messages |
| `POST` | `/v1/webhooks` | `{"url": "..."}` | Register webhook for `ndr.created` events |

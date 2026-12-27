import asyncio
import logging
import random
import time
from collections import defaultdict, deque
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class TMSError(Exception):
    def __init__(self, message: str, status_code: int | None = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class PerKeyRateLimiter:
    """Sliding-window rate limiter strictly capped per API key (<= 28 req/min by default)."""

    def __init__(self, max_requests: int = 28, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._calls: dict[str, deque[float]] = defaultdict(deque)
        self._cooldown_until: dict[str, float] = defaultdict(float)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def acquire(self, api_key: str) -> None:
        key_id = api_key or "anonymous"
        async with self._locks[key_id]:
            while True:
                now = time.monotonic()
                cooldown = self._cooldown_until.get(key_id, 0.0)
                if cooldown > now:
                    await asyncio.sleep(cooldown - now)
                    now = time.monotonic()

                q = self._calls[key_id]
                while q and (now - q[0]) >= self.window_seconds:
                    q.popleft()

                if len(q) < self.max_requests:
                    q.append(now)
                    return

                wait_time = self.window_seconds - (now - q[0]) + 0.05
                await asyncio.sleep(max(wait_time, 0.05))

    def set_cooldown(self, api_key: str, retry_after_seconds: float) -> None:
        key_id = api_key or "anonymous"
        target = time.monotonic() + max(retry_after_seconds, 0.5)
        if target > self._cooldown_until[key_id]:
            self._cooldown_until[key_id] = target


class TMSClient:
    """Async TMS client with per-key rate limiting, 429/5xx backoff, pagination, and Idempotency-Key support."""

    def __init__(
        self,
        base_url: str | None = None,
        rate_limiter: PerKeyRateLimiter | None = None,
        max_retries: int | None = None,
        retry_base_delay: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.tms_base_url).rstrip("/")
        self.rate_limiter = rate_limiter or PerKeyRateLimiter(max_requests=settings.tms_rate_limit_rpm)
        self.max_retries = max_retries if max_retries is not None else settings.tms_max_retries
        self.retry_base_delay = retry_base_delay if retry_base_delay is not None else settings.tms_retry_base_delay
        self._transport = transport
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(15.0, connect=8.0),
            transport=self._transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        api_key: str | None = None,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            await self.rate_limiter.acquire(api_key or "public")
            try:
                resp = await self._client.request(
                    method=method,
                    url=path,
                    params=params,
                    json=json_body,
                    headers=headers,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                logger.warning("TMS transport/timeout error on %s %s (attempt %s): %s", method, path, attempt + 1, type(exc).__name__)
                if attempt >= self.max_retries:
                    raise TMSError(f"TMS transport failure after {attempt + 1} attempts: {exc}") from exc
                await self._backoff(attempt)
                continue

            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", "2"))
                self.rate_limiter.set_cooldown(api_key or "public", retry_after)
                logger.warning("TMS 429 rate limit on %s %s; Retry-After=%ss", method, path, retry_after)
                if attempt >= self.max_retries:
                    raise TMSError("TMS rate limit exceeded", status_code=429, payload=resp.text)
                await asyncio.sleep(min(retry_after, 5.0))
                continue

            if resp.status_code >= 500:
                logger.warning("TMS %s on %s %s (attempt %s)", resp.status_code, method, path, attempt + 1)
                if attempt >= self.max_retries:
                    raise TMSError(f"TMS server error {resp.status_code}", status_code=resp.status_code, payload=resp.text)
                await self._backoff(attempt)
                continue

            if resp.status_code >= 400:
                detail = resp.text
                try:
                    detail = resp.json()
                except Exception:
                    pass
                raise TMSError(f"TMS client error {resp.status_code}: {detail}", status_code=resp.status_code, payload=detail)

            if not resp.content:
                return {}
            return resp.json()

        raise TMSError(f"TMS request failed: {last_exc}")

    async def _backoff(self, attempt: int) -> None:
        delay = self.retry_base_delay * (2**attempt) + random.uniform(0.0, self.retry_base_delay * 0.5)
        await asyncio.sleep(min(delay, 8.0))

    async def create_tenant(self, name: str) -> dict[str, Any]:
        return await self._request("POST", "/v1/sandbox/tenants", json_body={"name": name})

    async def create_sandbox_ndr(
        self,
        api_key: str,
        reason_code: str,
        language: str = "en",
        customer_name: str = "Aarav Mehta",
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/v1/sandbox/ndr",
            api_key=api_key,
            json_body={"reason_code": reason_code, "language": language, "customer_name": customer_name},
        )

    async def list_ndrs(
        self,
        api_key: str,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
        awb: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"page": page, "per_page": per_page}
        if awb:
            params["awb"] = awb
        else:
            params["status"] = status
        return await self._request("GET", "/v1/ndr", api_key=api_key, params=params)

    async def fetch_all_open_ndrs(self, api_key: str, per_page: int = 50, max_pages: int = 50) -> list[dict[str, Any]]:
        seen_awbs: set[str] = set()
        results: list[dict[str, Any]] = []
        page = 1
        while page <= max_pages:
            resp = await self.list_ndrs(api_key=api_key, status="open", page=page, per_page=per_page)
            items = resp.get("data", [])
            for item in items:
                awb = item.get("awb")
                if awb and awb not in seen_awbs:
                    seen_awbs.add(awb)
                    results.append(item)
            next_page = resp.get("next_page")
            if not next_page:
                break
            page = int(next_page)
        return results

    async def get_ndr_by_awb(self, api_key: str, awb: str) -> dict[str, Any] | None:
        resp = await self.list_ndrs(api_key=api_key, awb=awb, page=1, per_page=1)
        items = resp.get("data", [])
        return items[0] if items else None

    async def get_shipment(self, api_key: str, awb: str) -> dict[str, Any]:
        return await self._request("GET", f"/v1/shipments/{awb}", api_key=api_key)

    async def check_pincode(self, api_key: str, pincode: str) -> dict[str, Any]:
        return await self._request("GET", f"/v1/pincodes/{pincode}", api_key=api_key)

    async def register_webhook(self, api_key: str, url: str) -> dict[str, Any]:
        return await self._request("POST", "/v1/webhooks", api_key=api_key, json_body={"url": url})

    async def schedule_reattempt(
        self, api_key: str, awb: str, date_str: str, slot: str, note: str, idempotency_key: str
    ) -> dict[str, Any]:
        from app.agent.schemas import resolve_ist_delivery_date

        if slot not in {"morning", "afternoon", "evening"}:
            raise TMSError(f"Invalid reattempt slot: {slot}", status_code=400)
        valid_date, err = resolve_ist_delivery_date(date_str=date_str)
        if err or not valid_date:
            raise TMSError(f"Invalid reattempt date {date_str}: {err}", status_code=400)

        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/reattempt",
            api_key=api_key,
            json_body={"date": valid_date, "slot": slot, "note": note},
            idempotency_key=idempotency_key,
        )

    async def update_address(
        self,
        api_key: str,
        awb: str,
        line1: str,
        landmark: str,
        city: str,
        pincode: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/address",
            api_key=api_key,
            json_body={"line1": line1, "landmark": landmark, "city": city, "pincode": pincode},
            idempotency_key=idempotency_key,
        )

    async def switch_to_prepaid(self, api_key: str, awb: str, idempotency_key: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/payment-mode",
            api_key=api_key,
            json_body={"mode": "prepaid"},
            idempotency_key=idempotency_key,
        )

    async def confirm_rto(self, api_key: str, awb: str, reason: str, idempotency_key: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/rto",
            api_key=api_key,
            json_body={"reason": reason},
            idempotency_key=idempotency_key,
        )

    async def opt_out(self, api_key: str, awb: str, idempotency_key: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/shipments/{awb}/opt-out",
            api_key=api_key,
            json_body={},
            idempotency_key=idempotency_key,
        )

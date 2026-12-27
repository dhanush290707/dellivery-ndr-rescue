import json
import httpx
import pytest

from app.db.database import get_session_factory
from app.db.models import Shipment, TimelineEvent, WriteBackJob
from app.tms.client import PerKeyRateLimiter, TMSClient
from app.tms.writeback import IdempotentWriteBackManager
from sqlalchemy import select


@pytest.mark.asyncio
async def test_tms_retries_500_and_429_and_pagination():
    calls = {"ndr": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/ndr":
            calls["ndr"] += 1
            if calls["ndr"] == 1:
                return httpx.Response(500, json={"error": "random 500"})
            if calls["ndr"] == 2:
                return httpx.Response(429, headers={"Retry-After": "0.1"}, json={"error": "rate limit"})
            page = int(request.url.params.get("page", "1"))
            if page == 1:
                return httpx.Response(
                    200,
                    json={"data": [{"awb": "DLV1"}], "page": 1, "per_page": 50, "total": 2, "next_page": 2},
                )
            return httpx.Response(
                200,
                json={"data": [{"awb": "DLV2"}, {"awb": "DLV1"}], "page": 2, "per_page": 50, "total": 2, "next_page": None},
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    client = TMSClient(
        base_url="https://mock.tms.local",
        rate_limiter=PerKeyRateLimiter(max_requests=28),
        max_retries=4,
        retry_base_delay=0.01,
        transport=transport,
    )
    ndrs = await client.fetch_all_open_ndrs(api_key="k1")
    await client.close()
    assert [x["awb"] for x in ndrs] == ["DLV1", "DLV2"]
    assert calls["ndr"] == 4


@pytest.mark.asyncio
async def test_rate_limiter_enforces_cap():
    limiter = PerKeyRateLimiter(max_requests=3, window_seconds=0.3)
    await limiter.acquire("k_test")
    await limiter.acquire("k_test")
    await limiter.acquire("k_test")
    # 4th call must wait for window to slide
    import time
    t0 = time.monotonic()
    await limiter.acquire("k_test")
    elapsed = time.monotonic() - t0
    assert elapsed >= 0.25


@pytest.mark.asyncio
async def test_idempotent_writeback_reconciles_dropped_response(isolated_db):
    from app.agent.schemas import next_valid_ist_date
    valid_date = next_valid_ist_date().isoformat()
    post_count = 0
    seen_keys = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal post_count
        if request.url.path == "/v1/shipments/DLV999/reattempt":
            post_count += 1
            seen_keys.append(request.headers.get("Idempotency-Key"))
            # Simulate dropped response after server already persisted the reattempt!
            raise httpx.ReadTimeout("Lost response after server commit", request=request)
        if request.url.path == "/v1/shipments/DLV999":
            return httpx.Response(
                200,
                json={
                    "awb": "DLV999",
                    "status": "REATTEMPT_SCHEDULED",
                    "next_attempt": {"date": valid_date, "slot": "morning"},
                    "payment_mode": "COD",
                    "opted_out": False,
                },
            )
        return httpx.Response(404)

    client = TMSClient(
        base_url="https://mock.tms.local",
        max_retries=1,
        retry_base_delay=0.01,
        transport=httpx.MockTransport(handler),
    )
    wb = IdempotentWriteBackManager(tms_client=client)

    factory = get_session_factory()
    async with factory() as db:
        db.add(Shipment(awb="DLV999", ndr_id="NDR999", brand="Wakefit", reason_code="CUSTOMER_NOT_REACHABLE"))
        await db.commit()

        payload = {"date": valid_date, "slot": "morning", "note": "confirm"}
        res1 = await wb.execute_write(db, "k1", "DLV999", "reattempt", payload, conversation_id="c1")
        assert res1["status"] == "REATTEMPT_SCHEDULED"

        # Second call with identical payload must NOT hit POST again
        calls_before = post_count
        res2 = await wb.execute_write(db, "k1", "DLV999", "reattempt", payload, conversation_id="c1")
        assert res2["status"] == "REATTEMPT_SCHEDULED"
        assert post_count == calls_before
        assert len(set(seen_keys)) == 1

        job = (await db.execute(select(WriteBackJob).where(WriteBackJob.awb == "DLV999"))).scalar_one()
        assert job.status == "CONFIRMED"
        events = (await db.execute(select(TimelineEvent).where(TimelineEvent.awb == "DLV999"))).scalars().all()
        assert any(e.event_type == "WRITEBACK_RECONCILED" for e in events)

    await client.close()

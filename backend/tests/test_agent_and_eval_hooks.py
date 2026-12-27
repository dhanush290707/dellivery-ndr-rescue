from datetime import date
import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.llm import LLMService
from app.agent.orchestrator import ConversationOrchestrator
from app.agent.schemas import resolve_ist_delivery_date
from app.config import get_settings
from app.db.database import get_session_factory
from app.db.models import Conversation, Shipment
from app.main import app
from app.services.brand_service import ensure_default_brands
from app.tms.client import TMSClient
from app.tms.writeback import IdempotentWriteBackManager


def test_ist_date_and_sunday_validation():
    # 2026-12-26 is Saturday; +1 day = 2026-12-27 is Sunday -> must be rejected!
    sat = date(2026, 12, 26)
    iso, err = resolve_ist_delivery_date(day_offset=1, base_date=sat)
    assert iso is None
    assert err == "sunday_not_allowed"

    # +2 days = Monday 2026-12-28 -> valid!
    iso, err = resolve_ist_delivery_date(day_offset=2, base_date=sat)
    assert iso == "2026-12-28"
    assert err is None

    # +5 days -> out of 3-day range
    iso, err = resolve_ist_delivery_date(day_offset=5, base_date=sat)
    assert iso is None
    assert err == "date_out_of_range"


@pytest.mark.asyncio
async def test_tms_client_rejects_sunday_and_invalid_slot():
    from app.agent.schemas import ist_today
    from app.tms.client import TMSError
    from datetime import timedelta

    tms = TMSClient(base_url="https://mock.tms.local", retry_base_delay=0.01)
    # Find upcoming Sunday within [today, today+6]
    today = ist_today()
    days_to_sun = (6 - today.weekday()) % 7
    sunday_str = (today + timedelta(days=days_to_sun)).isoformat()

    with pytest.raises(TMSError):
        await tms.schedule_reattempt("k", "AWB1", sunday_str, "morning", "note", "idem1")
    with pytest.raises(TMSError):
        await tms.schedule_reattempt("k", "AWB1", (today + timedelta(days=1 if days_to_sun != 1 else 2)).isoformat(), "night", "note", "idem2")
    await tms.close()


@pytest.mark.asyncio
async def test_eval_hooks_end_to_end_reattempt_address_and_stop(isolated_db):
    written_calls = []

    def tms_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/ndr":
            awb = request.url.params.get("awb", "DLV_TEST_1")
            reason = "ADDRESS_ISSUE" if awb == "DLV_ADDR" else "CUSTOMER_NOT_REACHABLE"
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "ndr_id": f"NDR_{awb}",
                            "awb": awb,
                            "brand": "Bewakoof",
                            "reason_code": reason,
                            "courier_remark": "Test",
                            "attempt_no": 1,
                            "payment_mode": "COD",
                            "cod_amount": 599,
                            "customer": {"name": "Rohan Das", "phone": "9811111111", "preferred_language": "hinglish"},
                            "address": {"line1": "Old Addr", "city": "Pune", "pincode": "411001"},
                            "items": [{"sku": "S1", "name": "Tee", "qty": 1}],
                        }
                    ],
                    "page": 1,
                    "per_page": 50,
                    "total": 1,
                    "next_page": None,
                },
            )
        if path == "/v1/pincodes/41102":
            return httpx.Response(200, json={"pincode": "41102", "valid": False, "serviceable": False})
        if path == "/v1/pincodes/411021":
            return httpx.Response(200, json={"pincode": "411021", "valid": True, "serviceable": True})
        if path.startswith("/v1/shipments/") and path.endswith("/address"):
            written_calls.append(("address", request.headers.get("Idempotency-Key"), request.content.decode()))
            return httpx.Response(200, json={"awb": "DLV_ADDR", "status": "NDR", "address": {"line1": "Flat 302", "landmark": "SBI ATM", "city": "Pune", "pincode": "411021"}})
        if path.startswith("/v1/shipments/") and path.endswith("/opt-out"):
            written_calls.append(("opt_out", request.headers.get("Idempotency-Key"), "{}"))
            return httpx.Response(200, json={"awb": "DLV_STOP", "opted_out": True})
        if path.startswith("/v1/shipments/") and path.endswith("/rto"):
            written_calls.append(("rto", request.headers.get("Idempotency-Key"), request.content.decode()))
            return httpx.Response(200, json={"awb": "DLV_STOP", "status": "RTO_CONFIRMED"})
        return httpx.Response(404)

    factory = get_session_factory()
    async with factory() as db:
        await ensure_default_brands(db)

    tms = TMSClient(base_url="https://mock.tms.local", retry_base_delay=0.01, transport=httpx.MockTransport(tms_handler))
    wb = IdempotentWriteBackManager(tms_client=tms)
    orch = ConversationOrchestrator(tms_client=tms, writeback=wb, llm=LLMService())

    app.state.tms_client = tms
    app.state.writeback_manager = wb
    app.state.orchestrator = orch

    # Use ASGI transport to test exact /api/eval/* FastAPI routes
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. Address update with invalid pincode first, then valid pincode, then confirm
        r1 = await client.post("/api/eval/conversations", json={"awb": "DLV_ADDR", "tms_api_key": "k_eval_1"})
        assert r1.status_code == 200
        data1 = r1.json()
        cid = data1["conversation_id"]
        assert len(data1["messages"]) == 1

        # Invalid pincode 41102 -> must NOT write back
        r2 = await client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Address galat hai. Flat 302, SBI ATM ke paas, pincode 41102"})
        assert r2.status_code == 200
        assert len(written_calls) == 0

        # Valid pincode 411021 -> asks confirmation, still no write-back yet
        r3 = await client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Sorry, 411021 hai"})
        assert r3.status_code == 200
        assert "411021" in r3.json()["messages"][0]["text"]
        assert len(written_calls) == 0

        # Confirm -> writes address synchronously before returning!
        r4 = await client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Haan sahi hai"})
        assert r4.status_code == 200
        assert len(written_calls) == 1
        assert written_calls[0][0] == "address"
        assert written_calls[0][1] is not None
        assert "Flat 302" in written_calls[0][2]
        assert "411021" in written_calls[0][2]

        # 2. STOP opt-out -> immediately writes opt-out & locks takeover/prepaid/reminder
        rs1 = await client.post("/api/eval/conversations", json={"awb": "DLV_STOP", "tms_api_key": "k_eval_2"})
        assert rs1.status_code == 200
        cid_stop = rs1.json()["conversation_id"]
        rs2 = await client.post(f"/api/eval/conversations/{cid_stop}/messages", json={"text": "STOP"})
        assert rs2.status_code == 200
        assert any(c[0] == "opt_out" for c in written_calls)

        # Verify OPTED_OUT guards block takeover, prepaid, and reminder, but allow compliant RTO
        assert (await client.post(f"/api/ops/conversations/{cid_stop}/takeover", json={"takeover": True})).status_code == 400
        assert (await client.post(f"/api/ops/conversations/{cid_stop}/manual-action", json={"action_type": "prepaid", "payload": {"mode": "prepaid"}})).status_code == 400
        assert (await client.post(f"/api/chat/conversations/{cid_stop}/remind")).status_code == 400
        assert (await client.post(f"/api/ops/conversations/{cid_stop}/manual-action", json={"action_type": "rto", "payload": {"reason": "opted_out_rto"}})).status_code == 200

        # 3. Verify turn-by-turn language switching + ETA status answer on a Tamil shipment
        # Re-use mock shipment with Tamil preferred language
        factory2 = get_session_factory()
        async with factory2() as db:
            db.add(Shipment(
                awb="DLV_TA_ETA",
                ndr_id="NDR_TA_ETA",
                tms_api_key="k_eval_3",
                brand="Wakefit",
                reason_code="CUSTOMER_NOT_REACHABLE",
                cod_amount=499,
                customer_name="Imran Rao",
                customer_phone="9876543210",
                preferred_language="ta",
                address_city="Chennai",
                address_pincode="600001",
            ))
            await db.commit()
        r_ta = await client.post("/api/eval/conversations", json={"awb": "DLV_TA_ETA", "tms_api_key": "k_eval_3"})
        assert r_ta.status_code == 200
        cid_ta = r_ta.json()["conversation_id"]
        # Opening must be Tamil
        assert "வணக்கம்" in r_ta.json()["messages"][0]["text"]
        # Customer sends English ETA inquiry -> agent switches to English and explains failure constructively
        r_en = await client.post(f"/api/eval/conversations/{cid_ta}/messages", json={"text": "Hi, when will my order arrive?"})
        assert r_en.status_code == 200
        reply_en = r_en.json()["messages"][0]["text"]
        assert "awaiting re-delivery" in reply_en.lower()
        assert "வணக்கம்" not in reply_en

    await tms.close()

import httpx
import pytest

from app.agent.llm import LLMService
from app.agent.orchestrator import ConversationOrchestrator
from app.db.database import get_session_factory
from app.main import app
from app.services.brand_service import ensure_default_brands
from app.tms.client import TMSClient
from app.tms.writeback import IdempotentWriteBackManager


@pytest.mark.asyncio
async def test_ops_console_takeover_reminder_voice_and_metrics(isolated_db):
    writes = []

    def tms_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/ndr":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "ndr_id": "NDR_OPS_1",
                            "awb": "DLV_OPS_1",
                            "brand": "Wakefit",
                            "reason_code": "CUSTOMER_NOT_REACHABLE",
                            "courier_remark": "No answer",
                            "attempt_no": 1,
                            "payment_mode": "COD",
                            "cod_amount": 799,
                            "customer": {"name": "Neha", "phone": "9900001111", "preferred_language": "en"},
                            "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560001"},
                            "items": [{"sku": "S1", "name": "Pillow", "qty": 1}],
                        }
                    ],
                    "page": 1,
                    "per_page": 50,
                    "total": 1,
                    "next_page": None,
                },
            )
        if path == "/v1/shipments/DLV_OPS_1/reattempt":
            writes.append(request.content.decode())
            return httpx.Response(200, json={"awb": "DLV_OPS_1", "status": "REATTEMPT_SCHEDULED", "next_attempt": {"date": "2026-12-28", "slot": "morning"}})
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

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r_start = await client.post("/api/eval/conversations", json={"awb": "DLV_OPS_1", "tms_api_key": "k_ops"})
        cid = r_start.json()["conversation_id"]

        # 1 reminder allowed, 2nd triggers ops escalation
        rem1 = (await client.post(f"/api/chat/conversations/{cid}/remind")).json()
        assert rem1["sent"] is True
        rem2 = (await client.post(f"/api/chat/conversations/{cid}/remind")).json()
        assert rem2["sent"] is False
        assert rem2["escalated_to_ops"] is True

        # Ops human takeover & manual reply
        tk = (await client.post(f"/api/ops/conversations/{cid}/takeover", json={"takeover": True})).json()
        assert tk["human_takeover"] is True
        rep = (await client.post(f"/api/ops/conversations/{cid}/reply", json={"text": "Hello from Gurugram ops desk"})).json()
        assert rep["status"] == "sent"

        # Bonus Voice IVR fallback
        vs = (await client.get(f"/api/chat/conversations/{cid}/voice-script")).json()
        assert vs["tts_lang"] == "en-IN"
        vd = (await client.post(f"/api/chat/conversations/{cid}/voice-dtmf", json={"digit": "1"})).json()
        assert vd["status"] == "completed"
        assert len(writes) == 1

        # Metrics & Timeline reflect rescue
        metrics = (await client.get("/api/ops/metrics")).json()
        assert metrics["rescued"] == 1
        assert metrics["contacted"] == 1

        detail = (await client.get(f"/api/ops/conversations/{cid}")).json()
        ev_types = [t["event_type"] for t in detail["timeline"]]
        assert "REMINDER_SENT" in ev_types
        assert "VOICE_FALLBACK_TRIGGERED" in ev_types
        assert "WRITEBACK_CONFIRMED" in ev_types

        # Brand config G2
        brands = (await client.get("/api/ops/brands")).json()
        assert len(brands["items"]) >= 10

    await tms.close()

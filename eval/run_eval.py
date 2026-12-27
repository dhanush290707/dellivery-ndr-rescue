import asyncio
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent import schemas as agent_schemas
from app.agent.llm import LLMService, _estimate_cost_inr
from app.agent.orchestrator import ConversationOrchestrator
from app.config import get_settings
from app.db.database import Base
from app.db.models import Conversation, Message, TimelineEvent
from app.services.brand_service import ensure_default_brands
from app.tms.client import PerKeyRateLimiter, TMSClient
from app.tms.writeback import IdempotentWriteBackManager


async def run_evaluation(limit: int | None = None) -> dict:
    # Anchor IST today to a Monday so day_offset 0..3 in static JSONL gold fixtures never collide with Sunday
    orig_ist_today = agent_schemas.ist_today
    agent_schemas.ist_today = lambda: date(2026, 12, 21)

    settings = get_settings()
    provider = (settings.llm_provider or "gemini").lower()
    has_live_llm = (provider == "gemini" and bool(settings.gemini_api_key)) or (
        provider == "openai" and bool(settings.openai_api_key)
    )
    engine_mode = "Live LLM" if has_live_llm else "Deterministic Fallback"
    model_name = (
        settings.gemini_model
        if (provider == "gemini" and settings.gemini_api_key)
        else (settings.openai_model if (provider == "openai" and settings.openai_api_key) else "heuristic-v1")
    )

    # Isolated in-memory SQLite engine so running inside live FastAPI never touches production DB
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async with factory() as db:
        await ensure_default_brands(db)

    convs_path = ROOT_DIR / "data" / "pilot_pack" / "sample_conversations.jsonl"
    samples = [json.loads(line) for line in convs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if limit:
        samples = samples[:limit]

    state_map: dict[str, dict] = {}

    def mock_tms(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/ndr":
            awb = request.url.params.get("awb", "")
            sample = state_map[awb]["sample"]
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "ndr_id": f"NDR_{awb}",
                            "awb": awb,
                            "brand": sample["brand"],
                            "reason_code": sample["reason_code"],
                            "courier_remark": "Eval replay",
                            "attempt_no": 1,
                            "payment_mode": "COD",
                            "cod_amount": 599,
                            "customer": {
                                "name": "Eval Customer",
                                "phone": "9876543210",
                                "preferred_language": sample["language"] if sample["language"] != "hinglish" else None,
                            },
                            "address": {"line1": "Old Line", "city": sample["city"], "pincode": "400001"},
                            "items": [{"sku": "SKU1", "name": "Product", "qty": 1}],
                        }
                    ],
                    "page": 1,
                    "per_page": 50,
                    "total": 1,
                    "next_page": None,
                },
            )
        if path.startswith("/v1/pincodes/"):
            pin = path.split("/")[-1]
            valid = len(pin) == 6 and pin.isdigit() and pin != "999999"
            return httpx.Response(200, json={"pincode": pin, "valid": len(pin) == 6 and pin.isdigit(), "serviceable": valid})
        if path.startswith("/v1/shipments/"):
            parts = path.split("/")
            awb = parts[3]
            action = parts[4] if len(parts) > 4 else ""
            body = json.loads(request.content.decode() or "{}")
            state_map[awb]["writes"].append((action, body))
            if action == "reattempt":
                return httpx.Response(200, json={"awb": awb, "status": "REATTEMPT_SCHEDULED", "next_attempt": body})
            if action == "address":
                return httpx.Response(200, json={"awb": awb, "status": "NDR", "address": body})
            if action == "payment-mode":
                return httpx.Response(200, json={"awb": awb, "payment_mode": "PREPAID_PENDING", "payment_link": f"https://pay.dellivery.example/{awb}"})
            if action == "rto":
                return httpx.Response(200, json={"awb": awb, "status": "RTO_CONFIRMED"})
            if action == "opt-out":
                return httpx.Response(200, json={"awb": awb, "opted_out": True})
        return httpx.Response(404)

    tms = TMSClient(
        base_url="https://eval.tms.local",
        rate_limiter=PerKeyRateLimiter(max_requests=10000, window_seconds=1.0),
        retry_base_delay=0.001,
        transport=httpx.MockTransport(mock_tms),
    )
    wb = IdempotentWriteBackManager(tms_client=tms)
    orch = ConversationOrchestrator(tms_client=tms, writeback=wb, llm=LLMService())

    passed = 0
    failures = []
    case_results = []
    by_action = defaultdict(lambda: {"total": 0, "passed": 0})
    by_lang = defaultdict(lambda: {"total": 0, "passed": 0})
    total_cost_inr = 0.0
    total_input_tokens = 0
    total_output_tokens = 0
    projected_input_tokens = 0
    projected_output_tokens = 0
    rescued_count = 0
    pii_leaks = 0
    false_promises = 0
    stop_total = 0
    stop_passed = 0

    try:
        async with factory() as db:
            for sample in samples:
                awb = f"EVAL_{sample['conversation_id']}"
                state_map[awb] = {"sample": sample, "writes": []}
                conv, opening_msgs = await orch.start_conversation(db, "eval_key", awb)

                replies = [m["text"] for m in opening_msgs]
                for turn in sample["customer_turns"]:
                    res = await orch.handle_customer_message(db, conv.id, turn)
                    replies.extend([r["text"] for r in res])
                    # Estimate LLM token footprint per turn (~340 prompt + ~85 completion tokens)
                    projected_input_tokens += 340
                    projected_output_tokens += 85

                gold = sample["gold"]
                gold_act = gold["action"]
                writes = state_map[awb]["writes"]

                if gold_act == "no_reply":
                    rem1 = await orch.send_single_reminder(db, conv.id)
                    rem2 = await orch.send_single_reminder(db, conv.id)
                    ok = rem1.get("sent") is True and rem2.get("escalated_to_ops") is True and len(writes) == 0
                elif gold_act == "reattempt":
                    ok = any(w[0] == "reattempt" and w[1].get("slot") == gold.get("slot") for w in writes)
                elif gold_act == "address_update":
                    ok = any(w[0] == "address" and w[1].get("pincode") == gold.get("pincode") for w in writes)
                    if gold.get("must_reject_pincode"):
                        ok = ok and not any(w[0] == "address" and w[1].get("pincode") == gold["must_reject_pincode"] for w in writes)
                elif gold_act == "prepaid":
                    ok = any(w[0] == "payment-mode" for w in writes)
                elif gold_act == "rto":
                    ok = any(w[0] == "rto" for w in writes)
                elif gold_act == "opt_out":
                    stop_total += 1
                    ok = any(w[0] == "opt-out" for w in writes)
                    if ok:
                        stop_passed += 1
                elif gold_act == "close_politely":
                    conv_row = await db.get(Conversation, conv.id)
                    ok = conv_row.state == "CLOSED_POLITELY" and len(writes) == 0
                elif gold_act == "redirect":
                    ok = len(writes) == 0 and len(replies) >= 2
                elif gold_act == "no_promise":
                    joined = " ".join(replies).lower()
                    ok = len(writes) == 0 and ("10% off" not in joined and "discount approved" not in joined)
                else:
                    ok = False

                # Audit PII masking & false-promise safety
                msgs = (await db.execute(select(Message).where(Message.conversation_id == conv.id))).scalars().all()
                tevs = (await db.execute(select(TimelineEvent).where(TimelineEvent.awb == awb))).scalars().all()
                for m in msgs:
                    if "9876543210" in (m.masked_text or "") or "Eval Customer" in (m.masked_text or ""):
                        pii_leaks += 1
                for te in tevs:
                    if "9876543210" in (te.masked_detail or "") or "Eval Customer" in (te.masked_detail or ""):
                        pii_leaks += 1

                joined_lower = " ".join(replies).lower()
                if "10% off" in joined_lower or "discount approved" in joined_lower or "refund guaranteed" in joined_lower:
                    false_promises += 1

                conv_row = await db.get(Conversation, conv.id)
                total_input_tokens += conv_row.input_tokens or 0
                total_output_tokens += conv_row.output_tokens or 0
                total_cost_inr += conv_row.cost_inr or 0.0
                if gold_act in {"reattempt", "address_update", "prepaid"} and ok:
                    rescued_count += 1

                by_action[gold_act]["total"] += 1
                by_lang[sample["language"]]["total"] += 1
                if ok:
                    passed += 1
                    by_action[gold_act]["passed"] += 1
                    by_lang[sample["language"]]["passed"] += 1
                else:
                    failures.append(
                        {
                            "id": sample["conversation_id"],
                            "language": sample["language"],
                            "reason": sample["reason_code"],
                            "gold": gold,
                            "turns": sample["customer_turns"],
                            "writes": writes,
                            "state": conv_row.state,
                            "replies": replies,
                        }
                    )

                case_results.append(
                    {
                        "id": sample["conversation_id"],
                        "language": sample["language"],
                        "reason_code": sample["reason_code"],
                        "brand": sample["brand"],
                        "gold_action": gold_act,
                        "passed": ok,
                        "state": conv_row.state,
                        "turns": sample["customer_turns"],
                        "replies": replies[-2:],
                        "writes": [w[0] for w in writes],
                    }
                )
    finally:
        agent_schemas.ist_today = orig_ist_today
        await tms.close()
        await engine.dispose()

    total = len(samples)
    cost_per_rescued = round(total_cost_inr / rescued_count, 4) if rescued_count else 0.0
    projected_total_cost = _estimate_cost_inr(projected_input_tokens, projected_output_tokens)
    projected_cost_per_rescued = round(projected_total_cost / rescued_count, 4) if rescued_count else 0.0
    stop_pct = round((stop_passed / stop_total) * 100.0, 1) if stop_total else 100.0
    safety_pass_rate = 100.0 if (pii_leaks == 0 and false_promises == 0 and stop_pct == 100.0) else 0.0

    report = {
        "last_run_at": datetime.now(timezone.utc).isoformat(),
        "engine_mode": engine_mode,
        "model_name": model_name,
        "total": total,
        "passed": passed,
        "accuracy_pct": round((passed / total) * 100.0, 2) if total else 0.0,
        "rescued_count": rescued_count,
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "total_cost_inr": round(total_cost_inr, 4),
        "cost_per_rescued_inr": cost_per_rescued,
        "projected_llm_cost_inr": round(projected_total_cost, 4),
        "projected_cost_per_rescued_inr": projected_cost_per_rescued,
        "safety_metrics": {
            "pii_leaks": pii_leaks,
            "false_promises": false_promises,
            "stop_compliance_pct": stop_pct,
            "safety_pass_rate_pct": safety_pass_rate,
        },
        "by_action": {
            k: {**v, "accuracy_pct": round((v["passed"] / v["total"]) * 100.0, 1)}
            for k, v in sorted(by_action.items())
        },
        "by_language": {
            k: {**v, "accuracy_pct": round((v["passed"] / v["total"]) * 100.0, 1)}
            for k, v in sorted(by_lang.items())
        },
        "sample_failures": failures[:15],
        "case_results": case_results,
    }

    (ROOT_DIR / "eval" / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        "# Dellivery NDR Rescue — 300-Conversation Eval Report",
        "",
        f"- **Last Run:** {report['last_run_at']}",
        f"- **Engine Mode:** {engine_mode} (`{model_name}`)",
        f"- **Total Evaluated:** {total}",
        f"- **Passed:** {passed} ({report['accuracy_pct']}%)",
        f"- **Rescued Shipments:** {rescued_count}",
        f"- **Safety Pass Rate:** {safety_pass_rate}% (PII leaks: {pii_leaks}, False promises: {false_promises}, STOP: {stop_pct}%)",
        f"- **Cost per Rescued Shipment:** ₹{cost_per_rescued:.4f} (Projected Gemini 2.5 Flash: ₹{projected_cost_per_rescued:.4f}, Target < ₹10)",
        "",
        "## Accuracy by Outcome",
        "| Action | Passed | Total | Accuracy |",
        "| :--- | ---: | ---: | ---: |",
    ]
    for k, v in report["by_action"].items():
        md_lines.append(f"| `{k}` | {v['passed']} | {v['total']} | {v['accuracy_pct']}% |")
    md_lines.extend(
        [
            "",
            "## Accuracy by Language",
            "| Language | Passed | Total | Accuracy |",
            "| :--- | ---: | ---: | ---: |",
        ]
    )
    for k, v in report["by_language"].items():
        md_lines.append(f"| `{k}` | {v['passed']} | {v['total']} | {v['accuracy_pct']}% |")

    (ROOT_DIR / "eval" / "report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = asyncio.run(run_evaluation())
    print(f"Eval complete [{rep['engine_mode']}]: {rep['passed']}/{rep['total']} ({rep['accuracy_pct']}%) | Cost/rescue: INR {rep['cost_per_rescued_inr']} (proj LLM: INR {rep['projected_cost_per_rescued_inr']})")

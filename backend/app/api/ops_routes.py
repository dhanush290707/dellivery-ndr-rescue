import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import BrandConfig, Conversation, Message, Shipment, TimelineEvent, WriteBackJob, utcnow
from app.safety.pii import mask_pii_for_logs
from app.services.metrics import compute_ops_metrics
from app.tms.client import TMSError

router = APIRouter(prefix="/api/ops", tags=["ops"])


class TakeoverRequest(BaseModel):
    takeover: bool


class OpsReplyRequest(BaseModel):
    text: str


class ManualActionRequest(BaseModel):
    action_type: str  # reattempt | address_update | prepaid | rto | opt_out
    payload: dict[str, Any] = {}


class BrandUpdateRequest(BaseModel):
    tone: str
    allowed_actions: list[str]
    supported_languages: list[str]
    max_reminders: int = 1
    custom_instructions: str = ""


@router.get("/metrics")
async def get_ops_metrics(db: AsyncSession = Depends(get_db)):
    return await compute_ops_metrics(db)


@router.get("/conversations")
async def list_ops_conversations(
    status: str | None = Query(default=None),
    reason_code: str | None = Query(default=None),
    language: str | None = Query(default=None),
    brand: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Conversation, Shipment)
            .join(Shipment, Conversation.awb == Shipment.awb)
            .order_by(Conversation.updated_at.desc())
        )
    ).all()

    results = []
    q = (search or "").strip().lower()
    for conv, ship in rows:
        if status and conv.state != status:
            continue
        if reason_code and ship.reason_code != reason_code:
            continue
        if language and conv.detected_language != language:
            continue
        if brand and ship.brand != brand:
            continue
        if q and q not in ship.awb.lower() and q not in ship.customer_name.lower() and q not in ship.brand.lower():
            continue

        results.append(
            {
                "conversation_id": conv.id,
                "awb": ship.awb,
                "brand": ship.brand,
                "reason_code": ship.reason_code,
                "shipment_status": ship.status,
                "conversation_state": conv.state,
                "language": conv.detected_language,
                "payment_mode": ship.payment_mode,
                "cod_amount": ship.cod_amount,
                "customer_name": ship.customer_name,
                "city": ship.address_city,
                "pincode": ship.address_pincode,
                "human_takeover": conv.human_takeover,
                "reminder_sent": conv.reminder_sent,
                "voice_call_triggered": conv.voice_call_triggered,
                "cost_inr": conv.cost_inr,
                "updated_at": conv.updated_at.isoformat() if conv.updated_at else "",
            }
        )
    return {"items": results, "total": len(results)}


@router.get("/conversations/{conversation_id}")
async def get_ops_conversation_detail(conversation_id: str, db: AsyncSession = Depends(get_db)):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ship = await db.get(Shipment, conv.awb)
    if not ship:
        raise HTTPException(status_code=404, detail="Shipment not found")

    msgs = (
        await db.execute(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.asc()))
    ).scalars().all()
    timeline = (
        await db.execute(
            select(TimelineEvent).where(TimelineEvent.awb == ship.awb).order_by(TimelineEvent.id.asc())
        )
    ).scalars().all()
    jobs = (
        await db.execute(select(WriteBackJob).where(WriteBackJob.awb == ship.awb).order_by(WriteBackJob.id.asc()))
    ).scalars().all()

    return {
        "conversation": {
            "id": conv.id,
            "awb": conv.awb,
            "state": conv.state,
            "language": conv.detected_language,
            "human_takeover": conv.human_takeover,
            "reminder_sent": conv.reminder_sent,
            "voice_call_triggered": conv.voice_call_triggered,
            "input_tokens": conv.input_tokens,
            "output_tokens": conv.output_tokens,
            "cost_inr": conv.cost_inr,
        },
        "shipment": {
            "awb": ship.awb,
            "ndr_id": ship.ndr_id,
            "brand": ship.brand,
            "reason_code": ship.reason_code,
            "courier_remark": ship.courier_remark,
            "attempt_no": ship.attempt_no,
            "payment_mode": ship.payment_mode,
            "cod_amount": ship.cod_amount,
            "customer_name": ship.customer_name,
            "masked_customer_name": "[CUSTOMER_NAME]",
            "phone": ship.customer_phone or "Not provided",
            "masked_phone": "[PHONE_REDACTED]",
            "address": {
                "line1": ship.address_line1,
                "landmark": ship.address_landmark,
                "city": ship.address_city,
                "pincode": ship.address_pincode,
            },
            "masked_address": {
                "line1": "[ADDRESS_REDACTED]",
                "landmark": "[LANDMARK_REDACTED]" if ship.address_landmark else "",
                "city": ship.address_city,
                "pincode": "[PINCODE_REDACTED]",
            },
            "status": ship.status,
            "next_attempt_date": ship.next_attempt_date,
            "next_attempt_slot": ship.next_attempt_slot,
            "payment_link": ship.payment_link,
            "opted_out": ship.opted_out,
        },
        "messages": [
            {
                "id": m.id,
                "sender": m.sender,
                "text": m.text,
                "masked_text": m.masked_text or mask_pii_for_logs(
                    m.text,
                    customer_phone=ship.customer_phone,
                    customer_name=ship.customer_name,
                    stored_address=ship.address_line1,
                    stored_pincode=ship.address_pincode,
                    is_customer_text=(m.sender == "customer"),
                ),
                "language": m.language,
                "created_at": m.created_at.isoformat() if m.created_at else "",
            }
            for m in msgs
        ],
        "timeline": [
            {
                "id": t.id,
                "event_type": t.event_type,
                "detail": t.detail,
                "masked_detail": t.masked_detail or mask_pii_for_logs(
                    t.detail,
                    customer_phone=ship.customer_phone,
                    customer_name=ship.customer_name,
                    stored_address=ship.address_line1,
                    stored_pincode=ship.address_pincode,
                ),
                "metadata": json.loads(t.metadata_json or "{}"),
                "created_at": t.created_at.isoformat() if t.created_at else "",
            }
            for t in timeline
        ],
        "writeback_jobs": [
            {
                "id": j.id,
                "action_type": j.action_type,
                "idempotency_key": j.idempotency_key,
                "status": j.status,
                "attempts": j.attempts,
                "last_error": j.last_error,
            }
            for j in jobs
        ],
    }


@router.post("/conversations/{conversation_id}/takeover")
async def toggle_human_takeover(
    conversation_id: str, body: TakeoverRequest, db: AsyncSession = Depends(get_db)
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ship = await db.get(Shipment, conv.awb)
    if (ship and ship.opted_out) or conv.state == "OPTED_OUT":
        raise HTTPException(status_code=400, detail="Disabled: Customer opted out via STOP")
    conv.human_takeover = body.takeover
    if body.takeover:
        conv.state = "HUMAN_TAKEOVER"
    elif conv.state == "HUMAN_TAKEOVER":
        conv.state = "AWAITING_REPLY"
    db.add(
        TimelineEvent(
            awb=conv.awb,
            conversation_id=conv.id,
            event_type="HUMAN_TAKEOVER" if body.takeover else "AI_RESUMED",
            detail="Ops desk took over conversation" if body.takeover else "AI agent resumed conversation",
            masked_detail="Ops desk took over conversation" if body.takeover else "AI agent resumed conversation",
        )
    )
    conv.updated_at = utcnow()
    await db.commit()
    return {"conversation_id": conv.id, "human_takeover": conv.human_takeover, "state": conv.state}


@router.post("/conversations/{conversation_id}/reply")
async def send_human_ops_reply(
    conversation_id: str, body: OpsReplyRequest, db: AsyncSession = Depends(get_db)
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ship = await db.get(Shipment, conv.awb)
    if not ship:
        raise HTTPException(status_code=404, detail="Shipment not found")
    if ship.opted_out or conv.state == "OPTED_OUT":
        raise HTTPException(status_code=400, detail="Customer opted out (STOP); cannot send message")

    conv.human_takeover = True
    conv.state = "HUMAN_TAKEOVER"
    masked = mask_pii_for_logs(
        body.text,
        customer_phone=ship.customer_phone,
        customer_name=ship.customer_name,
        stored_address=ship.address_line1,
        stored_pincode=ship.address_pincode,
    )
    db.add(
        Message(
            conversation_id=conv.id,
            sender="ops",
            text=body.text,
            masked_text=masked,
            language=conv.detected_language,
        )
    )
    db.add(
        TimelineEvent(
            awb=ship.awb,
            conversation_id=conv.id,
            event_type="OPS_HUMAN_REPLY",
            detail=f"Ops agent replied: {body.text[:120]}",
            masked_detail=f"Ops agent replied: {masked[:120]}",
        )
    )
    conv.updated_at = utcnow()
    await db.commit()
    return {"status": "sent"}


@router.post("/conversations/{conversation_id}/manual-action")
async def trigger_manual_tms_action(
    conversation_id: str,
    body: ManualActionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ship = await db.get(Shipment, conv.awb)
    if not ship:
        raise HTTPException(status_code=404, detail="Shipment not found")
    if (ship.opted_out or conv.state == "OPTED_OUT") and body.action_type != "rto":
        raise HTTPException(status_code=400, detail="Disabled: Customer opted out via STOP")

    wb = request.app.state.writeback_manager
    tms = request.app.state.tms_client
    api_key = conv.tms_api_key or ship.tms_api_key

    if body.action_type == "address_update":
        from app.agent.pincode import validate_and_check_pincode
        pin = str(body.payload.get("pincode", "")).strip()
        ok, pin_reason = await validate_and_check_pincode(tms, api_key, pin)
        if not ok:
            raise HTTPException(status_code=400, detail=f"Pincode check failed: {pin_reason}")

    if body.action_type == "reattempt":
        from app.agent.schemas import resolve_ist_delivery_date
        iso_date, err = resolve_ist_delivery_date(date_str=body.payload.get("date"))
        if err or not iso_date:
            raise HTTPException(status_code=400, detail=f"Invalid reattempt date: {err}")

    try:
        res = await wb.execute_write(
            db=db,
            api_key=api_key,
            awb=ship.awb,
            action_type=body.action_type,
            payload=body.payload,
            conversation_id=conv.id,
        )
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    state_map = {
        "reattempt": "RESOLVED_REATTEMPT",
        "address_update": "RESOLVED_ADDRESS",
        "prepaid": "RESOLVED_PREPAID",
        "rto": "RESOLVED_RTO",
        "opt_out": "OPTED_OUT",
    }
    conv.state = state_map.get(body.action_type, conv.state)
    conv.updated_at = utcnow()
    await db.commit()
    return {"status": "ok", "tms_response": res}


@router.get("/pincodes/{pincode}")
async def check_ops_pincode(
    pincode: str,
    request: Request,
    conversation_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    from app.agent.pincode import validate_and_check_pincode
    from app.config import get_settings
    api_key = get_settings().tms_api_key
    if conversation_id:
        conv = await db.get(Conversation, conversation_id)
        if conv and conv.tms_api_key:
            api_key = conv.tms_api_key
    if not api_key:
        import re
        valid = bool(re.match(r"^[1-9]\d{5}$", pincode.strip()))
        return {"pincode": pincode.strip(), "valid": valid, "serviceable": valid}
    ok, reason = await validate_and_check_pincode(request.app.state.tms_client, api_key, pincode)
    return {"pincode": pincode.strip(), "valid": reason != "invalid_format", "serviceable": ok, "reason": reason}


@router.get("/brands")
async def list_brands(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(BrandConfig).order_by(BrandConfig.brand_name.asc()))).scalars().all()
    return {
        "items": [
            {
                "brand_name": r.brand_name,
                "tone": r.tone,
                "allowed_actions": json.loads(r.allowed_actions_json),
                "supported_languages": json.loads(r.supported_languages_json),
                "max_reminders": r.max_reminders,
                "custom_instructions": r.custom_instructions,
            }
            for r in rows
        ]
    }


@router.put("/brands/{brand_name}")
async def update_brand_config(
    brand_name: str, body: BrandUpdateRequest, db: AsyncSession = Depends(get_db)
):
    row = await db.get(BrandConfig, brand_name)
    if not row:
        row = BrandConfig(brand_name=brand_name)
        db.add(row)
    row.tone = body.tone
    row.allowed_actions_json = json.dumps(body.allowed_actions)
    row.supported_languages_json = json.dumps(body.supported_languages)
    row.max_reminders = body.max_reminders
    row.custom_instructions = body.custom_instructions
    await db.commit()
    return {"status": "updated", "brand_name": brand_name}


@router.get("/eval-report")
async def get_eval_report():
    report_path = Path(__file__).resolve().parents[3] / "eval" / "report.json"
    if not report_path.exists():
        return {"available": False, "message": "Run eval/run_eval.py to generate report.json"}
    return {"available": True, "report": json.loads(report_path.read_text(encoding="utf-8"))}

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db
from app.db.models import Conversation, Shipment
from app.tms.client import TMSError
from app.voice.fallback import build_voice_script, process_voice_dtmf_outcome

router = APIRouter(prefix="/api/chat", tags=["chat"])


class CreateTenantRequest(BaseModel):
    name: str = "dellivery-pilot-demo"


class SyncNdrsRequest(BaseModel):
    tms_api_key: str | None = None
    max_items: int = 15


class CreateSandboxNdrRequest(BaseModel):
    tms_api_key: str | None = None
    reason_code: str = "CUSTOMER_NOT_REACHABLE"
    language: str = "en"
    customer_name: str = "Aarav Mehta"


class StartChatRequest(BaseModel):
    awb: str
    tms_api_key: str | None = None


class CustomerMsgRequest(BaseModel):
    text: str


class VoiceDtmfRequest(BaseModel):
    digit: str


def _resolve_key(provided: str | None) -> str:
    key = (provided or get_settings().tms_api_key or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="tms_api_key is required (create a sandbox key first)")
    return key


@router.post("/sandbox/tenant")
async def create_sandbox_tenant(body: CreateTenantRequest, request: Request):
    tms = request.app.state.tms_client
    try:
        res = await tms.create_tenant(body.name)
        return res
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc


@router.post("/sandbox/sync")
async def sync_sandbox_ndrs(
    body: SyncNdrsRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    key = _resolve_key(body.tms_api_key)
    tms = request.app.state.tms_client
    orch = request.app.state.orchestrator
    try:
        page_resp = await tms.list_ndrs(api_key=key, status="open", page=1, per_page=min(body.max_items, 50))
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    started = []
    for ndr in page_resp.get("data", [])[: body.max_items]:
        awb = ndr["awb"]
        ship = await orch.upsert_shipment_from_ndr(db, key, ndr)
        existing_conv = (
            await db.execute(select(Conversation).where(Conversation.awb == awb))
        ).scalar_one_or_none()
        if not existing_conv:
            conv, _ = await orch.start_conversation(db, key, awb)
            started.append({"awb": awb, "conversation_id": conv.id, "brand": ship.brand})
    return {"synced_count": len(started), "started": started}


@router.post("/sandbox/ndr")
async def create_and_start_sandbox_ndr(
    body: CreateSandboxNdrRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    key = _resolve_key(body.tms_api_key)
    tms = request.app.state.tms_client
    orch = request.app.state.orchestrator
    try:
        ndr = await tms.create_sandbox_ndr(
            api_key=key,
            reason_code=body.reason_code,
            language=body.language,
            customer_name=body.customer_name,
        )
        await orch.upsert_shipment_from_ndr(db, key, ndr)
        conv, msgs = await orch.start_conversation(db, key, ndr["awb"])
        return {
            "awb": ndr["awb"],
            "conversation_id": conv.id,
            "reason_code": ndr.get("reason_code"),
            "messages": msgs,
        }
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc


@router.post("/conversations")
async def start_chat_conversation(
    body: StartChatRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    orch = request.app.state.orchestrator
    ship = await db.get(Shipment, body.awb)
    key = (body.tms_api_key or (ship.tms_api_key if ship else "") or get_settings().tms_api_key or "").strip()
    if not key and not ship:
        raise HTTPException(status_code=400, detail="tms_api_key is required for unknown AWB")
    conv, msgs = await orch.start_conversation(db, key, body.awb)
    return {"conversation_id": conv.id, "awb": conv.awb, "messages": msgs}


@router.post("/conversations/{conversation_id}/messages")
async def send_customer_message(
    conversation_id: str,
    body: CustomerMsgRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    orch = request.app.state.orchestrator
    try:
        msgs = await orch.handle_customer_message(db, conversation_id, body.text)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc
    return {"messages": msgs}


@router.post("/conversations/{conversation_id}/remind")
async def trigger_reminder(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ship = await db.get(Shipment, conv.awb)
    if (ship and ship.opted_out) or conv.state == "OPTED_OUT":
        raise HTTPException(status_code=400, detail="Disabled: Customer opted out via STOP")
    orch = request.app.state.orchestrator
    try:
        return await orch.send_single_reminder(db, conversation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/conversations/{conversation_id}/voice-script")
async def get_voice_script(conversation_id: str, db: AsyncSession = Depends(get_db)):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ship = await db.get(Shipment, conv.awb)
    if not ship:
        raise HTTPException(status_code=404, detail="Shipment not found")
    if ship.opted_out or conv.state == "OPTED_OUT":
        raise HTTPException(status_code=400, detail="Disabled: Customer opted out via STOP")
    return build_voice_script(ship, conv.detected_language)


@router.post("/conversations/{conversation_id}/voice-dtmf")
async def submit_voice_dtmf(
    conversation_id: str,
    body: VoiceDtmfRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    ship = await db.get(Shipment, conv.awb)
    if (ship and ship.opted_out) or conv.state == "OPTED_OUT":
        raise HTTPException(status_code=400, detail="Disabled: Customer opted out via STOP")
    wb = request.app.state.writeback_manager
    try:
        return await process_voice_dtmf_outcome(db, wb, conversation_id, body.digit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db
from app.db.models import Conversation
from app.tms.client import TMSError

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


class PollRequest(BaseModel):
    tms_api_key: str | None = None
    max_pages: int = 2


@router.post("/tms")
async def receive_tms_webhook(
    payload: dict[str, Any],
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Receives ndr.created webhook events from TMS (best-effort; supplemented by polling)."""
    ndr = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    awb = ndr.get("awb")
    if not awb:
        raise HTTPException(status_code=400, detail="Missing awb in webhook payload")

    orch = request.app.state.orchestrator
    key = get_settings().tms_api_key
    await orch.upsert_shipment_from_ndr(db, key, ndr)

    existing = (await db.execute(select(Conversation).where(Conversation.awb == awb))).scalar_one_or_none()
    if not existing:
        conv, _ = await orch.start_conversation(db, key, awb)
        return {"status": "ingested_and_started", "conversation_id": conv.id, "awb": awb}
    return {"status": "deduplicated", "conversation_id": existing.id, "awb": awb}


@router.post("/poll")
async def poll_tms_ndrs(
    body: PollRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    key = (body.tms_api_key or get_settings().tms_api_key or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="tms_api_key is required to poll TMS")

    tms = request.app.state.tms_client
    orch = request.app.state.orchestrator
    try:
        ndrs = await tms.fetch_all_open_ndrs(api_key=key, per_page=50, max_pages=body.max_pages)
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    created = 0
    for ndr in ndrs:
        awb = ndr.get("awb")
        if not awb:
            continue
        await orch.upsert_shipment_from_ndr(db, key, ndr)
        existing = (await db.execute(select(Conversation).where(Conversation.awb == awb))).scalar_one_or_none()
        if not existing:
            await orch.start_conversation(db, key, awb)
            created += 1
    return {"polled_total": len(ndrs), "new_conversations": created}

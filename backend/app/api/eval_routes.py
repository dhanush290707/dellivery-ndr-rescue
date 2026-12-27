import json
import sys
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db
from app.tms.client import TMSError

router = APIRouter(prefix="/api/eval", tags=["eval"])


class EvalStartRequest(BaseModel):
    awb: str
    tms_api_key: str


class EvalMessageRequest(BaseModel):
    text: str


class EvalMessageItem(BaseModel):
    text: str


class EvalStartResponse(BaseModel):
    conversation_id: str
    messages: list[EvalMessageItem]


class EvalMessagesResponse(BaseModel):
    messages: list[EvalMessageItem]


def _require_eval_enabled() -> None:
    if not get_settings().enable_eval_hooks:
        raise HTTPException(status_code=404, detail="Eval hooks are disabled")


@router.post("/conversations", response_model=EvalStartResponse)
async def start_eval_conversation(
    body: EvalStartRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    _require_eval_enabled()
    orchestrator = request.app.state.orchestrator
    try:
        conv, messages = await orchestrator.start_conversation(
            db=db, api_key=body.tms_api_key, awb=body.awb
        )
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc
    return EvalStartResponse(
        conversation_id=conv.id,
        messages=[EvalMessageItem(text=m["text"]) for m in messages],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=EvalMessagesResponse)
async def post_eval_message(
    conversation_id: str,
    body: EvalMessageRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    _require_eval_enabled()
    orchestrator = request.app.state.orchestrator
    try:
        replies = await orchestrator.handle_customer_message(
            db=db, conversation_id=conversation_id, customer_text=body.text
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TMSError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc
    return EvalMessagesResponse(messages=[EvalMessageItem(text=m["text"]) for m in replies])


@router.get("/report")
async def get_eval_report_alias():
    report_path = Path(__file__).resolve().parents[3] / "eval" / "report.json"
    if not report_path.exists():
        return {"available": False, "message": "Run evaluation to generate report.json"}
    return {"available": True, "report": json.loads(report_path.read_text(encoding="utf-8"))}


@router.post("/run")
async def trigger_eval_run():
    root_dir = Path(__file__).resolve().parents[3]
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))
    from eval.run_eval import run_evaluation

    report = await run_evaluation()
    return {"available": True, "report": report}

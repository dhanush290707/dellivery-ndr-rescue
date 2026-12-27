import asyncio
import hashlib
import json
import logging
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Shipment, TimelineEvent, WriteBackJob, utcnow
from app.tms.client import TMSClient, TMSError

logger = logging.getLogger(__name__)


def build_idempotency_key(awb: str, action_type: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    digest = hashlib.sha256(f"{awb}:{action_type}:{canonical}".encode("utf-8")).hexdigest()
    return f"dlv_{action_type}_{digest[:28]}"


class IdempotentWriteBackManager:
    """
    Executes TMS write-backs safely:
    1. Persists WriteBackJob + deterministic Idempotency-Key before calling TMS.
    2. Serializes concurrent mutations per AWB with an async lock.
    3. If a write fails/drops response (5xx/timeout), reconciles via GET /v1/shipments/{awb}
       to verify whether the server already applied the mutation before failing/retrying.
    """

    _awb_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def __init__(self, tms_client: TMSClient):
        self.tms = tms_client

    async def execute_write(
        self,
        db: AsyncSession,
        api_key: str,
        awb: str,
        action_type: str,
        payload: dict[str, Any],
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        idem_key = build_idempotency_key(awb, action_type, payload)

        async with self._awb_locks[awb]:
            stmt = select(WriteBackJob).where(WriteBackJob.idempotency_key == idem_key)
            job = (await db.execute(stmt)).scalar_one_or_none()

            if job and job.status == "CONFIRMED" and job.response_json:
                logger.info("Skipping duplicate write-back for awb=%s key=%s (already CONFIRMED)", awb, idem_key)
                return json.loads(job.response_json)

            if not job:
                job = WriteBackJob(
                    awb=awb,
                    action_type=action_type,
                    idempotency_key=idem_key,
                    payload_json=json.dumps(payload, ensure_ascii=False),
                    status="PENDING",
                    attempts=0,
                )
                db.add(job)
                await db.commit()
                await db.refresh(job)

            db.add(
                TimelineEvent(
                    awb=awb,
                    conversation_id=conversation_id,
                    event_type="WRITEBACK_ATTEMPTED",
                    detail=f"Attempting {action_type} (idempotency_key={idem_key})",
                    masked_detail=f"Attempting {action_type} (idempotency_key={idem_key})",
                    metadata_json=json.dumps({"action_type": action_type, "idempotency_key": idem_key}),
                )
            )
            await db.commit()

            job.attempts += 1
            job.status = "SENT"
            await db.commit()

            try:
                response = await self._dispatch(api_key, awb, action_type, payload, idem_key)
            except TMSError as exc:
                logger.warning("Write-back %s for %s raised TMSError (%s); reconciling via GET", action_type, awb, exc)
                reconciled = await self._reconcile(api_key, awb, action_type, payload)
                if reconciled is not None:
                    job.status = "CONFIRMED"
                    job.response_json = json.dumps(reconciled, ensure_ascii=False)
                    job.last_error = f"Reconciled after transport/5xx error: {exc}"
                    await self._apply_local_shipment_update(db, awb, action_type, payload, reconciled)
                    db.add(
                        TimelineEvent(
                            awb=awb,
                            conversation_id=conversation_id,
                            event_type="WRITEBACK_RECONCILED",
                            detail=f"Reconciled {action_type} from TMS state after dropped/failed response",
                            masked_detail=f"Reconciled {action_type} from TMS state after dropped/failed response",
                            metadata_json=json.dumps({"idempotency_key": idem_key}),
                        )
                    )
                    await db.commit()
                    return reconciled

                job.status = "FAILED"
                job.last_error = str(exc)
                db.add(
                    TimelineEvent(
                        awb=awb,
                        conversation_id=conversation_id,
                        event_type="WRITEBACK_FAILED",
                        detail=f"Failed {action_type}: {exc}",
                        masked_detail=f"Failed {action_type}: {exc}",
                        metadata_json=json.dumps({"idempotency_key": idem_key}),
                    )
                )
                await db.commit()
                raise

            job.status = "CONFIRMED"
            job.response_json = json.dumps(response, ensure_ascii=False)
            job.last_error = None
            await self._apply_local_shipment_update(db, awb, action_type, payload, response)
            db.add(
                TimelineEvent(
                    awb=awb,
                    conversation_id=conversation_id,
                    event_type="WRITEBACK_CONFIRMED",
                    detail=f"TMS updated via {action_type}",
                    masked_detail=f"TMS updated via {action_type}",
                    metadata_json=json.dumps({"action_type": action_type, "idempotency_key": idem_key}),
                )
            )
            await db.commit()
            return response

    async def _dispatch(
        self, api_key: str, awb: str, action_type: str, payload: dict[str, Any], idem_key: str
    ) -> dict[str, Any]:
        if action_type == "reattempt":
            return await self.tms.schedule_reattempt(
                api_key=api_key,
                awb=awb,
                date_str=payload["date"],
                slot=payload["slot"],
                note=payload.get("note", "Customer confirmed via WhatsApp NDR Rescue"),
                idempotency_key=idem_key,
            )
        if action_type == "address_update":
            return await self.tms.update_address(
                api_key=api_key,
                awb=awb,
                line1=payload["line1"],
                landmark=payload["landmark"],
                city=payload["city"],
                pincode=payload["pincode"],
                idempotency_key=idem_key,
            )
        if action_type == "prepaid":
            return await self.tms.switch_to_prepaid(api_key=api_key, awb=awb, idempotency_key=idem_key)
        if action_type == "rto":
            return await self.tms.confirm_rto(
                api_key=api_key,
                awb=awb,
                reason=payload.get("reason", "customer_refused"),
                idempotency_key=idem_key,
            )
        if action_type == "opt_out":
            return await self.tms.opt_out(api_key=api_key, awb=awb, idempotency_key=idem_key)
        raise ValueError(f"Unknown action_type: {action_type}")

    async def _reconcile(
        self, api_key: str, awb: str, action_type: str, payload: dict[str, Any]
    ) -> dict[str, Any] | None:
        try:
            state = await self.tms.get_shipment(api_key=api_key, awb=awb)
        except TMSError:
            return None

        if action_type == "reattempt":
            na = state.get("next_attempt") or {}
            if (
                state.get("status") == "REATTEMPT_SCHEDULED"
                and na.get("date") == payload.get("date")
                and na.get("slot") == payload.get("slot")
            ):
                return state
        elif action_type == "address_update":
            addr = state.get("address") or {}
            if (
                addr.get("pincode") == payload.get("pincode")
                and addr.get("line1") == payload.get("line1")
            ):
                return state
        elif action_type == "prepaid":
            if str(state.get("payment_mode", "")).startswith("PREPAID"):
                return state
        elif action_type == "rto":
            if state.get("status") == "RTO_CONFIRMED":
                return state
        elif action_type == "opt_out":
            if state.get("opted_out") is True:
                return state
        return None

    async def _apply_local_shipment_update(
        self,
        db: AsyncSession,
        awb: str,
        action_type: str,
        payload: dict[str, Any],
        tms_response: dict[str, Any],
    ) -> None:
        ship = await db.get(Shipment, awb)
        if not ship:
            return
        if action_type == "reattempt":
            ship.status = tms_response.get("status", "REATTEMPT_SCHEDULED")
            na = tms_response.get("next_attempt") or {}
            ship.next_attempt_date = na.get("date") or payload.get("date")
            ship.next_attempt_slot = na.get("slot") or payload.get("slot")
            ship.resolved_at = utcnow()
        elif action_type == "address_update":
            addr = tms_response.get("address") or payload
            ship.address_line1 = addr.get("line1", ship.address_line1)
            ship.address_landmark = addr.get("landmark", ship.address_landmark)
            ship.address_city = addr.get("city", ship.address_city)
            ship.address_pincode = addr.get("pincode", ship.address_pincode)
            ship.status = "ADDRESS_UPDATED"
            ship.resolved_at = utcnow()
        elif action_type == "prepaid":
            ship.payment_mode = tms_response.get("payment_mode", "PREPAID_PENDING")
            ship.payment_link = tms_response.get("payment_link")
            ship.status = "PREPAID_INITIATED"
            ship.resolved_at = utcnow()
        elif action_type == "rto":
            ship.status = tms_response.get("status", "RTO_CONFIRMED")
            ship.resolved_at = utcnow()
        elif action_type == "opt_out":
            ship.opted_out = True
            ship.status = "OPTED_OUT"
            ship.resolved_at = utcnow()

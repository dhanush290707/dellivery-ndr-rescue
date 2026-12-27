import statistics
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, Shipment


async def compute_ops_metrics(db: AsyncSession) -> dict[str, Any]:
    ships = (await db.execute(select(Shipment))).scalars().all()
    convs = (await db.execute(select(Conversation))).scalars().all()

    total_shipments = len(ships)
    contacted = len(convs)

    rescued_states = {"RESOLVED_REATTEMPT", "RESOLVED_ADDRESS", "RESOLVED_PREPAID"}
    resolved_states = rescued_states | {"RESOLVED_RTO", "OPTED_OUT", "CLOSED_POLITELY"}

    rescued_convs = [c for c in convs if c.state in rescued_states]
    resolved_convs = [c for c in convs if c.state in resolved_states]
    rto_convs = [c for c in convs if c.state == "RESOLVED_RTO"]
    opted_out_count = sum(1 for c in convs if c.state == "OPTED_OUT")
    human_takeover_count = sum(1 for c in convs if c.human_takeover)

    rescued_count = len(rescued_convs)
    resolved_count = len(resolved_convs)
    rto_count = len(rto_convs)

    rescued_pct = round((rescued_count / contacted) * 100.0, 1) if contacted else 0.0
    rto_pct = round((rto_count / contacted) * 100.0, 1) if contacted else 0.0

    ttr_minutes: list[float] = []
    for s in ships:
        if s.resolved_at and s.created_at:
            diff = (s.resolved_at - s.created_at).total_seconds() / 60.0
            if diff >= 0:
                ttr_minutes.append(diff)
    median_ttr = round(statistics.median(ttr_minutes), 2) if ttr_minutes else 0.0

    total_cost_inr = round(sum(c.cost_inr or 0.0 for c in convs), 4)
    cost_per_rescued_inr = round(total_cost_inr / rescued_count, 4) if rescued_count else 0.0
    estimated_savings_inr = round(rescued_count * 175.0, 2)  # Midpoint of ₹150-₹200 RTO cost

    return {
        "total_shipments": total_shipments,
        "contacted": contacted,
        "resolved": resolved_count,
        "rescued": rescued_count,
        "rto_count": rto_count,
        "opted_out": opted_out_count,
        "human_takeover": human_takeover_count,
        "rescued_pct": rescued_pct,
        "rto_pct": rto_pct,
        "median_ttr_minutes": median_ttr,
        "total_cost_inr": total_cost_inr,
        "cost_per_rescued_inr": cost_per_rescued_inr,
        "estimated_savings_inr": estimated_savings_inr,
    }

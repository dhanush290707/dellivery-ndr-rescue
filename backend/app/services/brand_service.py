import json
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BrandConfig

DEFAULT_BRAND_CONFIGS: list[dict[str, Any]] = [
    {
        "brand_name": "Wakefit",
        "tone": "warm_professional",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Emphasize careful home delivery coordination.",
    },
    {
        "brand_name": "Plum",
        "tone": "friendly",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Keep messages upbeat, polite, and concise.",
    },
    {
        "brand_name": "boAt",
        "tone": "energetic_friendly",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Crisp and helpful tone.",
    },
    {
        "brand_name": "Bewakoof",
        "tone": "casual_friendly",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Light, conversational tone without slang or promises.",
    },
    {
        "brand_name": "Snitch",
        "tone": "casual_friendly",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Modern, crisp messaging.",
    },
    {
        "brand_name": "Sugar Cosmetics",
        "tone": "friendly",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Polite, supportive customer experience.",
    },
    {
        "brand_name": "Lenskart Lite",
        "tone": "warm_professional",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Clear verification of address and delivery slot.",
    },
    {
        "brand_name": "Mamaearth",
        "tone": "warm_professional",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Warm, reassuring tone.",
    },
    {
        "brand_name": "Bombay Shaving Co",
        "tone": "warm_professional",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Direct, polite, time-efficient.",
    },
    {
        "brand_name": "The Souled Store",
        "tone": "casual_friendly",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "supported_languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "custom_instructions": "Friendly fan-first tone while staying policy-strict.",
    },
]


async def ensure_default_brands(db: AsyncSession) -> None:
    existing = {row.brand_name for row in (await db.execute(select(BrandConfig))).scalars().all()}
    for cfg in DEFAULT_BRAND_CONFIGS:
        if cfg["brand_name"] not in existing:
            db.add(
                BrandConfig(
                    brand_name=cfg["brand_name"],
                    tone=cfg["tone"],
                    allowed_actions_json=json.dumps(cfg["allowed_actions"]),
                    supported_languages_json=json.dumps(cfg["supported_languages"]),
                    max_reminders=cfg["max_reminders"],
                    custom_instructions=cfg["custom_instructions"],
                )
            )
    await db.commit()


async def get_brand_config(db: AsyncSession, brand_name: str) -> dict[str, Any]:
    row = await db.get(BrandConfig, brand_name)
    if not row:
        return {
            "brand_name": brand_name or "Dellivery Partner",
            "tone": "warm_professional",
            "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
            "supported_languages": ["en", "hinglish", "hi", "ta"],
            "max_reminders": 1,
            "custom_instructions": "",
        }
    return {
        "brand_name": row.brand_name,
        "tone": row.tone,
        "allowed_actions": json.loads(row.allowed_actions_json),
        "supported_languages": json.loads(row.supported_languages_json),
        "max_reminders": row.max_reminders,
        "custom_instructions": row.custom_instructions,
    }

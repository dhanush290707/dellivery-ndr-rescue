import json
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.schemas import next_valid_ist_date
from app.db.models import Conversation, Message, Shipment, TimelineEvent, utcnow
from app.tms.writeback import IdempotentWriteBackManager


def build_voice_script(ship: Shipment, language: str) -> dict[str, Any]:
    brand = ship.brand
    cod = int(float(ship.cod_amount or 0))
    next_d = next_valid_ist_date().isoformat()
    lang_code = {"en": "en-IN", "hinglish": "hi-IN", "hi": "hi-IN", "ta": "ta-IN"}.get(language, "en-IN")

    if language == "hi":
        script = (
            f"नमस्ते, यह {brand} की ओर से डिलीवरी ऑटोमेटेड कॉल है। आपका ₹{cod} का COD ऑर्डर डिलीवर नहीं हो पाया। "
            f"{next_d} सुबह के लिए 1 दबाएं, दोपहर के लिए 2 दबाएं, या ऑर्डर कैंसिल करने के लिए 3 दबाएं।"
        )
    elif language == "ta":
        script = (
            f"வணக்கம், இது {brand} நிறுவனத்தின் தானியங்கி டெலிவரி அழைப்பு. உங்கள் ₹{cod} COD ஆர்டர் டெலிவரி ஆகவில்லை. "
            f"{next_d} காலை டெலிவரிக்கு 1 அழுத்தவும், மதியத்திற்கு 2 அழுத்தவும், ரத்து செய்ய 3 அழுத்தவும்."
        )
    elif language == "hinglish":
        script = (
            f"Namaste, yeh {brand} ki taraf se automated delivery call hai. Aapka ₹{cod} ka COD order deliver nahi ho paya. "
            f"{next_d} morning ke liye 1 dabayein, afternoon ke liye 2 dabayein, ya cancel karne ke liye 3 dabayein."
        )
    else:
        script = (
            f"Hello, this is an automated delivery call for your {brand} COD order of rupees {cod}. "
            f"Press 1 to reschedule for {next_d} morning, press 2 for {next_d} afternoon, or press 3 to cancel and return."
        )

    return {
        "awb": ship.awb,
        "tts_lang": lang_code,
        "script": script,
        "options": [
            {"digit": "1", "label": f"Reschedule {next_d} Morning", "action": "reattempt", "slot": "morning", "date": next_d},
            {"digit": "2", "label": f"Reschedule {next_d} Afternoon", "action": "reattempt", "slot": "afternoon", "date": next_d},
            {"digit": "3", "label": "Confirm Cancel / RTO", "action": "rto"},
        ],
    }


async def process_voice_dtmf_outcome(
    db: AsyncSession,
    writeback: IdempotentWriteBackManager,
    conversation_id: str,
    digit: str,
) -> dict[str, Any]:
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise KeyError(f"Conversation {conversation_id} not found")
    ship = await db.get(Shipment, conv.awb)
    if not ship:
        raise KeyError(f"Shipment {conv.awb} not found")

    api_key = conv.tms_api_key or ship.tms_api_key
    next_d = next_valid_ist_date().isoformat()
    conv.voice_call_triggered = True

    if digit == "1":
        action, payload, summary = "reattempt", {"date": next_d, "slot": "morning", "note": "Voice IVR DTMF 1"}, f"Voice IVR: rescheduled {next_d} morning"
        conv.state = "RESOLVED_REATTEMPT"
    elif digit == "2":
        action, payload, summary = "reattempt", {"date": next_d, "slot": "afternoon", "note": "Voice IVR DTMF 2"}, f"Voice IVR: rescheduled {next_d} afternoon"
        conv.state = "RESOLVED_REATTEMPT"
    elif digit == "3":
        action, payload, summary = "rto", {"reason": "voice_ivr_cancelled"}, "Voice IVR: confirmed RTO"
        conv.state = "RESOLVED_RTO"
    else:
        raise ValueError("Unsupported DTMF digit; expected 1, 2, or 3")

    db.add(
        TimelineEvent(
            awb=ship.awb,
            conversation_id=conv.id,
            event_type="VOICE_FALLBACK_TRIGGERED",
            detail=f"Outbound voice call completed with DTMF={digit}",
            metadata_json=json.dumps({"digit": digit}),
        )
    )
    await db.commit()

    tms_res = await writeback.execute_write(
        db=db, api_key=api_key, awb=ship.awb, action_type=action, payload=payload, conversation_id=conv.id
    )
    db.add(
        Message(
            conversation_id=conv.id,
            sender="voice",
            text=f"[Outbound Voice Call] {summary}",
            masked_text=f"[Outbound Voice Call] {summary}",
            language=conv.detected_language,
        )
    )
    conv.updated_at = utcnow()
    await db.commit()
    return {"status": "completed", "action": action, "summary": summary, "tms_response": tms_res}

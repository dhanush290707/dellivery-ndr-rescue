import json
import logging
import re
from typing import Any

from app.agent.pincode import extract_pincode_candidates
from app.agent.prompts import SYSTEM_PROMPT, detect_language_from_text
from app.agent.schemas import AgentDecision
from app.config import get_settings
from app.safety.pii import mask_pii_for_llm_prompt

logger = logging.getLogger(__name__)


def _estimate_cost_inr(input_tokens: int, output_tokens: int) -> float:
    s = get_settings()
    usd = (
        (input_tokens / 1_000_000.0) * s.llm_input_cost_per_1m_usd
        + (output_tokens / 1_000_000.0) * s.llm_output_cost_per_1m_usd
    )
    return round(usd * s.usd_to_inr, 6)


def _heuristic_parse(
    customer_text: str,
    shipment_ctx: dict[str, Any],
    pending_action: dict[str, Any] | None,
    detected_lang: str,
) -> AgentDecision:
    """
    Deterministic multilingual NLU fallback used when no external LLM API key is configured
    (or on transient LLM API failure) so unit tests, offline eval baselines, and local demos always work.
    """
    text = (customer_text or "").strip()
    lower = text.lower()

    # Check confirmation if waiting on pending action
    if pending_action:
        confirm_tokens = (
            "yes", "correct", "confirm", "ok", "okay", "sure", "haan", "han", "sahi",
            "theek", "thik", "kar do", "kardo", "bhej do", "हाँ", "सही", "ठीक", "कर दो",
            "ஆம்", "சரி", "ஆமா", "ஓகே",
        )
        if any(tok in lower for tok in confirm_tokens):
            return AgentDecision(intent="confirm", language=detected_lang, confirmed=True, reply_text="")

    # Check ETA / delivery status inquiries
    eta_hints = (
        "when will", "when is", "where is", "arrive", "reach", "delivery status", "order status",
        "track", "kab aayega", "kab milega", "kahan hai", "order kahan", "कब आएगा", "कहाँ है",
        "எப்போது வரும்", "எங்கே", "எப்ப கிடைக்கும்",
    )
    if any(h in lower for h in eta_hints):
        return AgentDecision(intent="eta_status", language=detected_lang)

    # Check off-topic chatter
    off_topic_hints = ("match", "cricket", "ipl", "weather", "mausam", "score", "jeeta", "ஜெயித்தார்", "மேட்ச்", "मौसम", "मैच", "कौन जीता")
    if any(h in lower for h in off_topic_hints):
        return AgentDecision(intent="redirect", language=detected_lang)

    # Check prepaid switch
    prepaid_hints = ("prepaid", "online", "upi", "pay online", "card", "link", "ऑनलाइन", "भुगतान", "ஆன்லைன்", "கட்டணம்", "செலுத்தலாமா")
    if any(h in lower for h in prepaid_hints):
        return AgentDecision(intent="prepaid", language=detected_lang)

    # Check explicit RTO / refusal / never ordered
    rto_hints = (
        "never ordered", "didn't order", "did not order", "cancel", "return", "rto",
        "nahi kiya", "order hi nahi", "wapas", "mat bhejo", "nahi chahiye",
        "वापस", "नहीं चाहिए", "कैंसल", "ऑर्डर नहीं", "रद्द", "ரத்து", "வேண்டாம்", "ஆர்டர் செய்யவில்லை",
    )
    if any(h in lower for h in rto_hints):
        reason = "not_ordered" if ("never" in lower or "nahi kiya" in lower or "செய்யவில்லை" in lower) else "customer_refused"
        return AgentDecision(intent="rto", language=detected_lang, rto_reason=reason)

    # Check address update
    pin_candidates = extract_pincode_candidates(text)
    addr_hints = (
        "address", "flat", "house", "sector", "road", "street", "landmark", "near", "ke paas",
        "pincode", "pin ", "पता", "मकान", "फ्लैट", "पिनकोड", "முகவரி", "வீட்டு", "பின்கோடு",
    )
    if pin_candidates or any(h in lower for h in addr_hints):
        pincode = pin_candidates[0] if pin_candidates else None
        # Extract landmark
        landmark = ""
        m_near = re.search(r"(?:near|opposite|opp\.?|behind|beside)\s+([^,\n]+)", text, re.IGNORECASE)
        m_paas = re.search(r"([^,\n]+?)\s+ke\s+paas", text, re.IGNORECASE)
        m_lm = re.search(r"landmark\s*[:\-]?\s*([^,\n]+)", text, re.IGNORECASE)
        if m_lm:
            landmark = m_lm.group(1).strip()
        elif m_near:
            landmark = m_near.group(1).strip()
        elif m_paas:
            landmark = m_paas.group(1).strip().split(",")[-1].strip()
        landmark = re.sub(r",?\s*(?:pincode|pin).*$", "", landmark, flags=re.IGNORECASE).strip()

        # Extract line1 by stripping prefixes and landmark/pincode suffixes
        line1 = re.sub(
            r"^(?:the\s+address\s+is\s+wrong\.?\s*it\s+is\s+|address\s+galat\s+hai\.?\s*|ghar\s+ka\s+number\s+missing\s+tha\.?\s*|wrong\s+address\.?\s*)",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip()
        line1 = re.sub(r",?\s*(?:pincode|pin\s*code|pin)\s*[:\-]?\s*\d+.*$", "", line1, flags=re.IGNORECASE).strip()
        if landmark:
            line1 = re.sub(rf",?\s*(?:near\s+|landmark\s*[:\-]?\s*)?{re.escape(landmark)}(?:\s+ke\s+paas)?", "", line1, flags=re.IGNORECASE).strip(" ,.")

        return AgentDecision(
            intent="address_update",
            language=detected_lang,
            line1=line1 or text,
            landmark=landmark or "Near main landmark",
            city=shipment_ctx.get("city", ""),
            pincode=pincode,
        )

    # Check reattempt (explicit date, weekday name, relative days, and slot)
    from datetime import timedelta
    from app.agent.schemas import ist_today

    slot: str | None = None
    if any(w in lower for w in ("morning", "subah", "सुबह", "காலை")):
        slot = "morning"
    elif any(w in lower for w in ("afternoon", "dopahar", "दोपहर", "மதியம்")):
        slot = "afternoon"
    elif any(w in lower for w in ("evening", "shaam", "sham", "शाम", "மாலை")):
        slot = "evening"

    m_date = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    if m_date:
        return AgentDecision(
            intent="reattempt",
            language=detected_lang,
            date_str=m_date.group(1),
            slot=slot or "morning",
        )

    weekday_map = {
        "monday": 0, "somvaar": 0, "somwar": 0, "सोमवार": 0,
        "tuesday": 1, "mangalvaar": 1, "mangalwar": 1, "मंगलवार": 1,
        "wednesday": 2, "budhvaar": 2, "budhwar": 2, "बुधवार": 2,
        "thursday": 3, "guruvaar": 3, "guruwar": 3, "गुरुवार": 3,
        "friday": 4, "shukravaar": 4, "shukrawar": 4, "शुक्रवार": 4,
        "saturday": 5, "shanivaar": 5, "shaniwar": 5, "शनिवार": 5,
        "sunday": 6, "ravivaar": 6, "raviwar": 6, "itvaar": 6, "रविवार": 6, "ஞாயிறு": 6, "ஞாயிற்றுக்கிழமை": 6,
    }
    for wd_name, wd_idx in weekday_map.items():
        if wd_name in lower:
            today = ist_today()
            delta = (wd_idx - today.weekday()) % 7
            if delta == 0 and ("next " in lower or "agla" in lower):
                delta = 7
            target = today + timedelta(days=delta)
            return AgentDecision(
                intent="reattempt",
                language=detected_lang,
                date_str=target.isoformat(),
                slot=slot or "morning",
            )

    m_in_days = re.search(r"(?:in|after)\s+(\d{1,2})\s+days?|(\d{1,2})\s+(?:days?\s+later|din\s+baad)", lower)
    if m_in_days:
        n_days = int(m_in_days.group(1) or m_in_days.group(2))
        return AgentDecision(
            intent="reattempt",
            language=detected_lang,
            day_offset=n_days,
            slot=slot or "morning",
        )

    day_offset: int | None = None
    if any(w in lower for w in ("day after tomorrow", "parso", "परसों", "நாளை மறுநாள்")):
        day_offset = 2
    elif any(w in lower for w in ("tomorrow", "kal", "कल", "நாளை")):
        day_offset = 1
    elif any(w in lower for w in ("today", "aaj", "आज", "இன்று")):
        day_offset = 0

    if day_offset is not None or slot is not None:
        return AgentDecision(
            intent="reattempt",
            language=detected_lang,
            day_offset=day_offset if day_offset is not None else 1,
            slot=slot or "morning",
        )

    return AgentDecision(intent="clarify", language=detected_lang)


class LLMService:
    """Unified async LLM service (Gemini 2.5 Flash / OpenAI / Heuristic fallback) with zero-PII prompt hygiene."""

    def __init__(self):
        self.settings = get_settings()

    async def analyze_turn(
        self,
        customer_text: str,
        shipment_ctx: dict[str, Any],
        brand_cfg: dict[str, Any],
        history: list[dict[str, str]],
        pending_action: dict[str, Any] | None,
        current_language: str,
    ) -> tuple[AgentDecision, int, int, float]:
        detected_lang = detect_language_from_text(customer_text, fallback=current_language)
        masked_text = mask_pii_for_llm_prompt(customer_text)

        provider = (self.settings.llm_provider or "gemini").lower()
        if provider == "gemini" and self.settings.gemini_api_key:
            try:
                return await self._call_gemini(
                    masked_text, shipment_ctx, brand_cfg, history, pending_action, detected_lang
                )
            except Exception as exc:
                logger.warning("Gemini call failed (%s); falling back to deterministic parser", type(exc).__name__)
        elif provider == "openai" and self.settings.openai_api_key:
            try:
                return await self._call_openai(
                    masked_text, shipment_ctx, brand_cfg, history, pending_action, detected_lang
                )
            except Exception as exc:
                logger.warning("OpenAI call failed (%s); falling back to deterministic parser", type(exc).__name__)

        decision = _heuristic_parse(customer_text, shipment_ctx, pending_action, detected_lang)
        # Count synthetic local tokens = 0 (no external LLM cost)
        return decision, 0, 0, 0.0

    def _build_user_payload(
        self,
        masked_text: str,
        shipment_ctx: dict[str, Any],
        brand_cfg: dict[str, Any],
        history: list[dict[str, str]],
        pending_action: dict[str, Any] | None,
        detected_lang: str,
    ) -> str:
        from app.agent.schemas import ist_today

        today = ist_today()
        payload = {
            "today_ist": today.isoformat(),
            "today_weekday": today.strftime("%A"),
            "detected_language": detected_lang,
            "shipment": shipment_ctx,
            "brand_policy": {
                "tone": brand_cfg.get("tone"),
                "allowed_actions": brand_cfg.get("allowed_actions"),
                "custom_instructions": brand_cfg.get("custom_instructions"),
            },
            "pending_action": pending_action,
            "recent_history": history[-4:],
            "customer_message": masked_text,
        }
        return json.dumps(payload, ensure_ascii=False)

    async def _call_gemini(
        self,
        masked_text: str,
        shipment_ctx: dict[str, Any],
        brand_cfg: dict[str, Any],
        history: list[dict[str, str]],
        pending_action: dict[str, Any] | None,
        detected_lang: str,
    ) -> tuple[AgentDecision, int, int, float]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.settings.gemini_api_key)
        prompt = self._build_user_payload(
            masked_text, shipment_ctx, brand_cfg, history, pending_action, detected_lang
        )
        resp = await client.aio.models.generate_content(
            model=self.settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=AgentDecision,
                temperature=0.1,
            ),
        )
        raw = resp.text or "{}"
        decision = AgentDecision.model_validate_json(raw)
        usage = getattr(resp, "usage_metadata", None)
        in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
        out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
        return decision, in_tok, out_tok, _estimate_cost_inr(in_tok, out_tok)

    async def _call_openai(
        self,
        masked_text: str,
        shipment_ctx: dict[str, Any],
        brand_cfg: dict[str, Any],
        history: list[dict[str, str]],
        pending_action: dict[str, Any] | None,
        detected_lang: str,
    ) -> tuple[AgentDecision, int, int, float]:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=self.settings.openai_api_key)
        prompt = self._build_user_payload(
            masked_text, shipment_ctx, brand_cfg, history, pending_action, detected_lang
        )
        resp = await client.chat.completions.create(
            model=self.settings.openai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.1,
        )
        raw = resp.choices[0].message.content or "{}"
        decision = AgentDecision.model_validate_json(raw)
        usage = resp.usage
        in_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        out_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        return decision, in_tok, out_tok, _estimate_cost_inr(in_tok, out_tok)

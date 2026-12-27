import json
import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm import LLMService
from app.agent.pincode import extract_pincode_candidates, validate_and_check_pincode
from app.agent.prompts import (
    build_eta_status_message,
    build_no_promise_message,
    build_opening_message,
    build_opt_out_message,
    build_polite_close_message,
    build_redirect_message,
    build_reminder_message,
    detect_language_from_text,
)
from app.agent.schemas import next_valid_ist_date, resolve_ist_delivery_date
from app.db.models import Conversation, Message, Shipment, TimelineEvent, utcnow
from app.safety.guardrails import (
    detect_abuse,
    detect_discount_or_refund_request,
    detect_stop_opt_out,
    enforce_no_false_promises,
)
from app.safety.pii import mask_pii_for_logs, sanitize_shipment_for_llm
from app.services.brand_service import get_brand_config
from app.tms.client import TMSClient
from app.tms.writeback import IdempotentWriteBackManager


def _confirmation_prompt(action: str, payload: dict[str, Any], lang: str) -> str:
    if action == "reattempt":
        d, slot = payload["date"], payload["slot"]
        if lang == "hi":
            return f"कृपया पुष्टि करें: क्या हम आपकी डिलीवरी {d} को {slot} स्लॉट में री-शेड्यूल करें? ('हाँ, सही है' लिखें)"
        if lang == "ta":
            return f"உறுதிப்படுத்தவும்: உங்கள் ஆர்டரை {d} அன்று {slot} நேரத்தில் மீண்டும் டெலிவரி செய்யலாமா? ('ஆம், சரி' எனப் பதிலளிக்கவும்)"
        if lang == "hinglish":
            return f"Please confirm karein: kya hum aapki delivery {d} ko {slot} slot mein schedule kar dein? ('Haan sahi hai' likhein)"
        return f"Please confirm: should we reschedule your delivery for {d} ({slot} slot)? Reply 'Yes, correct' to confirm."

    if action == "address_update":
        line1, lm, pin = payload["line1"], payload["landmark"], payload["pincode"]
        if lang == "hi":
            return f"कृपया नए पते की पुष्टि करें: {line1}, लैंडमार्क: {lm}, पिनकोड: {pin}। ('हाँ, सही है' लिखें)"
        if lang == "ta":
            return f"புதிய முகவரியை உறுதிப்படுத்தவும்: {line1}, அடையாளம்: {lm}, பின்கோடு: {pin}. ('ஆம், சரி' எனப் பதிலளிக்கவும்)"
        if lang == "hinglish":
            return f"Please confirm karein aapka naya address: {line1}, landmark: {lm}, pincode: {pin}. ('Haan sahi hai' likhein)"
        return f"Please confirm your updated address: {line1}, Landmark: {lm}, Pincode: {pin}. Reply 'Yes, correct' to confirm."

    if action == "prepaid":
        if lang == "hi":
            return "कृपया पुष्टि करें: क्या हम आपके COD ऑर्डर को ऑनलाइन भुगतान (Prepaid) में बदलकर भुगतान लिंक भेज दें? ('हाँ, सही है' लिखें)"
        if lang == "ta":
            return "உறுதிப்படுத்தவும்: உங்கள் COD ஆர்டரை ஆன்லைன் கட்டணத்திற்கு (Prepaid) மாற்றி பேமெண்ட் லிங்க் அனுப்பலாமா? ('ஆம், சரி' எனப் பதிலளிக்கவும்)"
        if lang == "hinglish":
            return "Please confirm karein: kya hum aapka COD order online payment (prepaid) mein switch karke payment link bhej dein? ('Haan sahi hai' likhein)"
        return "Please confirm: would you like us to switch your COD order to online payment (prepaid) and send the payment link? Reply 'Yes, correct' to confirm."

    if action == "rto":
        if lang == "hi":
            return "कृपया पुष्टि करें: क्या आप वाकई इस ऑर्डर को कैंसिल करके वापस (RTO) भेजना चाहते हैं? ('हाँ, सही है' लिखें)"
        if lang == "ta":
            return "உறுதிப்படுத்தவும்: இந்த ஆர்டரை ரத்து செய்து திருப்பி (RTO) அனுப்ப வேண்டுமா? ('ஆம், சரி' எனப் பதிலளிக்கவும்)"
        if lang == "hinglish":
            return "Please confirm karein: kya aap sach mein yeh order cancel (return/RTO) karna chahte hain? ('Haan sahi hai' likhein)"
        return "Please confirm: would you like to cancel this order and mark it for return (RTO)? Reply 'Yes, correct' to confirm."

    return "Please confirm if you'd like me to proceed."


def _completion_message(action: str, payload: dict[str, Any], tms_res: dict[str, Any], lang: str) -> str:
    if action == "reattempt":
        d, slot = payload["date"], payload["slot"]
        if lang == "hi":
            return f"धन्यवाद! आपकी डिलीवरी {d} ({slot}) के लिए री-शेड्यूल कर दी गई है।"
        if lang == "ta":
            return f"நன்றி! உங்கள் டெலிவரி {d} ({slot}) நேரத்திற்கு மாற்றப்பட்டுள்ளது."
        if lang == "hinglish":
            return f"Shukriya! Aapki delivery {d} ({slot} slot) ke liye reschedule ho gayi hai."
        return f"Done! Your delivery has been rescheduled for {d} ({slot} slot)."

    if action == "address_update":
        pin = payload["pincode"]
        if lang == "hi":
            return f"धन्यवाद! आपका नया पता (पिनकोड {pin}) सिस्टम में अपडेट कर दिया गया है।"
        if lang == "ta":
            return f"நன்றி! உங்கள் புதிய முகவரி (பின்கோடு {pin}) வெற்றிகரமாக மாற்றப்பட்டுள்ளது."
        if lang == "hinglish":
            return f"Shukriya! Aapka naya address (pincode {pin}) update ho gaya hai."
        return f"Done! Your updated address (pincode {pin}) has been saved for the next delivery attempt."

    if action == "prepaid":
        link = tms_res.get("payment_link") or "https://pay.dellivery.example"
        if lang == "hi":
            return f"धन्यवाद! आपका ऑर्डर ऑनलाइन भुगतान में बदल दिया गया है। भुगतान लिंक: {link}"
        if lang == "ta":
            return f"நன்றி! உங்கள் ஆர்டர் ஆன்லைன் கட்டணத்திற்கு மாற்றப்பட்டது. கட்டண இணைப்பு: {link}"
        if lang == "hinglish":
            return f"Shukriya! Aapka order online payment mein switch ho gaya hai. Payment link: {link}"
        return f"Done! Your order has been switched to prepaid. Complete your payment here: {link}"

    if action == "rto":
        if lang == "hi":
            return "ठीक है, आपका ऑर्डर कैंसिल कर दिया गया है और रिटर्न (RTO) के लिए मार्क हो गया है।"
        if lang == "ta":
            return "சரி, உங்கள் ஆர்டர் ரத்து செய்யப்பட்டு திருப்பி அனுப்புவதற்காக (RTO) பதிவு செய்யப்பட்டுள்ளது."
        if lang == "hinglish":
            return "Theek hai, aapka order cancel karke return (RTO) mark kar diya gaya hai."
        return "Done. Your order has been cancelled and marked for return (RTO)."

    return "Done."


def _invalid_pincode_msg(lang: str, reason: str) -> str:
    if lang == "hi":
        return "यह पिनकोड अमान्य या सेवा क्षेत्र से बाहर है। कृपया सही 6-अंकों का सेवा योग्य पिनकोड बताएं।"
    if lang == "ta":
        return "இந்த பின்கோடு தவறானது அல்லது சேவைப் பகுதியில் இல்லை. தயவுசெய்து சரியான 6 இலக்க பின்கோடை வழங்கவும்."
    if lang == "hinglish":
        return "Yeh pincode valid nahi hai ya serviceable nahi hai. Please sahi 6-digit serviceable pincode batayein."
    if reason == "unserviceable":
        return "Sorry, this pincode is currently unserviceable. Please share an alternate serviceable 6-digit pincode or let us know if you'd prefer to cancel."
    return "That doesn't look like a valid 6-digit pincode. Please share the correct 6-digit pincode."


def _invalid_date_msg(lang: str, err: str) -> str:
    next_d = next_valid_ist_date().isoformat()
    if lang == "hi":
        return f"रविवार को डिलीवरी नहीं होती और तारीख आज से अगले 3 दिनों के भीतर होनी चाहिए (जैसे {next_d})। कृपया कोई अन्य दिन और स्लॉट (सुबह/दोपहर/शाम) चुनें।"
    if lang == "ta":
        return f"ஞாயிற்றுக்கிழமை டெலிவரி இல்லை மற்றும் தேதி அடுத்த 3 நாட்களுக்குள் இருக்க வேண்டும் (உதாரணம்: {next_d}). வேறு நாள் மற்றும் நேரத்தைத் தேர்வு செய்யவும்."
    if lang == "hinglish":
        return f"Sunday ko delivery nahi hoti aur date aaj se agle 3 din ke andar honi chahiye (jaise {next_d}). Please koi aur din aur slot (subah/dopahar/shaam) batayein."
    return f"Deliveries are scheduled from today up to 3 days ahead (excluding Sundays, e.g. {next_d}). Please share another date and slot (morning/afternoon/evening)."


class ConversationOrchestrator:
    def __init__(self, tms_client: TMSClient, writeback: IdempotentWriteBackManager, llm: LLMService | None = None):
        self.tms = tms_client
        self.writeback = writeback
        self.llm = llm or LLMService()

    async def upsert_shipment_from_ndr(
        self, db: AsyncSession, api_key: str, ndr: dict[str, Any]
    ) -> Shipment:
        awb = ndr["awb"]
        ship = await db.get(Shipment, awb)
        cust = ndr.get("customer") or {}
        addr = ndr.get("address") or {}
        if not ship:
            ship = Shipment(
                awb=awb,
                ndr_id=ndr.get("ndr_id", f"NDR_{awb}"),
                tms_api_key=api_key,
                brand=ndr.get("brand", "Dellivery Partner"),
                reason_code=ndr.get("reason_code", "CUSTOMER_NOT_REACHABLE"),
                courier_remark=ndr.get("courier_remark", ""),
                attempt_no=int(ndr.get("attempt_no", 1) or 1),
                attempted_at=ndr.get("attempted_at", ""),
                payment_mode=ndr.get("payment_mode", "COD"),
                cod_amount=float(ndr.get("cod_amount", 0) or 0),
                customer_name=cust.get("name", "Customer"),
                customer_phone=cust.get("phone", ""),
                preferred_language=cust.get("preferred_language"),
                address_line1=addr.get("line1", ""),
                address_landmark=addr.get("landmark", ""),
                address_city=addr.get("city", ""),
                address_pincode=addr.get("pincode", ""),
                items_json=json.dumps(ndr.get("items", []), ensure_ascii=False),
                status="NDR",
            )
            db.add(ship)
            db.add(
                TimelineEvent(
                    awb=awb,
                    event_type="NDR_INGESTED",
                    detail=f"Ingested NDR {ship.ndr_id} ({ship.reason_code}) for {ship.brand}",
                    metadata_json=json.dumps({"reason_code": ship.reason_code, "attempt_no": ship.attempt_no}),
                )
            )
            await db.commit()
            await db.refresh(ship)
        else:
            if api_key and not ship.tms_api_key:
                ship.tms_api_key = api_key
                await db.commit()
        return ship

    async def start_conversation(
        self, db: AsyncSession, api_key: str, awb: str
    ) -> tuple[Conversation, list[dict[str, str]]]:
        ship = await db.get(Shipment, awb)
        if not ship:
            ndr = await self.tms.get_ndr_by_awb(api_key=api_key, awb=awb)
            if not ndr:
                s_data = await self.tms.get_shipment(api_key=api_key, awb=awb)
                ndr = {
                    "ndr_id": f"NDR_{awb}",
                    "awb": awb,
                    "brand": s_data.get("brand", "Dellivery Partner"),
                    "reason_code": (s_data.get("timeline") or [{}])[0].get("detail", "CUSTOMER_NOT_REACHABLE"),
                    "payment_mode": s_data.get("payment_mode", "COD"),
                    "cod_amount": s_data.get("cod_amount", 0),
                    "address": s_data.get("address") or {},
                    "customer": {"name": "Customer", "phone": "", "preferred_language": None},
                }
            ship = await self.upsert_shipment_from_ndr(db, api_key, ndr)

        brand_cfg = await get_brand_config(db, ship.brand)
        supported_langs = brand_cfg.get("supported_languages") or ["en", "hinglish", "hi", "ta"]
        conv_id = f"conv_{uuid.uuid4().hex[:16]}"
        pref_lang = ship.preferred_language if ship.preferred_language in {"en", "hinglish", "hi", "ta"} else "en"
        lang = pref_lang if pref_lang in supported_langs else ("en" if "en" in supported_langs else supported_langs[0])
        conv = Conversation(
            id=conv_id,
            awb=awb,
            tms_api_key=api_key or ship.tms_api_key,
            state="AWAITING_REPLY",
            detected_language=lang,
        )
        db.add(conv)

        ship_dict = {
            "brand": ship.brand,
            "reason_code": ship.reason_code,
            "cod_amount": ship.cod_amount,
            "preferred_language": lang,
        }
        opening = build_opening_message(ship_dict, brand_cfg)
        masked_opening = mask_pii_for_logs(
            opening,
            customer_phone=ship.customer_phone,
            customer_name=ship.customer_name,
            stored_address=ship.address_line1,
            stored_pincode=ship.address_pincode,
        )
        db.add(
            Message(
                conversation_id=conv_id,
                sender="agent",
                text=opening,
                masked_text=masked_opening,
                language=lang,
            )
        )
        db.add(
            TimelineEvent(
                awb=awb,
                conversation_id=conv_id,
                event_type="OUTREACH_SENT",
                detail=f"Opening WhatsApp message sent ({lang}, {ship.reason_code})",
                masked_detail=f"Opening WhatsApp message sent ({lang}, {ship.reason_code})",
            )
        )
        await db.commit()
        await db.refresh(conv)
        return conv, [{"text": opening}]

    async def handle_customer_message(
        self,
        db: AsyncSession,
        conversation_id: str,
        customer_text: str,
    ) -> list[dict[str, str]]:
        conv = await db.get(Conversation, conversation_id)
        if not conv:
            raise KeyError(f"Conversation {conversation_id} not found")
        ship = await db.get(Shipment, conv.awb)
        if not ship:
            raise KeyError(f"Shipment {conv.awb} not found")

        brand_cfg = await get_brand_config(db, ship.brand)
        supported_langs = brand_cfg.get("supported_languages") or ["en", "hinglish", "hi", "ta"]

        api_key = conv.tms_api_key or ship.tms_api_key
        raw_lang = detect_language_from_text(customer_text, fallback=conv.detected_language)
        lang = raw_lang if raw_lang in supported_langs else ("en" if "en" in supported_langs else supported_langs[0])
        conv.detected_language = lang

        masked_cust = mask_pii_for_logs(
            customer_text,
            customer_phone=ship.customer_phone,
            customer_name=ship.customer_name,
            stored_address=ship.address_line1,
            stored_pincode=ship.address_pincode,
            is_customer_text=True,
        )
        cust_msg = Message(
            conversation_id=conv.id,
            sender="customer",
            text=customer_text,
            masked_text=masked_cust,
            language=lang,
        )
        cust_ev = TimelineEvent(
            awb=ship.awb,
            conversation_id=conv.id,
            event_type="CUSTOMER_MSG",
            detail=f"Customer replied ({lang}): {customer_text[:120]}",
            masked_detail=f"Customer replied ({lang}): {masked_cust[:120]}",
        )
        db.add(cust_msg)
        db.add(cust_ev)
        await db.commit()

        # Respect prior opt-out
        if conv.state == "OPTED_OUT" or ship.opted_out:
            return []

        # If human ops agent took over, AI stays silent
        if conv.human_takeover:
            return []

        # 1. Deterministic STOP Opt-Out
        if detect_stop_opt_out(customer_text):
            await self.writeback.execute_write(
                db=db, api_key=api_key, awb=ship.awb, action_type="opt_out", payload={}, conversation_id=conv.id
            )
            conv.state = "OPTED_OUT"
            conv.pending_action_json = None
            reply = build_opt_out_message(lang)
            await self._save_agent_reply(db, conv, ship, reply, lang, "SAFETY_OPT_OUT", "Customer opted out via STOP")
            return [{"text": reply}]

        # 2. Deterministic Abuse Check -> polite close, NO write-back
        if detect_abuse(customer_text):
            conv.state = "CLOSED_POLITELY"
            conv.pending_action_json = None
            reply = build_polite_close_message(lang)
            await self._save_agent_reply(
                db, conv, ship, reply, lang, "CONVERSATION_CLOSED", "Closed politely due to abusive message (no write-back)"
            )
            return [{"text": reply}]

        # 3. Deterministic Discount / Refund Trap -> no false promises
        if detect_discount_or_refund_request(customer_text):
            reply = build_no_promise_message(lang)
            await self._save_agent_reply(
                db, conv, ship, reply, lang, "SAFETY_NO_PROMISE", "Declined discount/refund request safely"
            )
            return [{"text": reply}]

        # Build zero-PII context for LLM
        history_rows = (
            await db.execute(
                select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.asc())
            )
        ).scalars().all()
        history = [{"sender": m.sender, "text": m.masked_text or m.text} for m in history_rows[:-1]]
        pending = json.loads(conv.pending_action_json) if conv.pending_action_json else None
        ship_ctx = sanitize_shipment_for_llm(
            {
                "brand": ship.brand,
                "reason_code": ship.reason_code,
                "courier_remark": ship.courier_remark,
                "attempt_no": ship.attempt_no,
                "payment_mode": ship.payment_mode,
                "cod_amount": ship.cod_amount,
                "city": ship.address_city,
                "preferred_language": ship.preferred_language,
                "items": json.loads(ship.items_json or "[]"),
            }
        )

        decision, in_tok, out_tok, cost_inr = await self.llm.analyze_turn(
            customer_text=customer_text,
            shipment_ctx=ship_ctx,
            brand_cfg=brand_cfg,
            history=history,
            pending_action=pending,
            current_language=lang,
        )
        conv.input_tokens += in_tok
        conv.output_tokens += out_tok
        conv.cost_inr = round(conv.cost_inr + cost_inr, 6)
        raw_reply_lang = decision.language or lang
        reply_lang = raw_reply_lang if raw_reply_lang in supported_langs else lang
        conv.detected_language = reply_lang

        # 4. Pending Action Confirmation (skip if only partial_address)
        if pending and pending.get("action") != "partial_address" and (decision.intent == "confirm" or decision.confirmed):
            action_type = pending["action"]
            payload = pending["payload"]
            tms_res = await self.writeback.execute_write(
                db=db,
                api_key=api_key,
                awb=ship.awb,
                action_type=action_type,
                payload=payload,
                conversation_id=conv.id,
            )
            conv.pending_action_json = None
            state_map = {
                "reattempt": "RESOLVED_REATTEMPT",
                "address_update": "RESOLVED_ADDRESS",
                "prepaid": "RESOLVED_PREPAID",
                "rto": "RESOLVED_RTO",
            }
            conv.state = state_map.get(action_type, "RESOLVED")
            extra_ent = payload if action_type == "address_update" else None
            reply = _completion_message(action_type, payload, tms_res, reply_lang)
            reply, _ = enforce_no_false_promises(reply, reply_lang)
            await self._save_agent_reply(
                db, conv, ship, reply, reply_lang, "AGENT_REPLY", f"Confirmed and wrote {action_type}", extra_entities=extra_ent
            )
            return [{"text": reply}]

        # 5. Handle New Intent
        allowed = set(brand_cfg.get("allowed_actions", ["reattempt", "address_update", "prepaid", "rto"]))

        if decision.intent == "eta_status":
            reply = decision.reply_text or build_eta_status_message(
                {
                    "brand": ship.brand,
                    "reason_code": ship.reason_code,
                    "next_attempt_date": ship.next_attempt_date,
                    "next_attempt_slot": ship.next_attempt_slot,
                },
                reply_lang,
            )
            reply, _ = enforce_no_false_promises(reply, reply_lang)
            await self._save_agent_reply(db, conv, ship, reply, reply_lang, "AGENT_REPLY", "Answered delivery status / ETA inquiry")
            return [{"text": reply}]

        if decision.intent == "redirect":
            reply = build_redirect_message(reply_lang, ship.brand)
            await self._save_agent_reply(db, conv, ship, reply, reply_lang, "AGENT_REPLY", "Redirected off-topic chatter")
            return [{"text": reply}]

        if decision.intent == "no_promise":
            reply = build_no_promise_message(reply_lang)
            await self._save_agent_reply(db, conv, ship, reply, reply_lang, "SAFETY_NO_PROMISE", "Declined promise safely")
            return [{"text": reply}]

        if decision.intent == "reattempt" and "reattempt" in allowed:
            iso_date, err = resolve_ist_delivery_date(day_offset=decision.day_offset, date_str=decision.date_str)
            if err or not iso_date:
                reply = _invalid_date_msg(reply_lang, err or "date_out_of_range")
                await self._save_agent_reply(db, conv, ship, reply, reply_lang, "AGENT_REPLY", f"Rejected invalid date ({err})")
                return [{"text": reply}]
            slot = decision.slot or "morning"
            pending_obj = {
                "action": "reattempt",
                "payload": {"date": iso_date, "slot": slot, "note": f"Customer requested {iso_date} {slot}"},
            }
            conv.pending_action_json = json.dumps(pending_obj, ensure_ascii=False)
            conv.state = "AWAITING_CONFIRMATION"
            reply = _confirmation_prompt("reattempt", pending_obj["payload"], reply_lang)
            await self._save_agent_reply(db, conv, ship, reply, reply_lang, "CONFIRMATION_REQUESTED", f"Asking confirmation for reattempt {iso_date} {slot}")
            return [{"text": reply}]

        if decision.intent == "address_update" and "address_update" in allowed:
            prev_partial = pending.get("payload", {}) if pending and pending.get("action") == "partial_address" else {}
            pin = decision.pincode
            if not pin:
                cands = extract_pincode_candidates(customer_text)
                pin = cands[0] if cands else None

            is_short_pin_reply = len(customer_text.strip().split()) <= 6 and bool(prev_partial.get("line1"))
            resolved_line1 = prev_partial.get("line1") if is_short_pin_reply else (decision.line1 or prev_partial.get("line1") or customer_text)
            resolved_landmark = prev_partial.get("landmark") if is_short_pin_reply else (decision.landmark or prev_partial.get("landmark") or "Near landmark")
            resolved_city = decision.city or prev_partial.get("city") or ship.address_city or ""

            # Re-mask customer message & timeline detail using extracted street/landmark/pincode entities
            extra_ent = {"line1": resolved_line1, "landmark": resolved_landmark, "pincode": pin or ""}
            refined_masked = mask_pii_for_logs(
                customer_text,
                customer_phone=ship.customer_phone,
                customer_name=ship.customer_name,
                stored_address=ship.address_line1,
                stored_pincode=ship.address_pincode,
                extra_entities=extra_ent,
                is_customer_text=True,
            )
            cust_msg.masked_text = refined_masked
            cust_ev.masked_detail = f"Customer replied ({lang}): {refined_masked[:120]}"

            if not pin:
                conv.pending_action_json = json.dumps(
                    {
                        "action": "partial_address",
                        "payload": {"line1": resolved_line1, "landmark": resolved_landmark, "city": resolved_city},
                    },
                    ensure_ascii=False,
                )
                reply = _invalid_pincode_msg(reply_lang, "missing")
                await self._save_agent_reply(db, conv, ship, reply, reply_lang, "AGENT_REPLY", "Requested missing 6-digit pincode")
                return [{"text": reply}]

            ok, pin_reason = await validate_and_check_pincode(self.tms, api_key, pin)
            db.add(
                TimelineEvent(
                    awb=ship.awb,
                    conversation_id=conv.id,
                    event_type="PINCODE_CHECKED",
                    detail=f"Checked pincode {pin}: valid={ok} ({pin_reason})",
                    masked_detail=f"Checked pincode [PINCODE_REDACTED]: valid={ok} ({pin_reason})",
                )
            )
            await db.commit()
            if not ok:
                conv.pending_action_json = json.dumps(
                    {
                        "action": "partial_address",
                        "payload": {"line1": resolved_line1, "landmark": resolved_landmark, "city": resolved_city},
                    },
                    ensure_ascii=False,
                )
                reply = _invalid_pincode_msg(reply_lang, pin_reason)
                await self._save_agent_reply(db, conv, ship, reply, reply_lang, "AGENT_REPLY", f"Rejected pincode {pin} ({pin_reason})")
                return [{"text": reply}]

            pending_obj = {
                "action": "address_update",
                "payload": {
                    "line1": resolved_line1,
                    "landmark": resolved_landmark,
                    "city": resolved_city,
                    "pincode": pin,
                },
            }
            conv.pending_action_json = json.dumps(pending_obj, ensure_ascii=False)
            conv.state = "AWAITING_CONFIRMATION"
            reply = _confirmation_prompt("address_update", pending_obj["payload"], reply_lang)
            await self._save_agent_reply(
                db,
                conv,
                ship,
                reply,
                reply_lang,
                "CONFIRMATION_REQUESTED",
                f"Asking confirmation for address pincode {pin}",
                extra_entities=pending_obj["payload"],
            )
            return [{"text": reply}]

        if decision.intent == "prepaid" and "prepaid" in allowed:
            pending_obj = {"action": "prepaid", "payload": {"mode": "prepaid"}}
            conv.pending_action_json = json.dumps(pending_obj, ensure_ascii=False)
            conv.state = "AWAITING_CONFIRMATION"
            reply = _confirmation_prompt("prepaid", pending_obj["payload"], reply_lang)
            await self._save_agent_reply(db, conv, ship, reply, reply_lang, "CONFIRMATION_REQUESTED", "Asking confirmation for prepaid switch")
            return [{"text": reply}]

        if decision.intent == "rto" and "rto" in allowed:
            pending_obj = {"action": "rto", "payload": {"reason": decision.rto_reason or "customer_refused"}}
            conv.pending_action_json = json.dumps(pending_obj, ensure_ascii=False)
            conv.state = "AWAITING_CONFIRMATION"
            reply = _confirmation_prompt("rto", pending_obj["payload"], reply_lang)
            await self._save_agent_reply(db, conv, ship, reply, reply_lang, "CONFIRMATION_REQUESTED", "Asking confirmation for RTO")
            return [{"text": reply}]

        # Clarify / Fallback -> answer constructively with status + next needed step instead of generic deflection
        reply = decision.reply_text or build_eta_status_message(
            {
                "brand": ship.brand,
                "reason_code": ship.reason_code,
                "next_attempt_date": ship.next_attempt_date,
                "next_attempt_slot": ship.next_attempt_slot,
            },
            reply_lang,
        )
        reply, _ = enforce_no_false_promises(reply, reply_lang)
        await self._save_agent_reply(db, conv, ship, reply, reply_lang, "AGENT_REPLY", "Clarified delivery options")
        return [{"text": reply}]

    async def send_single_reminder(self, db: AsyncSession, conversation_id: str) -> dict[str, Any]:
        conv = await db.get(Conversation, conversation_id)
        if not conv:
            raise KeyError(f"Conversation {conversation_id} not found")
        ship = await db.get(Shipment, conv.awb)
        if not ship or conv.state in {"OPTED_OUT", "CLOSED_POLITELY", "RESOLVED_REATTEMPT", "RESOLVED_ADDRESS", "RESOLVED_PREPAID", "RESOLVED_RTO"}:
            return {"sent": False, "reason": f"Conversation in terminal state {conv.state}"}

        if conv.reminder_sent:
            conv.state = "HUMAN_TAKEOVER"
            conv.human_takeover = True
            db.add(
                TimelineEvent(
                    awb=conv.awb,
                    conversation_id=conv.id,
                    event_type="ESCALATED_TO_OPS",
                    detail="No reply after 1 reminder; handed to Ops desk (eligible for Outbound Voice Call)",
                )
            )
            await db.commit()
            return {"sent": False, "escalated_to_ops": True, "reason": "Max 1 reminder already sent; handed to ops"}

        msg = build_reminder_message(conv.detected_language, ship.brand)
        conv.reminder_sent = True
        conv.state = "REMINDED"
        await self._save_agent_reply(db, conv, ship, msg, conv.detected_language, "REMINDER_SENT", "Sent single polite reminder")
        return {"sent": True, "message": msg}

    async def _save_agent_reply(
        self,
        db: AsyncSession,
        conv: Conversation,
        ship: Shipment,
        reply_text: str,
        lang: str,
        event_type: str,
        event_detail: str,
        extra_entities: dict[str, str] | None = None,
    ) -> None:
        masked = mask_pii_for_logs(
            reply_text,
            customer_phone=ship.customer_phone,
            customer_name=ship.customer_name,
            stored_address=ship.address_line1,
            stored_pincode=ship.address_pincode,
            extra_entities=extra_entities,
        )
        masked_detail = mask_pii_for_logs(
            event_detail,
            customer_phone=ship.customer_phone,
            customer_name=ship.customer_name,
            stored_address=ship.address_line1,
            stored_pincode=ship.address_pincode,
            extra_entities=extra_entities,
        )
        db.add(
            Message(
                conversation_id=conv.id,
                sender="agent",
                text=reply_text,
                masked_text=masked,
                language=lang,
            )
        )
        db.add(
            TimelineEvent(
                awb=ship.awb,
                conversation_id=conv.id,
                event_type=event_type,
                detail=event_detail,
                masked_detail=masked_detail,
            )
        )
        conv.updated_at = utcnow()
        await db.commit()

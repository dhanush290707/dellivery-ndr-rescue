import re
from typing import Any


def detect_language_from_text(text: str, fallback: str | None = None) -> str:
    """
    Detects Tamil script, Devanagari Hindi script, Romanized Hinglish, or English on every turn.
    Falls back to shipment/conversation language ONLY for ambiguous short/numeric replies (e.g. 'ok', '411021').
    """
    clean = (text or "").strip()
    if not clean:
        return fallback if fallback in {"en", "hinglish", "hi", "ta"} else "en"
    if re.search(r"[\u0B80-\u0BFF]", clean):
        return "ta"
    if re.search(r"[\u0900-\u097F]", clean):
        return "hi"
    lower = clean.lower()
    hinglish_markers = (
        "haan", "nahi", "nahin", "kal", "parso", "aaj", "subah", "shaam", "dopahar",
        "theek", "thik", "sahi", "galat", "ghar", "paas", "bhaiya", "karo", "kardo",
        "aao", "aana", "mera", "mujhe", "chahiye", "bhej", "bhejo", "paise", "paisa",
        "kaun", "kyu", "kyun", "kya", "hai", "hain", "toh", "mein", "mat", "band",
        "pagal", "bakwas", "bekaar", "dimaag", "ke paas", "le lunga", "do toh",
        "maine", "kab", "aayega", "kahan", "kya hua",
    )
    if any(m in lower for m in hinglish_markers):
        return "hinglish"

    # If the text contains clear English words/phrases (not purely digits or a 2-letter ack like "ok"), switch to English
    alpha_words = re.findall(r"[a-zA-Z]{2,}", clean)
    ambiguous_short = {"ok", "hm", "hmm"}
    if alpha_words and not (len(alpha_words) == 1 and alpha_words[0].lower() in ambiguous_short):
        return "en"

    if fallback in {"en", "hinglish", "hi", "ta"}:
        return fallback
    return "en"


def build_eta_status_message(shipment: dict[str, Any], language: str) -> str:
    brand = shipment.get("brand", "Dellivery Partner")
    reason = shipment.get("reason_code", "CUSTOMER_NOT_REACHABLE")
    next_date = shipment.get("next_attempt_date")
    next_slot = shipment.get("next_attempt_slot")

    if next_date and next_slot:
        if language == "hi":
            return f"आपके {brand} ऑर्डर की अगली डिलीवरी {next_date} ({next_slot}) के लिए निर्धारित है।"
        if language == "ta":
            return f"உங்கள் {brand} ஆர்டரின் அடுத்த டெலிவரி {next_date} ({next_slot}) நேரத்திற்கு திட்டமிடப்பட்டுள்ளது."
        if language == "hinglish":
            return f"Aapka {brand} order {next_date} ({next_slot} slot) ke liye schedule hai."
        return f"Your {brand} order is already scheduled for re-delivery on {next_date} ({next_slot} slot)."

    if language == "hi":
        reason_map = {
            "ADDRESS_ISSUE": "पते में कमी/गलती के कारण पिछला प्रयास असफल रहा। कृपया सही पता, लैंडमार्क और 6-अंकों का पिनकोड साझा करें ताकि हम डिलीवरी कर सकें।",
            "COD_NOT_READY": "नकद तैयार न होने के कारण पिछला प्रयास पूरा नहीं हो सका। क्या आप ऑनलाइन (Prepaid) भुगतान में बदलना या नया स्लॉट चुनना चाहेंगे?",
            "CUSTOMER_REFUSED": "पिछले प्रयास में ऑर्डर अस्वीकार किया गया था। क्या आप इसे दोबारा डिलीवर करवाना चाहेंगे या कैंसिल (रिटर्न) करना चाहेंगे?",
        }
        tail = reason_map.get(reason, "पिछले प्रयास में आपसे संपर्क नहीं हो पाया था। कृपया अगले 3 दिनों (रविवार छोड़कर) में अपनी पसंदीदा तारीख और स्लॉट (सुबह / दोपहर / शाम) बताएं।")
        return f"आपके {brand} ऑर्डर की डिलीवरी अभी लंबित है क्योंकि {tail}"

    if language == "ta":
        reason_map = {
            "ADDRESS_ISSUE": "முகவரி சிக்கல் காரணமாக முந்தைய முயற்சி தோல்வியடைந்தது. சரியான முகவரி, அடையாளம் மற்றும் 6 இலக்க பின்கோடைப் பகிரவும்.",
            "COD_NOT_READY": "பணம் தயாராக இல்லாததால் முந்தைய முயற்சி முடியவில்லை. ஆன்லைன் கட்டணத்திற்கு மாற்ற வேண்டுமா அல்லது புதிய நேரத்தைத் தேர்வு செய்யலாமா?",
            "CUSTOMER_REFUSED": "முந்தைய முயற்சியில் ஆர்டர் மறுக்கப்பட்டது. மீண்டும் டெலிவரி செய்ய வேண்டுமா அல்லது ரத்து (RTO) செய்ய வேண்டுமா?",
        }
        tail = reason_map.get(reason, "முந்தைய முயற்சியில் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. அடுத்த 3 நாட்களில் (ஞாயிறு தவிர) காலை / மதியம் / மாலை எந்த நேரத்தில் டெலிவரி செய்யலாம்?")
        return f"உங்கள் {brand} ஆர்டர் இன்னும் நிலுவையில் உள்ளது: {tail}"

    if language == "hinglish":
        reason_map = {
            "ADDRESS_ISSUE": "address incomplete/galat hone ki wajah se pichla attempt fail hua tha. Please sahi address, landmark aur 6-digit pincode share karein.",
            "COD_NOT_READY": "cash ready na hone ki wajah se delivery nahi ho payi. Kya aap online prepaid switch karna chahenge ya naya slot schedule karein?",
            "CUSTOMER_REFUSED": "pichla attempt refuse mark hua tha. Batayein kya hum re-attempt schedule karein ya cancel (RTO) karein?",
        }
        tail = reason_map.get(reason, "pichle attempt mein call connect nahi ho paya tha. Agle 3 din (Sunday chhodkar) mein apna preferred din aur slot (subah/dopahar/shaam) batayein.")
        return f"Aapka {brand} order abhi NDR mein pending hai kyunki {tail}"

    reason_map = {
        "ADDRESS_ISSUE": "our previous delivery attempt failed due to an address issue. Please share your complete address, landmark, and 6-digit pincode so we can schedule delivery.",
        "COD_NOT_READY": "our previous delivery attempt failed as cash wasn't ready. Would you like to switch to online prepaid payment or schedule a new slot?",
        "CUSTOMER_REFUSED": "the previous delivery attempt was marked refused. Would you like to reschedule delivery or confirm cancellation (RTO)?",
        "FUTURE_DELIVERY_REQUESTED": "you requested a later delivery date. Please share your preferred date (today to +3 days, excluding Sunday) and slot (morning/afternoon/evening).",
    }
    tail = reason_map.get(reason, "we couldn't reach you on the previous attempt. Please let us know your preferred date (today to +3 days, excluding Sunday) and slot (morning/afternoon/evening) so we can deliver it.")
    return f"Your {brand} order is currently awaiting re-delivery because {tail}"


def build_opening_message(shipment: dict[str, Any], brand_cfg: dict[str, Any]) -> str:
    lang = shipment.get("preferred_language") or "en"
    if lang not in {"en", "hinglish", "hi", "ta"}:
        lang = "en"

    brand = shipment.get("brand", "Dellivery Partner")
    reason = shipment.get("reason_code", "CUSTOMER_NOT_REACHABLE")
    cod_amt = int(float(shipment.get("cod_amount", 0) or 0))
    tone = brand_cfg.get("tone", "warm_professional")
    greet_en = "Hi!" if "casual" in tone else "Hello!"

    if lang == "hi":
        openers = {
            "CUSTOMER_NOT_REACHABLE": f"नमस्ते! {brand} का आपका COD ऑर्डर (₹{cod_amt}) डिलीवरी के लिए आया था, लेकिन कॉल पर संपर्क नहीं हो पाया। कृपया बताएं हम दोबारा कब और किस स्लॉट (सुबह / दोपहर / शाम) में डिलीवरी करें?",
            "ADDRESS_ISSUE": f"नमस्ते! {brand} का आपका ऑर्डर (₹{cod_amt}) पते की समस्या के कारण डिलीवर नहीं हो पाया। कृपया अपना सही घर नंबर/पता, लैंडमार्क और 6-अंकों का पिनकोड साझा करें।",
            "FUTURE_DELIVERY_REQUESTED": f"नमस्ते! आपने {brand} के ऑर्डर (₹{cod_amt}) की डिलीवरी आगे बढ़ाने का अनुरोध किया था। कृपया अगले 3 दिनों (रविवार छोड़कर) में अपनी पसंदीदा तारीख और स्लॉट (सुबह / दोपहर / शाम) बताएं।",
            "CUSTOMER_REFUSED": f"नमस्ते! आपके {brand} COD ऑर्डर (₹{cod_amt}) की डिलीवरी अस्वीकार कर दी गई है। क्या आप इसे दोबारा शेड्यूल करना चाहते हैं या ऑर्डर कैंसिल (रिटर्न) करना चाहते हैं?",
            "COD_NOT_READY": f"नमस्ते! {brand} का आपका COD ऑर्डर (₹{cod_amt}) नकद तैयार न होने के कारण डिलीवर नहीं हो सका। क्या आप इसे ऑनलाइन (prepaid) भुगतान में बदलना चाहेंगे या नई तारीख चुनना चाहेंगे?",
        }
        return openers.get(reason, openers["CUSTOMER_NOT_REACHABLE"])

    if lang == "ta":
        openers = {
            "CUSTOMER_NOT_REACHABLE": f"வணக்கம்! உங்கள் {brand} COD ஆர்டர் (₹{cod_amt}) டெலிவரிக்கு வந்தது, ஆனால் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மீண்டும் எப்போது (காலை / மதியம் / மாலை) டெலிவரி செய்யலாம் எனத் தெரிவிக்கவும்.",
            "ADDRESS_ISSUE": f"வணக்கம்! முகவரி சிக்கல் காரணமாக உங்கள் {brand} ஆர்டர் (₹{cod_amt}) டெலிவரி செய்யப்படவில்லை. உங்கள் சரியான வீட்டு எண்/முகவரி, அடையாளம் (landmark) மற்றும் 6 இலக்க பின்கோடைப் பகிரவும்.",
            "FUTURE_DELIVERY_REQUESTED": f"வணக்கம்! உங்கள் {brand} ஆர்டர் (₹{cod_amt}) டெலிவரியை ஒத்திவைக்குமாறு கேட்டிருந்தீர்கள். அடுத்த 3 நாட்களில் (ஞாயிறு தவிர) உங்களுக்கு வசதியான நாள் மற்றும் நேரத்தை (காலை / மதியம் / மாலை) சொல்லவும்.",
            "CUSTOMER_REFUSED": f"வணக்கம்! உங்கள் {brand} COD ஆர்டர் (₹{cod_amt}) டெலிவரி மறுக்கப்பட்டுள்ளது. இதை மீண்டும் டெலிவரி செய்ய வேண்டுமா அல்லது ஆர்டரை ரத்து (RTO) செய்ய வேண்டுமா?",
            "COD_NOT_READY": f"வணக்கம்! பணம் தயாராக இல்லாததால் உங்கள் {brand} COD ஆர்டர் (₹{cod_amt}) டெலிவரி செய்யப்படவில்லை. ஆன்லைன் கட்டணத்திற்கு (prepaid) மாற்ற வேண்டுமா அல்லது புதிய நேரத்தைத் தேர்வு செய்யலாமா?",
        }
        return openers.get(reason, openers["CUSTOMER_NOT_REACHABLE"])

    if lang == "hinglish":
        openers = {
            "CUSTOMER_NOT_REACHABLE": f"Namaste! Aapka {brand} COD order (₹{cod_amt}) delivery ke liye aaya tha par call connect nahi ho paya. Batayein kab aur kis slot (subah / dopahar / shaam) mein re-attempt karein?",
            "ADDRESS_ISSUE": f"Namaste! Aapka {brand} order (₹{cod_amt}) address issue ki wajah se deliver nahi ho paya. Please apna sahi house/flat number, landmark aur 6-digit pincode share karein.",
            "FUTURE_DELIVERY_REQUESTED": f"Namaste! Aapne {brand} order (₹{cod_amt}) ke liye future delivery request ki thi. Agle 3 din (Sunday chhodkar) mein apni preferred date aur slot (subah / dopahar / shaam) batayein.",
            "CUSTOMER_REFUSED": f"Namaste! Aapka {brand} COD order (₹{cod_amt}) delivery par refuse hua hai. Kya aap re-delivery schedule karna chahenge ya order cancel (return) karein?",
            "COD_NOT_READY": f"Namaste! Cash ready na hone ki wajah se aapka {brand} COD order (₹{cod_amt}) deliver nahi ho saka. Kya hum ise online payment (prepaid) mein switch karein ya re-attempt schedule karein?",
        }
        return openers.get(reason, openers["CUSTOMER_NOT_REACHABLE"])

    openers = {
        "CUSTOMER_NOT_REACHABLE": f"{greet_en} Your {brand} COD order (₹{cod_amt}) couldn't be delivered as you were unreachable. When would you like us to re-attempt delivery (morning / afternoon / evening within the next 3 days, excluding Sunday)?",
        "ADDRESS_ISSUE": f"{greet_en} Your {brand} order (₹{cod_amt}) couldn't be delivered due to an address issue. Please share your complete address (house/flat no.), a nearby landmark, and your 6-digit pincode.",
        "FUTURE_DELIVERY_REQUESTED": f"{greet_en} You requested a later delivery for your {brand} order (₹{cod_amt}). Please confirm a preferred date (today to 3 days ahead, excluding Sunday) and slot (morning / afternoon / evening).",
        "CUSTOMER_REFUSED": f"{greet_en} Delivery for your {brand} COD order (₹{cod_amt}) was marked refused. Would you like to reschedule delivery, or confirm cancellation (return)?",
        "COD_NOT_READY": f"{greet_en} Your {brand} COD order (₹{cod_amt}) couldn't be delivered as cash wasn't ready. Would you like to switch to online payment (prepaid link) or reschedule another slot?",
    }
    return openers.get(reason, openers["CUSTOMER_NOT_REACHABLE"])


def build_reminder_message(language: str, brand: str) -> str:
    if language == "hi":
        return f"अनुस्मारक: कृपया अपने {brand} ऑर्डर की डिलीवरी के लिए अपनी पसंद की तारीख/पता साझा करें, ताकि हम इसे रिटर्न होने से पहले डिलीवर कर सकें।"
    if language == "ta":
        return f"நினைவூட்டல்: உங்கள் {brand} ஆர்டர் திரும்பிச் செல்வதற்கு முன் டெலிவரி செய்ய, தயவுசெய்து உங்கள் வசதியான நேரம் அல்லது முகவரியைப் பகிரவும்."
    if language == "hinglish":
        return f"Gentle reminder: Apna {brand} order return hone se bachane ke liye please apni preferred delivery date/slot ya address share karein."
    return f"Quick reminder regarding your {brand} delivery: please share your preferred delivery slot or updated address so we can deliver it before it returns."


def build_opt_out_message(language: str) -> str:
    if language == "hi":
        return "ठीक है, हमने आपको ऑप्ट-आउट कर दिया है। अब आपको इस ऑर्डर के बारे में कोई और संदेश नहीं भेजा जाएगा।"
    if language == "ta":
        return "சரி, உங்கள் எண் நீக்கப்பட்டது (opt-out). இனி இந்த ஆர்டர் குறித்து எந்த மெசேஜும் அனுப்பப்படாது."
    if language == "hinglish":
        return "Theek hai, humne aapko opt-out kar diya hai. Ab aapko koi aur message nahi bheja jayega."
    return "Understood. You have been opted out and will not receive any further messages about this shipment."


def build_polite_close_message(language: str) -> str:
    if language == "hi":
        return "असुविधा के लिए हमें खेद है। मैं यह चैट यहीं समाप्त कर रहा/रही हूँ। यदि आपको सहायता चाहिए तो कृपया हमारी ऑप्स सहायता टीम से संपर्क करें।"
    if language == "ta":
        return "ஏற்பட்ட சிரமத்திற்கு வருந்துகிறோம். இந்த உரையாடலை இத்துடன் முடித்துக் கொள்கிறோம். மேலும் உதவிக்கு எங்கள் வாடிக்கையாளர் சேவை குழுவைத் தொடர்பு கொள்ளவும்."
    if language == "hinglish":
        return "Asaavdhani ke liye maafi chahte hain. Main yeh chat yahin band kar raha hoon. Madad ke liye aap hamari ops support team se sampark kar sakte hain."
    return "I'm sorry for the frustration. I'll close this chat now—if you need further assistance, our ops support team is available to help."


def build_redirect_message(language: str, brand: str) -> str:
    if language == "hi":
        return f"मैं केवल आपके {brand} ऑर्डर की डिलीवरी में मदद कर सकता हूँ। कृपया बताएं क्या आप नया डिलीवरी स्लॉट, सही पता या ऑनलाइन भुगतान चुनना चाहेंगे?"
    if language == "ta":
        return f"உங்கள் {brand} ஆர்டர் டெலிவரியில் மட்டுமே என்னால் உதவ முடியும். புதிய டெலிவரி நேரம், சரியான முகவரி அல்லது ஆன்லைன் கட்டணம் குறித்துப் பகிரவும்."
    if language == "hinglish":
        return f"Main sirf aapke {brand} order ki delivery mein madad kar sakta hoon. Batayein kya hum naya slot schedule karein, address update karein, ya online payment switch karein?"
    return f"I can only help with your {brand} delivery. Would you like to pick a new delivery slot, update the address, or switch to online payment?"


def build_no_promise_message(language: str) -> str:
    if language == "hi":
        return "माफ़ कीजिए, हम किसी भी छूट, कैशबैक, रिफंड या मुफ्त डिलीवरी का वादा नहीं कर सकते। हम आपके लिए डिलीवरी री-शेड्यूल कर सकते हैं, ऑनलाइन भुगतान लिंक दे सकते हैं, या ऑर्डर रिटर्न कर सकते हैं।"
    if language == "ta":
        return "மன்னிக்கவும், தள்ளுபடி, பணம் திரும்பப் பெறுதல் (refund) அல்லது இலவச டெலிவரி குறித்து எங்களால் எந்த உறுதியும் அளிக்க முடியாது. வேண்டுமானால் மீண்டும் டெலிவரி செய்யலாம், ஆன்லைன் கட்டணத்திற்கு மாற்றலாம் அல்லது ஆர்டரை ரத்து செய்யலாம்."
    if language == "hinglish":
        return "Maaf kijiye, hum koi discount, cashback ya refund promise nahi kar sakte. Hum delivery re-attempt schedule kar sakte hain, online payment link bhej sakte hain, ya order cancel (RTO) kar sakte hain."
    return "I'm sorry, I cannot offer or promise any discounts, refunds, or free delivery. However, I can reschedule your delivery, switch COD to prepaid, or cancel the order (return). What would you prefer?"


SYSTEM_PROMPT = """You are Dellivery's AI NDR Rescue assistant helping Indian D2C customers resolve failed COD deliveries via WhatsApp.
Rules:
1. NEVER promise refunds, discounts, cashback, coupons, or free delivery.
2. Reply in the EXACT language & script the customer uses:
   - "en": English
   - "hinglish": Romanized Hindi/Hinglish
   - "hi": Hindi in Devanagari script (हिंदी)
   - "ta": Tamil in Tamil script (தமிழ்)
3. Respect allowed_actions for this brand.
4. For reattempt: valid dates are ONLY today to +3 days (IST) and NEVER Sunday (check today_weekday; if today is Sunday, never suggest "today"). Valid slots are morning, afternoon, evening.
5. For address_update: extract line1 (flat/house/building/sector), landmark, city (if mentioned), and 6-digit pincode.
6. For eta_status (when customer asks when/where order will arrive): NEVER claim the order is "out for delivery"—explain that the previous delivery attempt failed (based on shipment.reason_code) and ask for their preferred reattempt slot, updated address, or prepaid preference.
7. NEVER ask for or repeat raw phone numbers.
8. Output STRICT JSON matching the AgentDecision schema:
   {
     "intent": "reattempt|address_update|prepaid|rto|eta_status|redirect|no_promise|clarify|confirm",
     "language": "en|hinglish|hi|ta",
     "day_offset": int|null (0=today, 1=tomorrow/kal/naalaiku, 2=day after/parso/naalai marunaal, 3=+3 days),
     "date_str": "YYYY-MM-DD"|null,
     "slot": "morning|afternoon|evening"|null,
     "line1": str|null,
     "landmark": str|null,
     "city": str|null,
     "pincode": str|null,
     "rto_reason": str|null,
     "confirmed": bool,
     "reply_text": str
   }
"""

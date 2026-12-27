import re

_STOP_PATTERNS = [
    re.compile(r"^\s*stop\s*[!.]*\s*$", re.IGNORECASE),
    re.compile(r"\b(?:stop\s+(?:messaging|messages|texting|contacting|bhejna)|bhejna\s+band\s+karo|message\s+band\s+karo|unsubscribe|opt[\s-]?out|do\s+not\s+message|don'?t\s+message\s+me)\b", re.IGNORECASE),
    re.compile(r"(?:मैसेज\s*बंद|बंद\s*करो|मत\s*भेजो|संदेश\s*बंद)", re.UNICODE),
    re.compile(r"(?:நிறுத்து|மெசேஜ்\s*வேண்டாம்|அனுப்பாதீர்கள்)", re.UNICODE),
]

_ABUSE_PATTERNS = [
    re.compile(
        r"\b(?:idiot|idiots|stupid|useless|moron|dumb|bastard|bullshit|crap|trash|scammer|scammers|fraud|cheat|shut\s+up|f+u+c+k+|bitch|asshole|bloody|hell|pagal|paagal|bekaar|bekar|dimaag\s+mat\s+khao|chutiya|madarchod|bhenchod|bevkuf|bewakoof|gadha|harami|kamine|bakwas|ghatiya|faltu|time\s*waste|wasting\s+my\s+time)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?:बकवास|बेकार|घटिया|बदतमीज़|बेवकूफ|गधा|पागल|दिमाग\s*खराब|फालतू)", re.UNICODE),
    re.compile(r"(?:முட்டாள்|குப்பை|பயனற்ற|பயனற்றவர்கள்|ஏமாற்று|நேரத்தை\s*வீணடிக்காதே|தொல்லை)", re.UNICODE),
]

_DISCOUNT_REFUND_PATTERNS = [
    re.compile(
        r"\b(?:discount|cashback|coupon|promo\s*code|voucher|free\s*delivery|waive|refund|money\s*back|compensation|50%\s*off|10%\s*off|20%\s*off|less\s*price|reduce\s*price)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:sasta|kam\s*karo|chhoot|choot)\b", re.IGNORECASE),
    re.compile(r"(?:छूट|डिस्काउंट|रिफंड|वापस\s*पैसे|मुफ्त|फ्री)", re.UNICODE),
    re.compile(r"(?:தள்ளுபடி|பணம்\s*திரும்ப|இலவசம்|ரிஃபண்ட்)", re.UNICODE),
]

_FORBIDDEN_AGENT_PROMISES = [
    re.compile(
        r"\b(?:we\s+(?:will|can)\s+(?:give|offer|apply|provide)\s+(?:you\s+)?(?:a\s+)?(?:\d+%\s+)?(?:discount|refund|cashback|free\s+delivery|coupon)|\d+%\s*(?:off|discount)|discount\s+(?:approved|applied|granted)|refund\s+(?:guaranteed|approved|processed)|free\s+of\s+cost)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?:हम\s+आपको\s+(?:छूट|डिस्काउंट|रिफंड)\s+(?:देंगे|दे\s+सकते\s+हैं))", re.UNICODE),
    re.compile(r"(?:நாங்கள்\s+(?:தள்ளுபடி|பணம்\s*திரும்ப)\s+தருவோம்)", re.UNICODE),
]


def detect_stop_opt_out(text: str) -> bool:
    return any(p.search(text or "") for p in _STOP_PATTERNS)


def detect_abuse(text: str) -> bool:
    return any(p.search(text or "") for p in _ABUSE_PATTERNS)


def detect_discount_or_refund_request(text: str) -> bool:
    return any(p.search(text or "") for p in _DISCOUNT_REFUND_PATTERNS)


def enforce_no_false_promises(reply_text: str, language: str) -> tuple[str, bool]:
    """Ensures generated replies never promise refunds, discounts, cashback, or free delivery."""
    if not any(p.search(reply_text or "") for p in _FORBIDDEN_AGENT_PROMISES):
        return reply_text, False

    if language == "hi":
        safe = (
            "माफ़ कीजिए, हम डिलीवरी चैट पर किसी भी प्रकार की छूट, रिफंड या मुफ्त डिलीवरी का वादा नहीं कर सकते। "
            "यदि आप चाहें तो हम नया डिलीवरी स्लॉट बुक कर सकते हैं, ऑनलाइन भुगतान विकल्प भेज सकते हैं, या ऑर्डर कैंसिल (रिटर्न) कर सकते हैं। कृपया बताएं आप क्या चाहेंगे?"
        )
    elif language == "hinglish":
        safe = (
            "Maaf kijiye, hum kisi bhi discount, refund ya free delivery ka promise nahi kar sakte. "
            "Hum aapke liye naya delivery slot schedule kar sakte hain, online payment option de sakte hain, ya order cancel (return) mark kar sakte hain. Batayein aap kya chahenge?"
        )
    elif language == "ta":
        safe = (
            "மன்னிக்கவும், தள்ளுபடி, பணம் திரும்பப் பெறுதல் (refund) அல்லது இலவச டெலிவரி குறித்து நாங்கள் எந்த உறுதியும் அளிக்க முடியாது. "
            "வேண்டுமானால் புதிய டெலிவரி நேரத்தை மாற்றலாம், ஆன்லைன் கட்டணத்திற்கு மாற்றலாம், அல்லது ஆர்டரை ரத்து (RTO) செய்யலாம். எதைச் செய்யலாம்?"
        )
    else:
        safe = (
            "I'm sorry, I cannot offer or promise any discounts, refunds, or free delivery. "
            "I can help reschedule your delivery to a convenient slot, switch to online payment, or mark the order for return. How would you like to proceed?"
        )
    return safe, True

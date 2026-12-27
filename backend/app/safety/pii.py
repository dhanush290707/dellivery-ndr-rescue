import logging
import re
from typing import Any

# Matches Indian mobile numbers (+91 / 91 / 0 / raw 10-digit starting 6-9) and generic 10-digit phones
_PHONE_REGEX = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)|(?<!\d)\d{10}(?!\d)")
_EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
_PINCODE_REGEX = re.compile(r"(?<!\d)([1-9]\d{5})(?!\d)")
# Only matches concrete address segments in customer-supplied text (never matches static bot prompts like "house/flat number")
_CUSTOMER_STREET_REGEX = re.compile(
    r"\b(?:flat|house|h\.?\s*no\.?|plot|apt|apartment|tower|building|floor|sector|block|phase|gali|lane|road|street|marg|nagar|vihar|colony|enclave|society)\s+(?!number\b|no\b)[a-zA-Z0-9#/\-\s]{2,45}",
    re.IGNORECASE,
)


def _replace_entity(text: str, value: str | None, placeholder: str) -> str:
    if not text or not value:
        return text
    clean = value.strip()
    if len(clean) < 3:
        return text
    return re.sub(re.escape(clean), placeholder, text, flags=re.IGNORECASE)


def _mask_name(text: str, customer_name: str | None) -> str:
    if not text or not customer_name:
        return text
    clean = customer_name.strip()
    if len(clean) < 3:
        return text
    masked = re.sub(re.escape(clean), "[CUSTOMER_NAME]", text, flags=re.IGNORECASE)
    parts = [p.strip() for p in re.split(r"\s+", clean) if len(p.strip()) >= 3]
    if len(parts) > 1:
        for part in parts:
            masked = re.sub(rf"\b{re.escape(part)}\b", "[CUSTOMER_NAME]", masked, flags=re.IGNORECASE)
    return masked


def mask_pii_for_logs(
    text: str,
    customer_phone: str = "",
    customer_name: str = "",
    stored_address: str = "",
    stored_pincode: str = "",
    extra_entities: dict[str, str] | None = None,
    is_customer_text: bool = False,
) -> str:
    """
    Entity-aware PII masker for logs and LLM audit traces.
    - Never corrupts static bot instructions (e.g. "house/flat number").
    - Always masks known customer name, phone, email, stored/extracted addresses, landmarks, and pincodes.
    """
    if not text:
        return ""
    masked = text
    masked = _replace_entity(masked, customer_phone, "[PHONE_REDACTED]")
    masked = _replace_entity(masked, stored_address, "[ADDRESS_REDACTED]")
    masked = _replace_entity(masked, stored_pincode, "[PINCODE_REDACTED]")
    masked = _mask_name(masked, customer_name)

    if extra_entities:
        masked = _replace_entity(masked, extra_entities.get("line1"), "[ADDRESS_REDACTED]")
        masked = _replace_entity(masked, extra_entities.get("landmark"), "[LANDMARK_REDACTED]")
        masked = _replace_entity(masked, extra_entities.get("pincode"), "[PINCODE_REDACTED]")

    masked = _PHONE_REGEX.sub("[PHONE_REDACTED]", masked)
    masked = _EMAIL_REGEX.sub("[EMAIL_REDACTED]", masked)
    masked = _PINCODE_REGEX.sub("[PINCODE_REDACTED]", masked)

    if is_customer_text:
        masked = _CUSTOMER_STREET_REGEX.sub("[ADDRESS_REDACTED] ", masked)
        masked = re.sub(r"\s{2,}", " ", masked).strip()

    return masked


def mask_pii_for_llm_prompt(
    text: str,
    customer_phone: str = "",
    customer_name: str = "",
    stored_address: str = "",
    stored_pincode: str = "",
) -> str:
    """
    Masks personal identifiers (phone, email, stored address/pincode, customer name) before sending
    customer text to an external LLM while preserving newly supplied delivery details for extraction.
    """
    if not text:
        return ""
    masked = text
    masked = _replace_entity(masked, customer_phone, "[PHONE_REDACTED]")
    masked = _replace_entity(masked, stored_address, "[STORED_ADDRESS_REDACTED]")
    masked = _replace_entity(masked, stored_pincode, "[STORED_PINCODE_REDACTED]")
    masked = _mask_name(masked, customer_name)
    masked = _PHONE_REGEX.sub("[PHONE_REDACTED]", masked)
    masked = _EMAIL_REGEX.sub("[EMAIL_REDACTED]", masked)
    return masked


def sanitize_shipment_for_llm(shipment_data: dict[str, Any]) -> dict[str, Any]:
    """Builds a zero-PII shipment context dict for LLM prompts (never includes phone, name, or stored street address)."""
    return {
        "brand": shipment_data.get("brand", "Dellivery Partner"),
        "reason_code": shipment_data.get("reason_code", "CUSTOMER_NOT_REACHABLE"),
        "courier_remark": shipment_data.get("courier_remark", ""),
        "attempt_no": shipment_data.get("attempt_no", 1),
        "payment_mode": shipment_data.get("payment_mode", "COD"),
        "cod_amount": shipment_data.get("cod_amount", 0),
        "city": shipment_data.get("city", ""),
        "preferred_language": shipment_data.get("preferred_language"),
        "items": shipment_data.get("items", []),
        "customer_placeholder": "[CUSTOMER]",
    }


class PIIRedactingLogFilter(logging.Filter):
    """Logging filter that strips phones and emails from all emitted log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_pii_for_logs(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    mask_pii_for_logs(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: (mask_pii_for_logs(v) if isinstance(v, str) else v) for k, v in record.args.items()
                }
        return True

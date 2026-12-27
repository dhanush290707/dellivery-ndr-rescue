import re
from app.tms.client import TMSClient, TMSError

_PINCODE_FORMAT = re.compile(r"^[1-9]\d{5}$")


def extract_pincode_candidates(text: str) -> list[str]:
    """Extracts 4-to-7 digit numbers following pin/pincode hints or standalone 6-digit Indian pincodes."""
    candidates: list[str] = []
    for m in re.finditer(r"(?:pin\s*code|pincode|pin)\s*[:\-]?\s*(\d{4,7})", text, re.IGNORECASE):
        candidates.append(m.group(1))
    for m in re.finditer(r"(?<!\d)([1-9]\d{5})(?!\d)", text):
        if m.group(1) not in candidates:
            candidates.append(m.group(1))
    return candidates


async def validate_and_check_pincode(
    tms_client: TMSClient,
    api_key: str,
    pincode: str,
) -> tuple[bool, str]:
    """
    Validates 6-digit Indian pincode format and checks live TMS serviceability
    via GET /v1/pincodes/{pincode}.
    """
    clean = (pincode or "").strip()
    if not _PINCODE_FORMAT.match(clean):
        return False, "invalid_format"

    try:
        res = await tms_client.check_pincode(api_key=api_key, pincode=clean)
    except TMSError:
        return False, "tms_check_failed"

    if not res.get("valid", False):
        return False, "invalid_format"
    if not res.get("serviceable", False):
        return False, "unserviceable"
    return True, "ok"

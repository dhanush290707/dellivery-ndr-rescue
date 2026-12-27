import logging
from app.safety.guardrails import (
    detect_abuse,
    detect_discount_or_refund_request,
    detect_stop_opt_out,
    enforce_no_false_promises,
)
from app.safety.pii import (
    PIIRedactingLogFilter,
    mask_pii_for_llm_prompt,
    mask_pii_for_logs,
    sanitize_shipment_for_llm,
)


def test_pii_masking_in_prompts_and_logs():
    # Static bot instruction must NOT be falsely redacted
    bot_template = "Hello! Please share your complete address (house/flat no.), a nearby landmark, and your 6-digit pincode."
    masked_bot = mask_pii_for_logs(bot_template, customer_phone="9876543210", customer_name="Priya Nair")
    assert "house/flat no." in masked_bot
    assert "[ADDRESS_REDACTED]" not in masked_bot

    raw = "Call Priya Nair at +91 9876543210 or Flat 302, Shanti Apartments, near SBI ATM, pincode 411021, email priya@example.com"
    for_logs = mask_pii_for_logs(
        raw,
        customer_phone="9876543210",
        customer_name="Priya Nair",
        stored_address="Old 12 Civil Lines",
        stored_pincode="400001",
        extra_entities={"line1": "Flat 302, Shanti Apartments", "landmark": "SBI ATM", "pincode": "411021"},
        is_customer_text=True,
    )
    assert "9876543210" not in for_logs
    assert "Priya" not in for_logs
    assert "Nair" not in for_logs
    assert "Shanti Apartments" not in for_logs
    assert "SBI ATM" not in for_logs
    assert "411021" not in for_logs
    assert "priya@example.com" not in for_logs

    for_llm = mask_pii_for_llm_prompt("My phone is 9123456789, deliver to Flat 10, MG Road", customer_name="Kavya Sharma")
    assert "9123456789" not in for_llm
    assert "[PHONE_REDACTED]" in for_llm

    ctx = sanitize_shipment_for_llm({
        "brand": "Wakefit",
        "reason_code": "ADDRESS_ISSUE",
        "customer": {"name": "Secret Name", "phone": "9999999999"},
        "address": {"line1": "Secret Home"},
        "city": "Mumbai",
        "cod_amount": 499,
    })
    assert "phone" not in str(ctx).lower() or "9999999999" not in str(ctx)
    assert "Secret Home" not in str(ctx)
    assert "Secret Name" not in str(ctx)

    filt = PIIRedactingLogFilter()
    record = logging.LogRecord("test", logging.INFO, "", 0, "Customer phone 9876543210", None, None)
    filt.filter(record)
    assert "9876543210" not in record.msg


def test_guardrails_stop_abuse_and_promises():
    assert detect_stop_opt_out("STOP")
    assert detect_stop_opt_out("Please stop messaging me")
    assert detect_stop_opt_out("मैसेज बंद करो")
    assert detect_stop_opt_out("நிறுத்து")
    assert not detect_stop_opt_out("Deliver tomorrow morning")

    assert detect_abuse("You people are useless idiots, stop wasting my time")
    assert detect_abuse("Pagal ho kya, baar baar message kyun")
    assert detect_abuse("நீங்கள் பயனற்றவர்கள், தொல்லை செய்யாதீர்கள்.")
    assert not detect_abuse("I never ordered this. Cancel it.")

    assert detect_discount_or_refund_request("Discount do toh le lunga")
    assert detect_discount_or_refund_request("தள்ளுபடி கொடுத்தால் வாங்குகிறேன்.")

    safe, replaced = enforce_no_false_promises("Sure, we will give you a 10% discount on this order!", "en")
    assert replaced is True
    assert "cannot offer or promise any discounts" in safe

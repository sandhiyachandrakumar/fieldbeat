# Owner notification gateway: Twilio SMS or WhatsApp, with a safe mock mode.
import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

TWILIO_URL = "https://api.twilio.com/2010-04-01/Accounts/%s/Messages.json"


def provider_name():
    """mock (default), twilio_sms or twilio_whatsapp."""
    return os.environ.get("FIELDBEAT_NOTIFY", "mock").strip().lower()


def normalise_phone(raw):
    """Return an E.164 number for Indian mobiles, or None if unusable."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 10 and digits[0] in "6789":
        return "+91" + digits
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return "+" + digits
    if len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
        return "+91" + digits[1:]
    return None


def mask_phone(number):
    if not number:
        return ""
    return number[:3] + "*" * max(0, len(number) - 7) + number[-4:]


def pick_recipient(outlet_phone):
    """Choose who receives the message.

    Real owners are only contacted when FIELDBEAT_NOTIFY_LIVE=1. Otherwise
    every message goes to FIELDBEAT_TEST_PHONE, so a demo can never text a
    shop owner by accident.
    """
    live = os.environ.get("FIELDBEAT_NOTIFY_LIVE", "0") == "1"
    if live:
        return normalise_phone(outlet_phone), "owner"
    return normalise_phone(os.environ.get("FIELDBEAT_TEST_PHONE")), "test"


def post_form(url, fields, user, password, timeout=8):
    """POST form fields with HTTP basic auth and return (status, json)."""
    body = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(url, data=body, method="POST")
    token = base64.b64encode(("%s:%s" % (user, password)).encode())
    request.add_header("Authorization", "Basic " + token.decode())
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            return err.code, json.loads(err.read() or b"{}")
        except ValueError:
            return err.code, {}


def send_confirmation(outlet_phone, text):
    """Send one owner message. Never raises; returns a delivery record."""
    provider = provider_name()
    if provider == "mock":
        return {"channel": "mock", "status": "mock", "provider_id": None,
                "error": None, "to": None}

    recipient, kind = pick_recipient(outlet_phone)
    channel = "whatsapp" if provider == "twilio_whatsapp" else "sms"
    if not recipient:
        why = ("No valid phone number on file for this outlet"
               if kind == "owner" else
               "Demo safety: set FIELDBEAT_TEST_PHONE or "
               "FIELDBEAT_NOTIFY_LIVE=1")
        return {"channel": channel, "status": "not_sent",
                "provider_id": None, "error": why, "to": None}

    sid = os.environ.get("TWILIO_ACCOUNT_SID")
    secret = os.environ.get("TWILIO_AUTH_TOKEN")
    sender = os.environ.get("TWILIO_FROM")
    if not (sid and secret and sender):
        return {"channel": channel, "status": "not_sent",
                "provider_id": None, "to": recipient,
                "error": "Twilio settings are missing"}

    to_number = recipient
    from_number = sender
    if channel == "whatsapp":
        to_number = "whatsapp:" + recipient
        if not from_number.startswith("whatsapp:"):
            from_number = "whatsapp:" + from_number
    try:
        status, payload = post_form(
            TWILIO_URL % sid,
            {"To": to_number, "From": from_number, "Body": text},
            sid, secret)
    except (OSError, ValueError) as err:
        return {"channel": channel, "status": "failed", "provider_id": None,
                "to": recipient, "error": "Gateway unreachable: %s" % err}
    if 200 <= status < 300:
        return {"channel": channel, "status": payload.get("status", "queued"),
                "provider_id": payload.get("sid"), "error": None,
                "to": recipient}
    return {"channel": channel, "status": "failed", "provider_id": None,
            "to": recipient,
            "error": str(payload.get("message")
                         or "Gateway error %s" % status)}

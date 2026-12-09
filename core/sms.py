"""SMS gateway. Default backend logs messages only; set SMS_BACKEND=africastalking to send for real."""
import json
import logging
import re
import urllib.parse
import urllib.request

from django.conf import settings

from .models import SmsMessage

log = logging.getLogger(__name__)


def normalise_msisdn(phone):
    """Turn 07xx / 01xx / +2547xx into 2547xx / 2541xx. Returns '' if it is not a Kenyan mobile number."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("0") and len(digits) == 10:
        digits = "254" + digits[1:]
    elif len(digits) == 9 and digits[0] in "17":
        digits = "254" + digits
    return digits if re.fullmatch(r"254[17]\d{8}", digits) else ""


def send_sms(to, body, purpose=""):
    msisdn = normalise_msisdn(to)
    msg = SmsMessage.objects.create(to=msisdn or to, body=body, purpose=purpose)
    if not msisdn:
        msg.status, msg.error = "failed", "Invalid phone number"
        msg.save(update_fields=["status", "error"])
        return msg
    try:
        if settings.SMS_BACKEND == "africastalking":
            ref = _send_africastalking(msisdn, body)
            msg.provider_ref = ref
        else:
            log.info("SMS (console) to %s: %s", msisdn, body)
        msg.status = "sent"
    except Exception as exc:  # network or provider error: keep the record for retry
        msg.status, msg.error = "failed", str(exc)[:500]
        log.warning("SMS to %s failed: %s", msisdn, exc)
    msg.save(update_fields=["status", "error", "provider_ref"])
    return msg


def _send_africastalking(msisdn, body):
    host = "api.sandbox.africastalking.com" if settings.AT_USERNAME == "sandbox" else "api.africastalking.com"
    data = {"username": settings.AT_USERNAME, "to": "+" + msisdn, "message": body}
    if settings.AT_SENDER_ID:
        data["from"] = settings.AT_SENDER_ID
    req = urllib.request.Request(
        f"https://{host}/version1/messaging", data=urllib.parse.urlencode(data).encode(),
        headers={"apiKey": settings.AT_API_KEY, "Accept": "application/json",
                 "Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode())
    recipients = payload.get("SMSMessageData", {}).get("Recipients", [])
    if not recipients or recipients[0].get("status") not in ("Success", "Sent"):
        raise RuntimeError(f"Provider rejected message: {payload}")
    return recipients[0].get("messageId", "")


def notify_guardians(student, body, purpose=""):
    """SMS every guardian of a student who has opted in to SMS, and add an in-app notification for portal users."""
    from .models import Notification
    sent = []
    for g in student.guardians.all():
        if g.receives_sms and g.phone:
            sent.append(send_sms(g.phone, body, purpose))
        if g.user_id:
            Notification.objects.create(user_id=g.user_id, title=purpose.replace("_", " ").title() or "Notice",
                                        body=body)
    return sent

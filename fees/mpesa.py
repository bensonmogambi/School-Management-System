"""Safaricom Daraja client: OAuth, C2B URL registration and STK push (Lipa na M-Pesa Online)."""
import base64
import json
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from core.sms import normalise_msisdn


def _base():
    return "https://api.safaricom.co.ke" if settings.MPESA_ENV == "production" else "https://sandbox.safaricom.co.ke"


def configured():
    return all([settings.MPESA_SHORTCODE, settings.MPESA_CONSUMER_KEY, settings.MPESA_CONSUMER_SECRET])


def _token():
    cred = base64.b64encode(f"{settings.MPESA_CONSUMER_KEY}:{settings.MPESA_CONSUMER_SECRET}".encode()).decode()
    req = urllib.request.Request(f"{_base()}/oauth/v1/generate?grant_type=client_credentials",
                                 headers={"Authorization": f"Basic {cred}"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())["access_token"]


def _post(path, body):
    req = urllib.request.Request(f"{_base()}{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {_token()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def callback_url(name):
    url = f"{settings.MPESA_CALLBACK_BASE_URL.rstrip('/')}/fees/mpesa/{name}/"
    if settings.MPESA_CALLBACK_TOKEN:
        url += f"?token={settings.MPESA_CALLBACK_TOKEN}"
    return url


def register_c2b_urls():
    return _post("/mpesa/c2b/v2/registerurl", {
        "ShortCode": settings.MPESA_SHORTCODE, "ResponseType": "Completed",
        "ConfirmationURL": callback_url("confirmation"), "ValidationURL": callback_url("validation"),
    })


def stk_push(student, phone, amount, purpose="FEES"):
    """Send a payment prompt to the parent's phone. Returns the StkPushRequest record."""
    from .models import StkPushRequest
    msisdn = normalise_msisdn(phone)
    if not msisdn:
        raise ValueError("Enter a valid Safaricom number, e.g. 0712 345 678.")
    amount = int(Decimal(amount))
    if amount < 1:
        raise ValueError("Amount must be at least KES 1.")
    ts = timezone.localtime().strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(f"{settings.MPESA_SHORTCODE}{settings.MPESA_PASSKEY}{ts}".encode()).decode()
    resp = _post("/mpesa/stkpush/v1/processrequest", {
        "BusinessShortCode": settings.MPESA_SHORTCODE, "Password": password, "Timestamp": ts,
        "TransactionType": "CustomerPayBillOnline", "Amount": amount, "PartyA": msisdn,
        "PartyB": settings.MPESA_SHORTCODE, "PhoneNumber": msisdn, "CallBackURL": callback_url("stk"),
        "AccountReference": (("LUNCH" if purpose == "LUNCH" else "") + student.admission_no.replace("/", ""))[:12],
        "TransactionDesc": "Lunch top-up" if purpose == "LUNCH" else "School fees",
    })
    return StkPushRequest.objects.create(student=student, phone=msisdn, amount=amount,
                                         checkout_request_id=resp.get("CheckoutRequestID", ""), purpose=purpose,
                                         status="sent" if resp.get("ResponseCode") == "0" else "failed", result=resp)


def handle_stk_callback(payload):
    from .models import MpesaTransaction, StkPushRequest
    from .services import match_mpesa
    cb = payload.get("Body", {}).get("stkCallback", {})
    req = StkPushRequest.objects.filter(checkout_request_id=cb.get("CheckoutRequestID", "")).first()
    if not req:
        return None
    req.result = payload
    if cb.get("ResultCode") != 0:
        req.status = "cancelled" if cb.get("ResultCode") == 1032 else "failed"
        req.save(update_fields=["status", "result"])
        return None
    meta = {i.get("Name"): i.get("Value") for i in cb.get("CallbackMetadata", {}).get("Item", [])}
    receipt = str(meta.get("MpesaReceiptNumber", ""))
    req.status = "paid"
    req.save(update_fields=["status", "result"])
    txn, _ = MpesaTransaction.objects.get_or_create(trans_id=receipt, defaults={
        "amount": Decimal(str(meta.get("Amount", req.amount))), "bill_ref": ("LUNCH " if req.purpose == "LUNCH" else "") + req.student.admission_no,
        "msisdn": str(meta.get("PhoneNumber", req.phone)), "trans_time": timezone.now(), "raw": payload,
        "student": req.student,
    })
    match_mpesa(txn)
    return txn

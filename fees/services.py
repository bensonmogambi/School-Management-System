"""Fees: invoicing (with scholarship waivers and transport), payments, M-Pesa matching, balances and arrears."""
import datetime
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from core.sms import notify_guardians
from finance import posting
from students.models import Student

from .models import FeeItem, FeeStructure, Invoice, InvoiceLine, MpesaTransaction, Payment

ZERO = Decimal("0")


def _money(x):
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def next_number(model, field, prefix):
    year = timezone.localdate().year
    stem = f"{prefix}{year}-"
    last = model.objects.filter(**{f"{field}__startswith": stem}).order_by(f"-{field}").values_list(field, flat=True).first()
    n = int(last.split("-")[-1]) + 1 if last else 1
    return f"{stem}{n:05d}"


def structures_for(student, term):
    return FeeStructure.objects.filter(
        Q(grade=student.grade) | Q(grade__isnull=True), institution=student.institution, term=term,
        residence__in=["ALL", student.residence],
    ).prefetch_related("lines__item")


@transaction.atomic
def build_invoice(student, term):
    """Create and post the term invoice for one student. Returns None if one already exists or nothing is billable."""
    if Invoice.objects.filter(student=student, term=term).exists():
        return None
    structures = list(structures_for(student, term))
    charges = []  # (item, description, amount, route)
    for s in structures:
        for line in s.lines.all():
            charges.append((line.item, line.item.name, line.amount, None))
    ride = student.transport.filter(active=True).select_related("route", "stop").first()
    if ride:
        item, _ = FeeItem.objects.get_or_create(name="Transport", defaults={"category": FeeItem.Category.TRANSPORT})
        charges.append((item, f"Transport — {ride.route.name} ({ride.get_service_display()})", ride.term_fee, ride.route))
    if not charges:
        return None
    due = min((s.due_date for s in structures), default=term.opens)
    inv = Invoice.objects.create(number=next_number(Invoice, "number", "INV"), student=student, term=term, due_on=due)
    for item, desc, amount, route in charges:
        InvoiceLine.objects.create(invoice=inv, item=item, description=desc, amount=amount, route=route)
    # Scholarship waivers, recorded against the sponsor, one line per covered charge.
    for sch in student.scholarships.select_related("type", "sponsor", "start_term__year", "end_term__year"):
        if not sch.applies_to(term):
            continue
        cats = sch.type.covered_categories()
        pct = sch.effective_percent / Decimal("100")
        for item, desc, amount, route in charges:
            if item.category in cats and amount > 0:
                InvoiceLine.objects.create(
                    invoice=inv, item=item, scholarship=sch, route=route, amount=-_money(amount * pct),
                    description=f"{sch.type.name} waiver ({sch.sponsor.name}) — {desc}",
                )
    posting.post_invoice(inv)
    return inv


def generate_invoices(term, institution=None):
    qs = Student.objects.filter(status=Student.Status.ACTIVE)
    if institution:
        qs = qs.filter(institution=institution)
    created = [inv for s in qs.select_related("stream__grade", "institution") if (inv := build_invoice(s, term))]
    return created


def student_balance(student):
    billed = InvoiceLine.objects.filter(invoice__student=student).aggregate(t=Sum("amount"))["t"] or ZERO
    paid = Payment.objects.filter(student=student).aggregate(t=Sum("amount"))["t"] or ZERO
    return billed - paid


def statement(student):
    """Chronological statement lines with a running balance."""
    rows = []
    for inv in student.invoices.prefetch_related("lines").order_by("issued_on"):
        for l in inv.lines.all():
            rows.append({"date": inv.issued_on, "ref": inv.number, "desc": l.description or l.item.name,
                         "debit": l.amount if l.amount > 0 else ZERO, "credit": -l.amount if l.amount < 0 else ZERO})
    for p in student.payments.order_by("date"):
        rows.append({"date": p.date, "ref": p.receipt_no, "desc": f"Payment — {p.get_method_display()} {p.reference}",
                     "debit": ZERO, "credit": p.amount})
    rows.sort(key=lambda r: (r["date"], r["debit"] == 0))
    bal = ZERO
    for r in rows:
        bal += r["debit"] - r["credit"]
        r["balance"] = bal
    return rows


@transaction.atomic
def record_payment(student, amount, method, reference, date=None, payer="", received_by=None, notify=True):
    pay = Payment.objects.create(
        receipt_no=next_number(Payment, "receipt_no", "RCT"), student=student, amount=amount, method=method,
        reference=reference, payer=payer, received_by=received_by, date=date or timezone.localdate(),
    )
    if notify:
        bal = student_balance(student)
        transaction.on_commit(lambda: notify_guardians(
            student, f"Received KES {amount:,.0f} for {student.first_name} ({student.admission_no}), receipt {pay.receipt_no}. "
                     f"Balance: KES {bal:,.0f}.", purpose="fee_receipt"))
    return pay


def normalise_ref(ref):
    return re.sub(r"[\s\-/]", "", (ref or "")).upper()


def find_student_by_ref(ref):
    target = normalise_ref(ref)
    if not target:
        return None
    for s in Student.objects.only("id", "admission_no"):
        if normalise_ref(s.admission_no) == target:
            return s
    return None


def is_lunch_ref(ref):
    return normalise_ref(ref).startswith("LUNCH")


def match_mpesa(txn):
    """Match a Paybill payment to a student by the account number the parent typed. Idempotent.
    An account starting with LUNCH (e.g. "LUNCH GHS/2003") tops up the lunch account instead of paying fees."""
    if txn.payment_id or txn.lunch_topup_id:
        return txn.payment or txn.lunch_topup
    lunch = is_lunch_ref(txn.bill_ref)
    ref = normalise_ref(txn.bill_ref)[5:] if lunch else txn.bill_ref
    student = txn.student or find_student_by_ref(ref)
    if not student:
        return None
    if lunch:
        from .lunch import topup
        from .models import LunchTransaction
        try:
            with transaction.atomic():
                t = topup(student, txn.amount, Payment.Method.MPESA, txn.trans_id,
                          date=(txn.trans_time or timezone.now()).date())
                txn.student, txn.lunch_topup = student, t
                txn.save(update_fields=["student", "lunch_topup"])
        except IntegrityError:
            return LunchTransaction.objects.filter(reference=txn.trans_id).first()
        return t
    try:
        with transaction.atomic():
            pay = record_payment(student, txn.amount, Payment.Method.MPESA, txn.trans_id,
                                 date=(txn.trans_time or timezone.now()).date(), payer=txn.payer_name)
            txn.student, txn.payment = student, pay
            txn.save(update_fields=["student", "payment"])
    except IntegrityError:  # the same M-Pesa code was already receipted
        return Payment.objects.filter(reference=txn.trans_id).first()
    return pay


def save_mpesa_confirmation(payload):
    """Store a Daraja C2B confirmation and try to match it."""
    trans_id = payload.get("TransID", "").strip()
    if not trans_id:
        raise ValueError("Missing TransID")
    tt = None
    raw_time = str(payload.get("TransTime", ""))
    if re.fullmatch(r"\d{14}", raw_time):
        tt = timezone.make_aware(datetime.datetime.strptime(raw_time, "%Y%m%d%H%M%S"))
    name = " ".join(p for p in [payload.get("FirstName"), payload.get("MiddleName"), payload.get("LastName")] if p)
    txn, created = MpesaTransaction.objects.get_or_create(trans_id=trans_id, defaults={
        "amount": Decimal(str(payload.get("TransAmount", "0"))), "bill_ref": payload.get("BillRefNumber", "")[:40],
        "msisdn": str(payload.get("MSISDN", ""))[:20], "payer_name": name[:120], "trans_time": tt, "raw": payload,
    })
    match_mpesa(txn)
    return txn


AGING_BUCKETS = [("Current", 0), ("1–30 days", 30), ("31–60 days", 60), ("61–90 days", 90), ("Over 90 days", None)]


def aging_report(as_of=None, institution=None):
    """Arrears aging: payments are applied to the oldest invoices first; what remains is aged by due date."""
    as_of = as_of or timezone.localdate()
    students = Student.objects.filter(invoices__isnull=False).distinct().select_related("stream__grade", "institution")
    if institution:
        students = students.filter(institution=institution)
    rows, totals = [], defaultdict(lambda: ZERO)
    for s in students:
        paid = Payment.objects.filter(student=s, date__lte=as_of).aggregate(t=Sum("amount"))["t"] or ZERO
        buckets = defaultdict(lambda: ZERO)
        for inv in s.invoices.filter(issued_on__lte=as_of).order_by("due_on"):
            due = inv.total
            applied = min(paid, due)
            paid -= applied
            outstanding = due - applied
            if outstanding <= 0:
                continue
            days = (as_of - inv.due_on).days
            label = "Current"
            if days > 0:
                for name, limit in AGING_BUCKETS[1:]:
                    if limit is None or days <= limit:
                        label = name
                        break
            buckets[label] += outstanding
        total = sum(buckets.values(), ZERO) - paid  # leftover credit reduces the total
        if total <= 0:
            continue
        rows.append({"student": s, "buckets": [buckets[b[0]] for b in AGING_BUCKETS], "total": total})
        for b in AGING_BUCKETS:
            totals[b[0]] += buckets[b[0]]
        totals["total"] += total
    rows.sort(key=lambda r: -r["total"])
    return {"rows": rows, "labels": [b[0] for b in AGING_BUCKETS], "totals": [totals[b[0]] for b in AGING_BUCKETS],
            "grand_total": totals["total"], "as_of": as_of}


def send_balance_sms(students, min_balance=Decimal("1")):
    sent = 0
    from django.conf import settings
    for s in students:
        bal = student_balance(s)
        if bal >= min_balance:
            msgs = notify_guardians(
                s, f"Dear parent, {s.first_name}'s ({s.admission_no}) fee balance is KES {bal:,.0f}. "
                   f"Pay via M-Pesa Paybill {settings.MPESA_SHORTCODE or '—'}, account {s.admission_no}. {settings.SCHOOL_NAME}",
                purpose="fee_balance")
            sent += len(msgs)
    return sent

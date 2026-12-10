"""Figures for the Director, Principal, deputy and accountant dashboards."""
import datetime
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from attendance.services import present_today
from boarding.models import Exeat
from core.permissions import can_open
from fees.models import InvoiceLine, MpesaTransaction, Payment, Scholarship
from finance.models import SpendRequest
from hr.models import Staff, StaffAttendance, StaffDocument
from operations.models import StoreItem
from students.models import Student
from transport.models import Vehicle

from .models import Term

ZERO = Decimal("0")


def institution_cards(institutions):
    term = Term.current()
    today = timezone.localdate()
    att = {a["institution"].pk: a for a in present_today(institutions, today)}
    cards = []
    for inst in institutions:
        students = Student.objects.filter(institution=inst, status=Student.Status.ACTIVE)
        counts = students.aggregate(total=Count("id"), boarders=Count("id", filter=Q(residence="BOARDER")))
        billed = collected = ZERO
        if term:
            billed = InvoiceLine.objects.filter(invoice__term=term, invoice__student__institution=inst).aggregate(
                t=Sum("amount"))["t"] or ZERO
            collected = Payment.objects.filter(student__institution=inst, date__gte=term.opens, date__lte=term.closes).aggregate(
                t=Sum("amount"))["t"] or ZERO
        staff_total = Staff.objects.filter(institution=inst, active=True).count()
        staff_in = StaffAttendance.objects.filter(staff__institution=inst, date=today, clock_in__isnull=False).count()
        a = att.get(inst.pk, {})
        cards.append({
            "institution": inst, "students": counts["total"], "boarders": counts["boarders"],
            "day": counts["total"] - counts["boarders"], "present": a.get("present", 0), "absent": a.get("absent", 0),
            "unmarked": a.get("unmarked", 0), "attendance_rate": a.get("rate"), "billed": billed, "collected": collected,
            "collection_rate": float(collected * 100 / billed) if billed else None,
            "staff_total": staff_total, "staff_in": staff_in,
        })
    return cards


def alerts(user):
    today = timezone.localdate()
    soon = today + datetime.timedelta(days=30)
    out = []
    n = StaffDocument.objects.filter(expires_on__isnull=False, expires_on__lte=soon, staff__active=True).count()
    if n:
        out.append(("warn", f"{n} staff document(s) expired or expiring within 30 days", "/hr/documents/"))
    v = Vehicle.objects.filter(active=True).filter(Q(insurance_expiry__lte=soon) | Q(inspection_expiry__lte=soon)).count()
    if v:
        out.append(("warn", f"{v} vehicle(s) with insurance or inspection due within 30 days", "/admin/transport/vehicle/"))
    sd = [x for x in Vehicle.objects.filter(active=True) if x.service_due]
    if sd:
        out.append(("warn", f"{len(sd)} vehicle(s) due for service", "/admin/transport/vehicle/"))
    p = SpendRequest.objects.filter(status="PENDING").count()
    if p:
        out.append(("info", f"{p} spending request(s) awaiting approval", "/finance/approvals/"))
    s = Scholarship.objects.filter(status="REVIEW").count()
    if s:
        out.append(("warn", f"{s} scholarship(s) flagged for review", "/admin/fees/scholarship/?status__exact=REVIEW"))
    u = MpesaTransaction.objects.filter(payment__isnull=True, lunch_topup__isnull=True).count()
    if u:
        out.append(("bad", f"{u} M-Pesa payment(s) not matched to a student", "/admin/fees/mpesatransaction/?payment__isempty=1&lunch_topup__isempty=1"))
    o = [e for e in Exeat.objects.filter(status="OUT") if e.overdue]
    if o:
        out.append(("bad", f"{len(o)} student(s) overdue from exeat", "/admin/boarding/exeat/?status__exact=OUT"))
    low = [i for i in StoreItem.objects.all() if i.below_reorder]
    if low:
        out.append(("warn", f"{len(low)} store item(s) at or below reorder level", "/admin/operations/storeitem/"))
    nc = Student.objects.filter(status="ACTIVE", data_consent=False).count()
    if nc:
        out.append(("warn", f"{nc} active student(s) without recorded parental data consent", "/admin/students/student/?data_consent__exact=0"))
    # Show each person only the alerts they can act on.
    return [a for a in out if can_open(user, a[2])]

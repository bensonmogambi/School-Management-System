import csv
import json
import logging
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import Institution, Role, Term
from core.permissions import FINANCE, role_required, scope_by_institution, visible_institutions
from students.models import Student

from . import mpesa, scholarships, services
from .models import Invoice, InvoiceLine, MpesaTransaction, Payment, Scholarship

log = logging.getLogger(__name__)
FEES_VIEW = FINANCE + (Role.DEPUTY,)


@role_required(FEES_VIEW)
def fees_home(request):
    term = Term.current()
    insts = visible_institutions(request.user)
    rows = []
    for inst in insts:
        billed = InvoiceLine.objects.filter(invoice__term=term, invoice__student__institution=inst, amount__gt=0).aggregate(
            t=Sum("amount"))["t"] or Decimal("0") if term else Decimal("0")
        waived = -(InvoiceLine.objects.filter(invoice__term=term, invoice__student__institution=inst, amount__lt=0).aggregate(
            t=Sum("amount"))["t"] or Decimal("0")) if term else Decimal("0")
        collected = Payment.objects.filter(student__institution=inst, date__range=(term.opens, term.closes)).aggregate(
            t=Sum("amount"))["t"] or Decimal("0") if term else Decimal("0")
        rows.append({"inst": inst, "billed": billed, "waived": waived, "net": billed - waived, "collected": collected,
                     "rate": float(collected * 100 / (billed - waived)) if billed - waived else None})
    recent = scope_by_institution(Payment.objects.select_related("student"), request.user, "student__institution")[:15]
    unmatched = MpesaTransaction.objects.filter(payment__isnull=True, lunch_topup__isnull=True).count()
    return render(request, "fees/home.html", {"title": "Fees", "term": term, "rows": rows, "recent": recent,
                                              "unmatched": unmatched})


@role_required(FINANCE)
def payment_new(request):
    q = request.GET.get("q", "").strip()
    student = Student.objects.filter(pk=request.GET.get("student") or request.POST.get("student")).first()
    matches = []
    if q and not student:
        matches = Student.objects.filter(admission_no__icontains=q) | Student.objects.filter(last_name__icontains=q) | \
            Student.objects.filter(first_name__icontains=q)
        matches = matches.distinct()[:20]
    if request.method == "POST" and student:
        try:
            amount = Decimal(request.POST["amount"])
            if amount <= 0:
                raise InvalidOperation
        except (InvalidOperation, KeyError):
            messages.error(request, "Enter a valid amount.")
            return redirect(f"{request.path}?student={student.pk}")
        ref = request.POST.get("reference", "").strip().upper()
        if not ref:
            messages.error(request, "Enter the M-Pesa code, bank slip or cheque number.")
            return redirect(f"{request.path}?student={student.pk}")
        if Payment.objects.filter(reference=ref).exists():
            messages.error(request, f"Reference {ref} has already been receipted.")
            return redirect(f"{request.path}?student={student.pk}")
        pay = services.record_payment(student, amount, request.POST["method"], ref, date=request.POST.get("date") or None,
                                      payer=request.POST.get("payer", ""), received_by=request.user)
        messages.success(request, f"Receipt {pay.receipt_no} issued.")
        return redirect("receipt", pay.pk)
    balance = services.student_balance(student) if student else None
    return render(request, "fees/payment_new.html", {"title": "Record a payment", "q": q, "matches": matches,
                                                     "student": student, "balance": balance,
                                                     "methods": Payment.Method.choices, "today": timezone.localdate()})


@role_required(FEES_VIEW + (Role.PARENT,))
def receipt(request, pk):
    pay = get_object_or_404(Payment.objects.select_related("student__institution", "received_by"), pk=pk)
    _check_student_access(request.user, pay.student)
    return render(request, "fees/receipt.html", {"title": f"Receipt {pay.receipt_no}", "p": pay,
                                                 "balance": services.student_balance(pay.student)})


def _check_student_access(user, student):
    if user.role == Role.PARENT and not user.is_superuser:
        if not student.guardians.filter(user=user).exists():
            raise PermissionDenied
    elif not scope_by_institution(Student.objects.filter(pk=student.pk), user).exists():
        raise PermissionDenied


@role_required(FEES_VIEW + (Role.PARENT,))
def statement(request, student_id):
    s = get_object_or_404(Student, pk=student_id)
    _check_student_access(request.user, s)
    return render(request, "fees/statement.html", {"title": f"Fee statement: {s.full_name}", "s": s,
                                                   "rows": services.statement(s), "balance": services.student_balance(s)})


@role_required(FINANCE)
def generate_invoices(request):
    terms = Term.objects.select_related("year")[:6]
    if request.method == "POST":
        term = get_object_or_404(Term, pk=request.POST["term"])
        inst = Institution.objects.filter(pk=request.POST.get("institution")).first()
        created = services.generate_invoices(term, inst)
        waived = sum(i.waivers for i in created)
        messages.success(request, f"Created {len(created)} invoice(s) for {term}"
                                  f"{f' ({inst})' if inst else ''}. Scholarship waivers: KES {waived:,.0f}. "
                                  f"Students who already had an invoice were skipped.")
        return redirect("generate_invoices")
    return render(request, "fees/generate.html", {"title": "Generate term invoices", "terms": terms, "current": Term.current(),
                                                  "institutions": Institution.objects.all(),
                                                  "recent": Invoice.objects.select_related("student", "term")[:10]})


@role_required(FEES_VIEW)
def arrears(request):
    inst = visible_institutions(request.user).filter(pk=request.GET.get("institution")).first()
    if request.user.role == Role.DEPUTY and not inst:
        inst = request.user.institution
    report = services.aging_report(institution=inst)
    if request.GET.get("format") == "csv":
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="arrears-aging.csv"'
        w = csv.writer(resp)
        w.writerow(["Admission no", "Name", "Institution", "Class"] + report["labels"] + ["Total"])
        for r in report["rows"]:
            s = r["student"]
            w.writerow([s.admission_no, s.full_name, s.institution, s.stream or ""] + [f"{b:.2f}" for b in r["buckets"]] + [f"{r['total']:.2f}"])
        return resp
    return render(request, "fees/arrears.html", {"title": "Arrears aging", "r": report, "inst": inst,
                                                 "institutions": visible_institutions(request.user)})


@role_required(FINANCE)
@require_POST
def send_balance_sms(request):
    qs = Student.objects.filter(status="ACTIVE")
    if request.POST.get("institution"):
        qs = qs.filter(institution_id=request.POST["institution"])
    try:
        minimum = Decimal(request.POST.get("min_balance") or "1")
    except InvalidOperation:
        minimum = Decimal("1")
    n = services.send_balance_sms(qs, minimum)
    messages.success(request, f"Sent {n} fee balance SMS message(s) to parents with balances of KES {minimum:,.0f} or more.")
    return redirect("arrears")


@role_required(FEES_VIEW)
def scholarship_review(request):
    term = Term.current()
    if request.method == "POST" and request.user.role != Role.DEPUTY:
        flagged, ended = scholarships.review(term)
        messages.success(request, f"Review complete: {len(flagged)} flagged, {len(ended)} ended.")
        return redirect("scholarship_review")
    qs = scope_by_institution(Scholarship.objects.select_related("student", "type", "sponsor"), request.user,
                              "student__institution")
    waivers = InvoiceLine.objects.filter(invoice__term=term, scholarship__isnull=False).values(
        "scholarship__type__name", "scholarship__sponsor__name").annotate(t=Sum("amount")) if term else []
    return render(request, "fees/scholarships.html", {"title": "Scholarships", "term": term,
                                                      "flagged": qs.filter(status="REVIEW"), "active": qs.filter(status="ACTIVE"),
                                                      "waivers": waivers})


# ---- M-Pesa callbacks (called by Safaricom, not by users) -----------------------------------------------------

def _token_ok(request):
    expected = settings.MPESA_CALLBACK_TOKEN
    return not expected or request.GET.get("token") == expected


@csrf_exempt
@require_POST
def mpesa_validation(request):
    """Accept every payment; unmatched account numbers are queued for the bursar instead of being rejected."""
    if not _token_ok(request):
        return JsonResponse({"ResultCode": "C2B00016", "ResultDesc": "Rejected"}, status=403)
    return JsonResponse({"ResultCode": "0", "ResultDesc": "Accepted"})


@csrf_exempt
@require_POST
def mpesa_confirmation(request):
    if not _token_ok(request):
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Forbidden"}, status=403)
    try:
        payload = json.loads(request.body.decode())
        services.save_mpesa_confirmation(payload)
    except Exception:
        log.exception("M-Pesa confirmation failed")
        # Acknowledge anyway so Safaricom does not retry forever; the raw payload is in the logs.
    return JsonResponse({"ResultCode": 0, "ResultDesc": "Success"})


@csrf_exempt
@require_POST
def mpesa_stk_callback(request):
    if not _token_ok(request):
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Forbidden"}, status=403)
    try:
        mpesa.handle_stk_callback(json.loads(request.body.decode()))
    except Exception:
        log.exception("STK callback failed")
    return JsonResponse({"ResultCode": 0, "ResultDesc": "Success"})


# ---- Daily lunch ----------------------------------------------------------------------------------------------

LUNCH_ROLES = FINANCE + (Role.DEPUTY, Role.TEACHER)


@role_required(LUNCH_ROLES)
def lunch(request):
    import datetime
    from attendance.models import ClassAttendance
    from attendance.views import streams_for
    from students.models import Stream

    from . import lunch as L
    from .models import LunchAccount, LunchPrice

    date = request.POST.get("date") or request.GET.get("date")
    date = datetime.date.fromisoformat(date) if date else timezone.localdate()
    if request.user.role in (Role.TEACHER, Role.DEPUTY):
        streams = streams_for(request.user).distinct()
    else:
        streams = Stream.objects.select_related("grade__institution")
    stream = streams.filter(pk=request.POST.get("stream") or request.GET.get("stream")).first()
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "charge_all" and stream:
                n = L.charge_present(L.lunch_students(Student.objects.filter(stream=stream)), date, request.user)
                messages.success(request, f"Charged lunch for {n} student(s) marked present in {stream}.")
            else:
                s = get_object_or_404(L.lunch_students(Student.objects.filter(stream=stream)), pk=request.POST.get("student"))
                if action == "serve":
                    t = L.charge(s, date, request.user)
                    messages.success(request, f"{s.first_name}: lunch charged." if t else f"{s.first_name} was already charged.")
                elif action == "undo":
                    L.reverse(s, date, request.user)
                    messages.success(request, f"{s.first_name}: today's lunch reversed.")
                elif action == "cash":
                    amt = Decimal(request.POST.get("amount") or "0")
                    L.topup(s, amt, "CASH", request.POST.get("reference", ""), request.user, date)
                    messages.success(request, f"Cash KES {amt:,.0f} added to {s.first_name}'s lunch account.")
        except (InvalidOperation, ValueError) as e:
            messages.error(request, str(e) or "Enter a valid amount.")
        return redirect(f"{request.path}?stream={stream.pk if stream else ''}&date={date}")
    rows = []
    price = None
    if stream:
        price = LunchPrice.for_date(stream.grade.institution, date)
        kids = L.lunch_students(Student.objects.filter(stream=stream)).order_by("last_name")
        att = {a.student_id: a.status for a in ClassAttendance.objects.filter(date=date, student__in=kids)}
        for s in kids:
            acct = LunchAccount.objects.filter(student=s).first()
            tx = acct.transactions.filter(date=date) if acct else []
            charged = bool(acct) and tx.filter(kind="CHARGE").exists() and not tx.filter(kind="REFUND").exists()
            rows.append({"s": s, "att": att.get(s.pk), "balance": acct.balance if acct else Decimal("0"), "charged": charged})
    insts = visible_institutions(request.user)
    owing = [a for a in LunchAccount.objects.filter(student__institution__in=insts, student__status="ACTIVE")
             .select_related("student__stream") if a.balance < 0]
    return render(request, "fees/lunch.html", {
        "title": "Daily lunch", "date": date, "streams": streams, "stream": stream, "rows": rows, "price": price,
        "summary": L.day_summary(date, insts), "owing": sorted(owing, key=lambda a: a.balance)[:30]})

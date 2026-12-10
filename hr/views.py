import datetime
import json

import segno
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import Device, Institution, Role
from core.permissions import HR_ROLES, LEADERSHIP, role_required, user_has_role

from . import payroll
from .models import LeaveRequest, PayrollRun, Payslip, Staff, StaffAttendance, StaffDocument


def clock(staff, method, device=None, when=None):
    """First scan of the day clocks in; later scans update the clock-out time."""
    when = when or timezone.now()
    day = timezone.localtime(when).date()
    rec, created = StaffAttendance.objects.get_or_create(staff=staff, date=day, defaults={
        "clock_in": when, "method": method, "device": device})
    if created:
        return rec, "in"
    if rec.clock_in and (when - rec.clock_in).total_seconds() < 120:
        return rec, "duplicate"  # double tap
    rec.clock_out = when
    rec.save(update_fields=["clock_out"])
    return rec, "out"


@role_required(HR_ROLES + LEADERSHIP)
def staff_present(request):
    date = request.GET.get("date")
    date = datetime.date.fromisoformat(date) if date else timezone.localdate()
    staff = Staff.objects.filter(active=True).select_related("institution")
    if request.user.role == Role.DEPUTY and request.user.institution_id:
        staff = staff.filter(institution=request.user.institution)
    att = {a.staff_id: a for a in StaffAttendance.objects.filter(date=date)}
    leave = set(LeaveRequest.objects.filter(status="APPROVED", start__lte=date, end__gte=date).values_list("staff_id", flat=True))
    groups = {}
    for s in staff:
        key = (s.institution.name if s.institution else "School-wide", s.get_category_display())
        g = groups.setdefault(key, {"present": [], "absent": [], "leave": []})
        if s.pk in att:
            g["present"].append((s, att[s.pk]))
        elif s.pk in leave:
            g["leave"].append(s)
        else:
            g["absent"].append(s)
    rows = [{"institution": k[0], "category": k[1], **v} for k, v in sorted(groups.items())]
    totals = {"present": sum(len(r["present"]) for r in rows), "absent": sum(len(r["absent"]) for r in rows),
              "leave": sum(len(r["leave"]) for r in rows)}
    return render(request, "hr/staff_present.html", {"title": "Staff present today", "rows": rows, "date": date, "totals": totals})


@role_required(HR_ROLES + (Role.GATE,))
def clock_kiosk(request):
    result = None
    if request.method == "POST":
        staff = None
        method = "PIN"
        if request.POST.get("qr"):
            staff = Staff.objects.filter(qr_token=request.POST["qr"].strip(), active=True).first()
            method = "QR"
        else:
            cand = Staff.objects.filter(staff_no__iexact=request.POST.get("staff_no", "").strip(), active=True).first()
            if cand and cand.clock_pin and check_password(request.POST.get("pin", ""), cand.clock_pin):
                staff = cand
        if not staff:
            messages.error(request, "Not recognised. Check the staff number and PIN, or scan the badge again.")
        else:
            rec, what = clock(staff, method)
            t = timezone.localtime(rec.clock_out if what == "out" else rec.clock_in)
            result = {"staff": staff, "what": what, "time": t}
    return render(request, "hr/kiosk.html", {"title": "Staff clock-in", "result": result})


@csrf_exempt
@require_POST
def biometric_punch(request):
    """For biometric clocks: POST JSON {"biometric_id": "123", "timestamp": "2026-12-08T07:31:00+03:00"}
    with header X-Device-Token. Batches are accepted as {"punches": [...]}."""
    device = Device.objects.filter(token=request.headers.get("X-Device-Token", ""), kind="biometric", active=True).first()
    if not device:
        return JsonResponse({"error": "unknown device"}, status=403)
    try:
        body = json.loads(request.body.decode())
    except ValueError:
        return JsonResponse({"error": "invalid JSON"}, status=400)
    punches = body.get("punches", [body])
    results = []
    for p in punches:
        staff = Staff.objects.filter(biometric_id=str(p.get("biometric_id", "")), active=True).first()
        if not staff:
            results.append({"biometric_id": p.get("biometric_id"), "status": "unknown"})
            continue
        when = None
        if p.get("timestamp"):
            try:
                when = datetime.datetime.fromisoformat(p["timestamp"])
                if timezone.is_naive(when):
                    when = timezone.make_aware(when)
            except ValueError:
                when = None
        _, what = clock(staff, "BIOMETRIC", device, when)
        results.append({"biometric_id": p.get("biometric_id"), "status": what})
    return JsonResponse({"results": results})


@role_required(HR_ROLES)
def badge(request, pk):
    staff = get_object_or_404(Staff, pk=pk)
    svg = segno.make(staff.qr_token, error="m").svg_inline(scale=6)
    return render(request, "hr/badge.html", {"title": f"Badge: {staff.full_name}", "staff": staff, "svg": svg})


@role_required(HR_ROLES + (Role.BURSAR,))
def payroll_run(request, pk):
    run = get_object_or_404(PayrollRun, pk=pk)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "generate" and user_has_role(request.user, HR_ROLES):
                n = payroll.generate(run)
                messages.success(request, f"Generated {n} payslip(s). TSC-paid teachers are excluded.")
            elif action == "post" and user_has_role(request.user, (Role.DIRECTOR, Role.PRINCIPAL, Role.BURSAR)):
                payroll.approve_and_post(run, request.user)
                messages.success(request, "Payroll approved and posted to the ledger.")
            else:
                raise PermissionDenied
        except ValueError as e:
            messages.error(request, str(e))
        return redirect("payroll_run", pk)
    slips = run.payslips.select_related("staff")
    totals = slips.aggregate(**{f: Sum(f) for f in ["gross", "nssf", "shif", "housing_levy", "paye", "other_deductions", "net",
                                                     "employer_nssf", "employer_housing_levy"]})
    return render(request, "hr/payroll.html", {
        "title": str(run), "run": run, "slips": slips, "totals": totals,
        "can_generate": user_has_role(request.user, HR_ROLES),
        "can_post": user_has_role(request.user, (Role.DIRECTOR, Role.PRINCIPAL, Role.BURSAR))})


@login_required
def payslip(request, pk):
    slip = get_object_or_404(Payslip.objects.select_related("staff", "run"), pk=pk)
    own = slip.staff.user_id == request.user.pk
    if not (own or user_has_role(request.user, HR_ROLES + (Role.BURSAR,))):
        raise PermissionDenied
    return render(request, "hr/payslip.html", {"title": f"Payslip {slip.run}", "p": slip})


@login_required
def my_payslips(request):
    staff = getattr(request.user, "staff", None)
    slips = staff.payslips.select_related("run").order_by("-run__year", "-run__month") if staff else []
    return render(request, "hr/my_payslips.html", {"title": "My payslips", "slips": slips})


@role_required(HR_ROLES + (Role.TRANSPORT,))
def expiring_documents(request):
    days = int(request.GET.get("days", 60))
    limit = timezone.localdate() + datetime.timedelta(days=days)
    docs = StaffDocument.objects.filter(expires_on__isnull=False, expires_on__lte=limit, staff__active=True).select_related("staff")
    if request.user.role == Role.TRANSPORT:
        docs = docs.filter(doc_type__in=["LICENCE", "PSV"])
    missing = []
    for s in Staff.objects.filter(active=True):
        have = set(s.documents.values_list("doc_type", flat=True))
        need = {"GOOD_CONDUCT"}
        if s.category == Staff.Category.TEACHER:
            need.add("TSC")
        if s.job_title == "driver":
            need |= {"LICENCE", "PSV"}
        if s.job_title == "cook":
            need.add("MEDICAL")
        if need - have:
            missing.append((s, sorted(dict(StaffDocument.TYPES)[d] for d in need - have)))
    return render(request, "hr/expiring.html", {"title": "Staff documents: expiring and missing", "docs": docs, "days": days,
                                                "missing": missing, "today": timezone.localdate()})

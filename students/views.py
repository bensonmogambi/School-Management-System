import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.audit import log_sensitive_view
from core.models import AuditLog, Role
from core.permissions import (DISCIPLINE, LEADERSHIP, role_required, scope_by_institution, staff_required,
                              user_has_role)

from .forms import AdmitStudentForm
from .models import Guardian, LeavingCertificate, Student


def _student_for(user, pk):
    student = get_object_or_404(Student.objects.select_related("institution", "stream__grade"), pk=pk)
    if not scope_by_institution(Student.objects.filter(pk=pk), user).exists():
        raise PermissionDenied
    return student


@staff_required
def student_list(request):
    q = request.GET.get("q", "").strip()
    qs = scope_by_institution(Student.objects.select_related("institution", "stream__grade"), request.user)
    if q:
        qs = qs.filter(Q(admission_no__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) |
                       Q(upi__icontains=q) | Q(guardians__phone__icontains=q)).distinct()
    else:
        qs = qs.filter(status="ACTIVE")
    return render(request, "students/list.html", {"title": "Students", "students": qs[:200], "q": q})


@staff_required
def student_detail(request, pk):
    from academics.models import Mark
    from attendance.models import ClassAttendance
    from fees.services import student_balance
    s = _student_for(request.user, pk)
    u = request.user
    ctx = {"title": s.full_name, "s": s, "guardians": s.guardians.all(), "contacts": s.emergency_contacts.all()}
    if user_has_role(u, LEADERSHIP + (Role.TEACHER, Role.MATRON)):
        ctx["attendance"] = ClassAttendance.objects.filter(student=s)[:20]
        ctx["marks"] = Mark.objects.filter(student=s).select_related("exam", "subject").order_by("-exam__term__year__year", "-exam__term__number")[:30]
    if user_has_role(u, LEADERSHIP + (Role.BURSAR,)):
        ctx["balance"] = student_balance(s)
        ctx["scholarships"] = s.scholarships.select_related("type", "sponsor")
    if u.is_superuser or u.role in DISCIPLINE:
        ctx["discipline"] = s.discipline_records.all()
        log_sensitive_view(u, s, "Viewed discipline section of profile")
    if user_has_role(u, LEADERSHIP + (Role.NURSE, Role.MATRON)):
        ctx["sickbay"] = s.sickbay_visits.all()[:10]
        ctx["show_medical"] = True
    ctx["transport"] = s.transport.filter(active=True).select_related("route", "stop").first()
    ctx["bed"] = s.bed_allocations.filter(active=True).select_related("bed__dorm").first()
    ctx["pickups"] = s.authorized_pickups.filter(active=True)
    return render(request, "students/detail.html", ctx)


@role_required(LEADERSHIP)
def leaving_certificate(request, pk):
    cert = get_object_or_404(LeavingCertificate.objects.select_related("student__institution", "student__stream__grade"), pk=pk)
    _student_for(request.user, cert.student_id)
    return render(request, "students/leaving_certificate.html", {"title": "Leaving certificate", "c": cert, "s": cert.student})


@role_required((Role.PRINCIPAL, Role.DIRECTOR))
def data_export(request, pk):
    """Kenya Data Protection Act: a copy of everything held about a student, for a parent's access request."""
    s = _student_for(request.user, pk)

    def rows(qs):
        return list(qs.values())

    data = {
        "student": rows(Student.objects.filter(pk=s.pk)),
        "guardians": rows(s.guardians.all()), "emergency_contacts": rows(s.emergency_contacts.all()),
        "attendance": rows(s.attendance.all()), "marks": rows(s.marks.all()), "invoices": rows(s.invoices.all()),
        "payments": rows(s.payments.all()), "scholarships": rows(s.scholarships.all()),
        "discipline": rows(s.discipline_records.all()), "sick_bay": rows(s.sickbay_visits.all()),
        "transport": rows(s.transport.all()), "bus_checks": rows(s.bus_checks.all()),
        "boarding_roll_calls": rows(s.roll_calls.all()), "exeats": rows(s.exeats.all()),
        "authorized_pickups": rows(s.authorized_pickups.all()),
    }
    AuditLog.objects.create(user=request.user, action="export", model="students.Student", object_id=str(s.pk),
                            object_repr=str(s), changes={"note": "Data subject access export"})
    resp = HttpResponse(json.dumps(data, cls=DjangoJSONEncoder, indent=2), content_type="application/json")
    resp["Content-Disposition"] = f'attachment; filename="student-{s.admission_no.replace("/", "-")}-data.json"'
    return resp


@role_required(*LEADERSHIP)
def admit(request):
    """Admit a student directly: enter the child's and guardian's details and the student is created at once."""
    from fees.services import next_number
    form = AdmitStudentForm(request.POST or None, request.FILES or None, user=request.user,
                            initial={"admitted_on": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        stream = d["stream"]
        inst = stream.grade.institution
        with transaction.atomic():
            s = Student.objects.create(
                admission_no=d["admission_no"] or next_number(Student, "admission_no", f"{inst.code}/"),
                upi=d["upi"], first_name=d["first_name"].strip(), middle_name=d["middle_name"].strip(),
                last_name=d["last_name"].strip(), gender=d["gender"], date_of_birth=d["date_of_birth"],
                institution=inst, stream=stream, residence=d["residence"], takes_lunch=d["takes_lunch"],
                admitted_on=d["admitted_on"], medical_notes=d["medical_notes"], photo=d["photo"] or "",
                data_consent=d["data_consent"], photo_consent=d["photo_consent"],
                consent_date=timezone.localdate() if d["data_consent"] or d["photo_consent"] else None,
                consent_given_by=d["guardian_name"] if d["data_consent"] or d["photo_consent"] else "")
            s.subjects.set(inst.subjects.filter(compulsory=True))
            # A parent already on record (same phone) is linked, so siblings share one guardian and one portal login.
            g = form.existing_guardian()
            linked = g is not None
            if not linked:
                g = Guardian.objects.create(
                    name=d["guardian_name"].strip(), relationship=d["guardian_relationship"].strip(),
                    phone=d["guardian_phone"].strip(), alt_phone=d["guardian_alt_phone"].strip(),
                    email=d["guardian_email"], id_number=d["guardian_id_number"].strip())
            g.students.add(s)
            if s.takes_lunch:
                from fees.lunch import account_for
                account_for(s)
        note = f" Linked to {g.name} ({g.phone}), who is already a parent at the school." if linked else ""
        messages.success(request, f"Admitted {s.full_name} as {s.admission_no} in {stream}.{note}")
        return redirect("student_detail", s.pk)
    sections = [
        ("Student", ["first_name", "middle_name", "last_name", "gender", "date_of_birth", "upi", "photo", "medical_notes"]),
        ("Class", ["stream", "residence", "admission_no", "admitted_on", "takes_lunch"]),
        ("Parent / guardian", ["guardian_name", "guardian_relationship", "guardian_phone", "guardian_alt_phone",
                               "guardian_email", "guardian_id_number"]),
        ("Consent", ["data_consent", "photo_consent"]),
    ]
    return render(request, "students/admit.html", {"title": "Admit a student", "form": form, "sections": sections})

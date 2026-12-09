import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import Institution, Role
from core.permissions import ACADEMIC, LEADERSHIP, role_required, user_has_role, visible_institutions
from students.models import Stream, Student

from .models import ClassAttendance
from .services import present_today as present_counts
from .services import save_class_attendance


def streams_for(user):
    qs = Stream.objects.select_related("grade__institution")
    if user_has_role(user, LEADERSHIP):
        return qs.filter(grade__institution__in=visible_institutions(user))
    return qs.filter(class_teacher=user) | qs.filter(allocations__teacher=user)


def can_mark(user, stream):
    return streams_for(user).filter(pk=stream.pk).exists()


@role_required(LEADERSHIP + (Role.TEACHER,))
def present_today(request):
    date = request.GET.get("date")
    date = datetime.date.fromisoformat(date) if date else timezone.localdate()
    insts = visible_institutions(request.user)
    if request.GET.get("institution"):
        insts = insts.filter(pk=request.GET["institution"])
    data = present_counts(insts, date)
    absent = ClassAttendance.objects.filter(date=date, status="A", student__institution__in=insts).select_related(
        "student", "stream__grade")
    return render(request, "attendance/present_today.html", {"title": "Students present today", "data": data,
                                                             "date": date, "absent": absent})


@role_required(ACADEMIC)
def pick(request):
    streams = streams_for(request.user).distinct()
    return render(request, "attendance/pick.html", {"title": "Take class attendance", "streams": streams,
                                                    "today": timezone.localdate()})


@role_required(ACADEMIC)
def take(request, stream_id):
    stream = get_object_or_404(Stream.objects.select_related("grade__institution"), pk=stream_id)
    if not can_mark(request.user, stream):
        raise PermissionDenied("You do not teach this class.")
    date = request.POST.get("date") or request.GET.get("date")
    date = datetime.date.fromisoformat(date) if date else timezone.localdate()
    if date > timezone.localdate():
        messages.error(request, "You cannot mark attendance for a future date.")
        date = timezone.localdate()
    students = Student.objects.filter(stream=stream, status="ACTIVE").order_by("last_name", "first_name")
    if request.method == "POST":
        statuses = {s.pk: request.POST.get(f"s_{s.pk}", "P") for s in students}
        notes = {s.pk: request.POST.get(f"n_{s.pk}", "") for s in students}
        save_class_attendance(stream, date, statuses, request.user, notes)
        absent = sum(1 for v in statuses.values() if v == "A")
        messages.success(request, f"Saved attendance for {stream} on {date:%d %b}: {len(statuses) - absent} present, {absent} absent."
                                  f"{' Parents of absent students have been sent an SMS.' if absent and date == timezone.localdate() else ''}")
        return redirect("attendance_pick")
    existing = {a.student_id: a for a in ClassAttendance.objects.filter(date=date, stream=stream)}
    rows = [{"s": s, "status": existing[s.pk].status if s.pk in existing else "P",
             "note": existing[s.pk].note if s.pk in existing else "",
             "missed_bus": existing[s.pk].missed_bus if s.pk in existing else False} for s in students]
    return render(request, "attendance/take.html", {"title": f"Attendance: {stream}", "stream": stream, "rows": rows,
                                                    "date": date, "statuses": ClassAttendance.Status.choices,
                                                    "already": bool(existing)})

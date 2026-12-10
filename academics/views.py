import datetime
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from attendance.views import streams_for
from core.models import Notification, Role, Term, User
from core.permissions import ACADEMIC, LEADERSHIP, role_required, user_has_role, visible_institutions
from hr.models import LeaveRequest, StaffAttendance
from students.models import Stream, Student, Subject

from . import services
from .pdf import pdf_filename, report_cards_pdf
from .models import DAYS, Exam, Mark, Period, ReportComment, Substitution, TimetableSlot


@role_required(ACADEMIC)
def marks_pick(request):
    term = Term.current()
    exams = Exam.objects.filter(institution__in=visible_institutions(request.user) if user_has_role(request.user, LEADERSHIP)
                                else [request.user.institution_id] if request.user.institution_id else [])
    if term:
        exams = exams.filter(term=term)
    allocations = request.user.allocations.select_related("stream__grade__institution", "subject").filter(
        year=term.year) if term else []
    if request.GET.get("exam") and request.GET.get("stream") and request.GET.get("subject"):
        return redirect("marks_entry", request.GET["exam"], request.GET["stream"], request.GET["subject"])
    return render(request, "academics/marks_pick.html", {
        "title": "Enter marks", "exams": exams, "allocations": allocations,
        "streams": streams_for(request.user).distinct(), "subjects": Subject.objects.filter(
            institution__in=visible_institutions(request.user))})


@role_required(ACADEMIC)
def marks_entry(request, exam_id, stream_id, subject_id):
    exam = get_object_or_404(Exam.objects.select_related("institution__grading_scale", "term__year"), pk=exam_id)
    stream = get_object_or_404(Stream, pk=stream_id)
    subject = get_object_or_404(Subject, pk=subject_id)
    if not services.can_enter_marks(request.user, exam, stream, subject):
        raise PermissionDenied("You are not allocated to teach this subject in this class.")
    students = Student.objects.filter(stream=stream, status="ACTIVE").filter(subjects=subject).order_by("last_name") \
        or Student.objects.filter(stream=stream, status="ACTIVE").order_by("last_name")
    scale = exam.institution.grading_scale
    levels = [b.label for b in scale.bands.all()] if scale else []
    if request.method == "POST":
        if exam.locked:
            messages.error(request, "This exam is locked; marks cannot be changed.")
            return redirect(request.path)
        saved, errors = 0, []
        for s in students:
            raw = request.POST.get(f"score_{s.pk}", "").strip()
            level = request.POST.get(f"level_{s.pk}", "").strip()
            comment = request.POST.get(f"comment_{s.pk}", "").strip()
            if not raw and not level:
                continue
            try:
                score = Decimal(raw) if raw else None
                services.save_mark(request.user, exam, s, subject, score, level, comment)
                saved += 1
            except (InvalidOperation, ValueError) as e:
                errors.append(f"{s.full_name}: {e if str(e) else 'invalid score'}")
        if errors:
            messages.error(request, "Not saved — " + "; ".join(errors))
        if saved:
            messages.success(request, f"Saved {saved} mark(s) for {subject} {stream}.")
        return redirect(request.path)
    existing = {m.student_id: m for m in Mark.objects.filter(exam=exam, subject=subject, student__in=students)}
    rows = []
    for s in students:
        m = existing.get(s.pk)
        b = services.band(exam.institution, m.percent) if m and m.percent is not None else None
        rows.append({"s": s, "m": m, "band": b})
    return render(request, "academics/marks_entry.html", {
        "title": f"Marks: {subject}, {stream}", "exam": exam, "stream": stream, "subject": subject, "rows": rows,
        "levels": levels, "cbc_levels": exam.institution.curriculum == "CBC"})


@role_required(ACADEMIC)
def results_pick(request):
    exams = Exam.objects.filter(institution__in=visible_institutions(request.user) if user_has_role(request.user, LEADERSHIP)
                                else [request.user.institution_id]).select_related("term__year", "institution")[:60]
    return render(request, "academics/results_pick.html", {"title": "Results and ranking", "exams": exams})


@role_required(ACADEMIC)
def results(request, exam_id):
    exam = get_object_or_404(Exam.objects.select_related("institution__grading_scale"), pk=exam_id)
    if exam.institution not in visible_institutions(request.user) and not request.user.institution_id == exam.institution_id:
        raise PermissionDenied
    grades = exam.grades.all()
    streams = Stream.objects.filter(grade__in=grades)
    stream_id = request.GET.get("stream")
    students = Student.objects.filter(stream__grade__in=grades, status="ACTIVE").select_related("stream__grade")
    rows = services.exam_results(exam, students)
    if stream_id:
        rows = [r for r in rows if str(r["student"].stream_id) == stream_id]
        rows.sort(key=lambda r: (r["stream_position"] is None, r["stream_position"] or 0))
    subjects = Subject.objects.filter(institution=exam.institution)
    analysis = services.subject_analysis(exam, students.filter(stream_id=stream_id) if stream_id else students)
    return render(request, "academics/results.html", {
        "title": f"Results: {exam}", "exam": exam, "rows": rows, "subjects": subjects, "streams": streams,
        "stream_id": stream_id, "analysis": analysis, "is_844": exam.institution.curriculum == "844"})


@role_required(ACADEMIC)
def reports_pick(request):
    return render(request, "academics/reports_pick.html", {
        "title": "Report cards", "terms": Term.objects.select_related("year")[:9],
        "streams": streams_for(request.user).distinct(), "current": Term.current()})


def _stream_reports(request, term_id, stream_id, student_id=None):
    term = get_object_or_404(Term, pk=term_id)
    stream = get_object_or_404(Stream.objects.select_related("grade__institution"), pk=stream_id)
    if not streams_for(request.user).filter(pk=stream.pk).exists():
        raise PermissionDenied
    students = Student.objects.filter(stream=stream, status="ACTIVE").order_by("last_name")
    if student_id is not None:
        students = students.filter(pk=student_id)
        if not students:
            raise PermissionDenied
    means = services.term_means(stream.grade, term)
    return term, stream, [services.term_report(s, term, grade_means=means) for s in students]


def pdf_response(content, filename):
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@role_required(ACADEMIC)
def reports(request, term_id, stream_id):
    term, stream, cards = _stream_reports(request, term_id, stream_id)
    return render(request, "academics/report_cards.html", {"title": f"Report cards: {stream}, {term}", "cards": cards,
                                                           "term": term, "stream": stream})


@role_required(ACADEMIC)
def reports_pdf(request, term_id, stream_id, student_id=None):
    term, stream, cards = _stream_reports(request, term_id, stream_id, student_id)
    if student_id is not None:
        s = cards[0]["student"]
        name = pdf_filename("report", s.admission_no, s.full_name, term)
    else:
        name = pdf_filename("report-cards", stream, term)
    return pdf_response(report_cards_pdf(cards, title=f"Report cards: {stream}, {term}"), name)


@role_required(ACADEMIC)
def report_comments(request, stream_id):
    stream = get_object_or_404(Stream, pk=stream_id)
    term = Term.objects.filter(pk=request.GET.get("term")).first() or Term.current()
    u = request.user
    is_head = user_has_role(u, (Role.PRINCIPAL, Role.DEPUTY))
    if not (is_head or stream.class_teacher_id == u.pk):
        raise PermissionDenied("Only the class teacher or the deputy/Principal can write report comments.")
    students = Student.objects.filter(stream=stream, status="ACTIVE").order_by("last_name")
    if request.method == "POST":
        for s in students:
            defaults = {"class_teacher_comment": request.POST.get(f"ct_{s.pk}", ""),
                        "conduct": request.POST.get(f"conduct_{s.pk}", "")}
            if is_head:
                defaults["principal_comment"] = request.POST.get(f"pc_{s.pk}", "")
            if request.POST.get("next_term_opens"):
                defaults["next_term_opens"] = request.POST["next_term_opens"]
            ReportComment.objects.update_or_create(student=s, term=term, defaults=defaults)
        messages.success(request, "Comments saved.")
        return redirect(f"{request.path}?term={term.pk}")
    means = services.term_means(stream.grade, term)
    existing = {c.student_id: c for c in ReportComment.objects.filter(term=term, student__in=students)}
    rows = [{"s": s, "c": existing.get(s.pk), "mean": means.get(s.pk, (None,))[0]} for s in students]
    return render(request, "academics/report_comments.html", {"title": f"Report comments: {stream}, {term}", "rows": rows,
                                                              "term": term, "is_head": is_head})


@role_required(ACADEMIC)
def timetable(request):
    term = Term.current()
    stream = Stream.objects.filter(pk=request.GET.get("stream")).first()
    teacher = User.objects.filter(pk=request.GET.get("teacher")).first()
    if not stream and not teacher:
        teacher = request.user if request.user.role == Role.TEACHER else None
    slots = TimetableSlot.objects.filter(term=term).select_related("period", "subject", "teacher", "stream__grade")
    institution = None
    if stream:
        slots = slots.filter(stream=stream)
        institution = stream.grade.institution
    elif teacher:
        slots = slots.filter(teacher=teacher)
        institution = teacher.institution
    else:
        slots = slots.none()
    periods = Period.objects.filter(institution=institution) if institution else Period.objects.none()
    grid = {(s.day, s.period_id): s for s in slots}
    days = [d for d in DAYS if d[0] <= 5]
    table = [{"period": p, "cells": [grid.get((d, p.pk)) for d, _ in days]} for p in periods]
    return render(request, "academics/timetable.html", {
        "title": "Timetable", "table": table, "days": days, "stream": stream, "teacher": teacher, "term": term,
        "streams": Stream.objects.filter(grade__institution__in=visible_institutions(request.user)) if user_has_role(
            request.user, LEADERSHIP) else streams_for(request.user).distinct(),
        "teachers": User.objects.filter(role=Role.TEACHER, is_active=True)})


@role_required(LEADERSHIP)
def substitutions(request):
    date = request.GET.get("date") or request.POST.get("date")
    date = datetime.date.fromisoformat(date) if date else timezone.localdate()
    term = Term.current()
    day = date.isoweekday()
    if request.method == "POST":
        slot = get_object_or_404(TimetableSlot, pk=request.POST["slot"])
        sub = User.objects.filter(pk=request.POST.get("substitute")).first()
        obj, _ = Substitution.objects.update_or_create(date=date, slot=slot, defaults={
            "absent_teacher": slot.teacher, "substitute": sub, "reason": request.POST.get("reason", ""),
            "arranged_by": request.user})
        if sub:
            Notification.objects.create(user=sub, title="Lesson to cover",
                                        body=f"{date:%a %d %b} {slot.period}: {slot.subject} with {slot.stream} "
                                             f"(for {slot.teacher}). Room {slot.room or '—'}.")
        messages.success(request, f"Substitute for {slot} set to {sub or 'nobody'}.")
        return redirect(f"{request.path}?date={date}")
    absent_ids = set(request.GET.getlist("absent"))
    on_leave = set(LeaveRequest.objects.filter(status="APPROVED", start__lte=date, end__gte=date)
                   .values_list("staff__user_id", flat=True))
    clocked = set(StaffAttendance.objects.filter(date=date, clock_in__isnull=False).values_list("staff__user_id", flat=True))
    teachers = User.objects.filter(role=Role.TEACHER, is_active=True)
    not_in = [t for t in teachers if t.pk in on_leave or (date == timezone.localdate() and t.pk not in clocked)]
    absent = {t.pk for t in not_in if t.pk in on_leave} | {int(a) for a in absent_ids if a.isdigit()}
    rows = []
    if term and day <= 6:
        for slot in TimetableSlot.objects.filter(term=term, day=day, teacher_id__in=absent).select_related(
                "period", "stream__grade", "subject", "teacher"):
            existing = Substitution.objects.filter(date=date, slot=slot).select_related("substitute").first()
            rows.append({"slot": slot, "existing": existing, "candidates": services.free_teachers(slot, date)[:8]})
    return render(request, "academics/substitutions.html", {
        "title": "Lesson substitution", "date": date, "rows": rows, "not_in": not_in, "on_leave": on_leave,
        "absent": absent})

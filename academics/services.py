"""Grading, ranking, subject analysis and term reports for CBC and 8-4-4."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, Q

from attendance.models import ClassAttendance
from core.models import Curriculum
from students.models import Student

from .models import Exam, Mark, ReportComment


def band(institution, percent):
    scale = institution.grading_scale
    if scale is None or percent is None:
        return None
    return scale.band_for(Decimal(str(round(percent, 2))))


def rank(values):
    """Standard competition ranking (1, 2, 2, 4). values: dict key -> number (higher is better)."""
    ordered = sorted(values.items(), key=lambda kv: -kv[1])
    positions, last, pos = {}, None, 0
    for i, (k, v) in enumerate(ordered, start=1):
        if v != last:
            pos, last = i, v
        positions[k] = pos
    return positions


def exam_results(exam, students):
    """Per-student totals, mean, mean grade and positions in stream and grade for one exam."""
    students = list(students)
    inst = exam.institution
    marks = Mark.objects.filter(exam=exam, student__in=students).select_related("subject")
    by_student = defaultdict(dict)
    for m in marks:
        by_student[m.student_id][m.subject_id] = m
    rows = []
    for s in students:
        sm = by_student.get(s.pk, {})
        pcts = [m.percent for m in sm.values() if m.percent is not None]
        mean = sum(pcts) / len(pcts) if pcts else None
        points = [band(inst, m.percent).points for m in sm.values() if m.percent is not None and band(inst, m.percent)]
        mean_points = float(sum(points) / len(points)) if points else None
        rows.append({"student": s, "marks": sm, "total": sum(pcts) if pcts else None, "count": len(pcts), "mean": mean,
                     "mean_points": mean_points, "grade": band(inst, mean) if mean is not None else None})
    scored = {r["student"].pk: (r["mean_points"] if inst.curriculum == Curriculum.K844 and r["mean_points"] is not None else r["mean"])
              for r in rows if r["mean"] is not None}
    overall = rank(scored)
    by_stream = defaultdict(dict)
    for r in rows:
        if r["student"].pk in scored:
            by_stream[r["student"].stream_id][r["student"].pk] = scored[r["student"].pk]
    stream_pos = {}
    for sid, vals in by_stream.items():
        stream_pos.update(rank(vals))
    for r in rows:
        r["position"] = overall.get(r["student"].pk)
        r["stream_position"] = stream_pos.get(r["student"].pk)
        r["out_of"] = len(scored)
    rows.sort(key=lambda r: (r["position"] is None, r["position"] or 0))
    return rows


def subject_analysis(exam, students):
    inst = exam.institution
    marks = Mark.objects.filter(exam=exam, student__in=students, score__isnull=False).select_related("subject", "student")
    by_subject = defaultdict(list)
    for m in marks:
        by_subject[m.subject].append(m)
    labels = [b.label for b in inst.grading_scale.bands.all()] if inst.grading_scale else []
    out = []
    for subj, ms in sorted(by_subject.items(), key=lambda kv: kv[0].name):
        pcts = [m.percent for m in ms]
        dist = defaultdict(int)
        for p in pcts:
            b = band(inst, p)
            if b:
                dist[b.label] += 1
        top = max(ms, key=lambda m: m.percent)
        mean = sum(pcts) / len(pcts)
        out.append({"subject": subj, "entries": len(ms), "mean": mean, "grade": band(inst, mean),
                    "distribution": [dist.get(l, 0) for l in labels], "top": top.student, "top_score": top.percent})
    ranked = rank({o["subject"].pk: o["mean"] for o in out})
    for o in out:
        o["rank"] = ranked[o["subject"].pk]
    out.sort(key=lambda o: o["rank"])
    return {"labels": labels, "rows": out}


def term_subject_scores(student, term):
    """Weighted percent per subject across the term's exams (only exams with a mark count)."""
    marks = Mark.objects.filter(student=student, exam__term=term).select_related("exam", "subject")
    acc = defaultdict(lambda: [0.0, 0])
    levels = {}
    per_exam = defaultdict(dict)
    for m in marks:
        per_exam[m.subject_id][m.exam_id] = m
        if m.percent is not None:
            acc[m.subject_id][0] += m.percent * m.exam.weight
            acc[m.subject_id][1] += m.exam.weight
        elif m.level:
            levels[m.subject_id] = m.level
    scores = {sid: (tot / w if w else None) for sid, (tot, w) in acc.items()}
    return scores, levels, per_exam


def term_means(grade, term):
    """{student_id: (term mean %, stream_id)} for every active student in a grade, in one query."""
    marks = (Mark.objects.filter(exam__term=term, student__stream__grade=grade, student__status=Student.Status.ACTIVE,
                                 score__isnull=False).select_related("exam").values_list(
        "student_id", "student__stream_id", "subject_id", "score", "exam__out_of", "exam__weight"))
    acc = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    streams = {}
    for sid, stream_id, subj, score, out_of, weight in marks:
        acc[sid][subj][0] += float(score) * 100 / out_of * weight
        acc[sid][subj][1] += weight
        streams[sid] = stream_id
    result = {}
    for sid, subjects in acc.items():
        vals = [t / w for t, w in subjects.values() if w]
        if vals:
            result[sid] = (sum(vals) / len(vals), streams[sid])
    return result


def term_report(student, term, grade_means=None):
    inst = student.institution
    scores, levels, per_exam = term_subject_scores(student, term)
    exams = list(Exam.objects.filter(term=term, institution=inst, grades=student.grade).order_by("starts", "id")) if student.grade else []
    subjects = list(student.subjects.all()) or list(inst.subjects.all())
    lines = []
    for subj in subjects:
        pct = scores.get(subj.pk)
        b = band(inst, pct) if pct is not None else None
        lines.append({"subject": subj, "per_exam": [per_exam.get(subj.pk, {}).get(e.pk) for e in exams],
                      "percent": pct, "band": b, "level": b.label if b else levels.get(subj.pk, ""),
                      "comment": next((m.comment for m in per_exam.get(subj.pk, {}).values() if m.comment), "")})
    pcts = [l["percent"] for l in lines if l["percent"] is not None]
    mean = sum(pcts) / len(pcts) if pcts else None
    # Positions on term mean within stream and grade.
    if grade_means is None:
        grade_means = term_means(student.grade, term) if student.grade else {}
    means = {pk: v for pk, (v, _) in grade_means.items()}
    stream_means = {pk: v for pk, (v, sid) in grade_means.items() if sid == student.stream_id}
    att = ClassAttendance.objects.filter(student=student, date__gte=term.opens, date__lte=term.closes).aggregate(
        days=Count("id"), present=Count("id", filter=Q(status__in=["P", "L"])))
    from fees.services import student_balance
    return {
        "student": student, "term": term, "exams": exams, "lines": lines, "mean": mean,
        "grade": band(inst, mean) if mean is not None else None,
        "position": rank(means).get(student.pk), "out_of": len(means),
        "stream_position": rank(stream_means).get(student.pk), "stream_out_of": len(stream_means),
        "attendance": att, "comment": ReportComment.objects.filter(student=student, term=term).first(),
        "fee_balance": student_balance(student), "is_cbc": inst.curriculum == Curriculum.CBC,
    }


def can_enter_marks(user, exam, stream, subject):
    from core.models import Role
    if user.is_superuser or user.role in (Role.ADMIN, Role.PRINCIPAL):
        return True
    if user.role == Role.DEPUTY and user.institution_id == exam.institution_id:
        return True
    return user.allocations.filter(stream=stream, subject=subject, year=exam.term.year).exists()


def save_mark(user, exam, student, subject, score=None, level="", comment=""):
    if exam.locked:
        raise PermissionError("This exam is locked.")
    if score is not None and (score < 0 or score > exam.out_of):
        raise ValueError(f"Score must be between 0 and {exam.out_of}.")
    mark, _ = Mark.objects.update_or_create(exam=exam, student=student, subject=subject, defaults={
        "score": score, "level": level or "", "comment": comment or "", "entered_by": user})
    return mark


def free_teachers(slot, date):
    """Teachers with no lesson in this period on this day and not on leave or absent: substitution candidates."""
    from core.models import Role, User
    from hr.models import LeaveRequest, StaffAttendance

    from .models import Substitution, TimetableSlot
    busy = set(TimetableSlot.objects.filter(term=slot.term, day=slot.day, period=slot.period).values_list("teacher_id", flat=True))
    busy |= set(Substitution.objects.filter(date=date, slot__day=slot.day, slot__period=slot.period)
                .values_list("substitute_id", flat=True))
    on_leave = set(LeaveRequest.objects.filter(status="APPROVED", start__lte=date, end__gte=date)
                   .values_list("staff__user_id", flat=True))
    present = set(StaffAttendance.objects.filter(date=date, clock_in__isnull=False).values_list("staff__user_id", flat=True))
    qs = User.objects.filter(role=Role.TEACHER, is_active=True).exclude(pk__in=busy | on_leave)
    inst = slot.stream.grade.institution_id
    candidates = sorted(qs, key=lambda u: (u.institution_id != inst, u.pk not in present,
                                           u.slots.filter(term=slot.term, day=slot.day).count()))
    return [(u, u.pk in present) for u in candidates]

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from core.sms import notify_guardians
from students.models import Student

from .models import BoardingRollCall, ClassAttendance


@transaction.atomic
def save_class_attendance(stream, date, statuses, user, notes=None, send_sms=True):
    """statuses: {student_id: 'P'|'A'|'L'|'E'}. Sends one absence SMS per student per day."""
    notes = notes or {}
    students = {s.pk: s for s in Student.objects.filter(pk__in=statuses.keys(), stream=stream)}
    absent = []
    for sid, status in statuses.items():
        s = students.get(int(sid))
        if not s or status not in ClassAttendance.Status.values:
            continue
        obj, _ = ClassAttendance.objects.update_or_create(
            date=date, student=s, defaults={"stream": stream, "status": status, "marked_by": user,
                                            "note": notes.get(sid, notes.get(str(sid), ""))[:120]})
        if status == "A" and not obj.sms_sent:
            absent.append(obj)
    if send_sms and date == timezone.localdate():
        for obj in absent:
            s = obj.student
            notify_guardians(s, f"{s.first_name} ({s.admission_no}) was marked absent from class today, "
                                f"{date:%d %b %Y}. Please contact the school if this is unexpected.", purpose="absence")
            ClassAttendance.objects.filter(pk=obj.pk).update(sms_sent=True)
    return len(statuses)


def present_today(institutions, date=None):
    """Per-institution and per-stream counts of students present, absent and not yet marked."""
    date = date or timezone.localdate()
    out = []
    for inst in institutions:
        streams = []
        for st in (Student.objects.filter(institution=inst, status=Student.Status.ACTIVE)
                   .values("stream", "stream__grade__name", "stream__name").annotate(n=Count("id"))
                   .order_by("stream__grade__order", "stream__name")):
            marks = ClassAttendance.objects.filter(date=date, stream_id=st["stream"]).aggregate(
                present=Count("id", filter=Q(status__in=["P", "L"])), absent=Count("id", filter=Q(status__in=["A", "E"])))
            streams.append({"stream_id": st["stream"], "name": f'{st["stream__grade__name"] or "No class"} {st["stream__name"] or ""}'.strip(),
                            "enrolled": st["n"], "present": marks["present"], "absent": marks["absent"],
                            "unmarked": st["n"] - marks["present"] - marks["absent"]})
        tot = {k: sum(s[k] for s in streams) for k in ("enrolled", "present", "absent", "unmarked")}
        out.append({"institution": inst, "streams": streams, **tot,
                    "rate": round(tot["present"] * 100 / (tot["present"] + tot["absent"]), 1) if tot["present"] + tot["absent"] else None})
    return out


@transaction.atomic
def save_roll_call(dorm, date, session, statuses, user):
    for sid, status in statuses.items():
        BoardingRollCall.objects.update_or_create(date=date, session=session, student_id=int(sid),
                                                  defaults={"dorm": dorm, "status": status, "checked_by": user})

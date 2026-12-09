"""Scholarship renewal review: flags awards whose holders no longer meet their type's conditions."""
from django.utils import timezone

from academics.services import term_means
from core.models import Notification, Role, Term, User

from .models import Scholarship


def _term_key(t):
    return (t.year.year, t.number)


def review(term):
    flagged, ended = [], []
    means_cache = {}
    for sch in Scholarship.objects.filter(status__in=["ACTIVE", "REVIEW"]).select_related(
            "type", "student__stream__grade", "start_term__year", "end_term__year"):
        if sch.end_term_id and _term_key(term) > _term_key(sch.end_term):
            sch.status = "ENDED"
            sch.save(update_fields=["status"])
            ended.append(sch)
            continue
        reasons = []
        t = sch.type
        grade = sch.student.grade
        if t.renewal_min_average is not None and grade is not None:
            if grade.pk not in means_cache:
                means_cache[grade.pk] = term_means(grade, term)
            mean = means_cache[grade.pk].get(sch.student_id, (None, None))[0]
            if mean is not None and mean < float(t.renewal_min_average):
                reasons.append(f"Term average {mean:.1f}% is below the required {t.renewal_min_average}%.")
        if t.renewal_max_discipline is not None:
            cases = sch.student.discipline_records.filter(date__range=(term.opens, term.closes),
                                                          severity__in=["major", "serious"]).count()
            if cases > t.renewal_max_discipline:
                reasons.append(f"{cases} major/serious discipline cases this term (limit {t.renewal_max_discipline}).")
        if t.review_every_terms and not reasons:
            since = sch.last_reviewed or sch.start_term.opens
            terms_since = Term.objects.filter(opens__gt=since, opens__lte=term.opens).count()
            if terms_since >= t.review_every_terms:
                reasons.append(f"Periodic review is due (every {t.review_every_terms} term(s)).")
        if reasons:
            sch.status, sch.review_reason = "REVIEW", " ".join(reasons)
            sch.save(update_fields=["status", "review_reason"])
            flagged.append(sch)
    if flagged:
        for u in User.objects.filter(role__in=[Role.DIRECTOR, Role.PRINCIPAL], is_active=True):
            Notification.objects.create(user=u, title=f"{len(flagged)} scholarship(s) flagged for review",
                                        body="; ".join(str(s) for s in flagged[:10]), link="/admin/fees/scholarship/?status__exact=REVIEW")
    return flagged, ended


def confirm_renewal(sch, user):
    sch.status, sch.review_reason, sch.last_reviewed = "ACTIVE", "", timezone.localdate()
    sch.save(update_fields=["status", "review_reason", "last_reviewed"])

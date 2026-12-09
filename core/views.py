from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from .dashboard import alerts, institution_cards
from .models import Role, Term
from .permissions import visible_institutions


@login_required
def home(request):
    u = request.user
    role = u.role
    if role == Role.PARENT and not u.is_superuser:
        return redirect("portal_home")
    if role == Role.BURSAR:
        return redirect("finance_home")
    if role == Role.MATRON:
        return redirect("boarding_home")
    if role == Role.GATE:
        return redirect("gate_desk")
    if role == Role.TRANSPORT:
        return redirect("transport_home")
    if role == Role.HR:
        return redirect("staff_present")
    if role == Role.TEACHER:
        return teacher_home(request)
    if role in (Role.NURSE, Role.STORE, Role.LIBRARIAN):
        return redirect({"NURSE": "/admin/students/sickbayvisit/", "STORE": "/admin/operations/storeitem/",
                         "LIBRARIAN": "/admin/operations/loan/"}[role])
    institutions = visible_institutions(u)
    title = {"DIRECTOR": "Director's dashboard: all institutions", "PRINCIPAL": "Principal's dashboard",
             "DEPUTY": f"Deputy's dashboard: {u.institution or ''}"}.get(role, "Dashboard")
    cards = institution_cards(institutions)
    totals = {k: sum(c[k] for c in cards) for k in ("students", "boarders", "present", "absent", "unmarked", "staff_total", "staff_in")}
    billed = sum(c["billed"] for c in cards)
    collected = sum(c["collected"] for c in cards)
    return render(request, "core/dashboard.html", {
        "title": title, "cards": cards, "totals": totals, "billed": billed, "collected": collected,
        "collection_rate": float(collected * 100 / billed) if billed else None, "alerts": alerts(u),
        "term": Term.current(), "today": timezone.localdate(),
    })


def teacher_home(request):
    from academics.models import Substitution, TimetableSlot
    from students.models import Stream
    u = request.user
    today = timezone.localdate()
    term = Term.current()
    lessons = TimetableSlot.objects.filter(teacher=u, term=term, day=today.isoweekday()).select_related(
        "period", "stream__grade", "subject") if term else []
    subs = Substitution.objects.filter(substitute=u, date=today).select_related("slot__period", "slot__stream", "slot__subject")
    streams = Stream.objects.filter(class_teacher=u)
    return render(request, "core/teacher_home.html", {"title": "My day", "lessons": lessons, "subs": subs,
                                                      "streams": streams, "today": today})


@login_required
def notifications(request):
    items = request.user.notifications.all()[:200]
    if request.method == "POST":
        request.user.notifications.filter(read=False).update(read=True)
        return redirect("notifications")
    return render(request, "core/notifications.html", {"title": "Notifications", "items": items})

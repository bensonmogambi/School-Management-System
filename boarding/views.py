import datetime
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from attendance.models import BoardingRollCall
from attendance.services import save_roll_call
from core.models import Role
from core.permissions import BOARDING, role_required, visible_institutions
from students.models import Student

from .models import Dorm, Exeat, PocketMoneyAccount, PocketMoneyTransaction, TravelList


def _dorms(user):
    qs = Dorm.objects.select_related("institution", "matron")
    if user.role == Role.MATRON and not user.is_superuser:
        return qs.filter(matron=user)
    return qs.filter(institution__in=visible_institutions(user))


@role_required(BOARDING)
def boarding_home(request):
    today = timezone.localdate()
    dorms = []
    for d in _dorms(request.user):
        occ = d.occupants().count()
        calls = BoardingRollCall.objects.filter(dorm=d, date=today)
        dorms.append({"d": d, "capacity": d.capacity, "occupied": occ,
                      "evening": calls.filter(session="EVENING").exists(), "night": calls.filter(session="NIGHT").exists(),
                      "absent": calls.filter(status="A").count()})
    out = Exeat.objects.filter(status="OUT").select_related("student")
    pending = Exeat.objects.filter(status="REQUESTED").select_related("student")
    return render(request, "boarding/home.html", {"title": "Boarding", "dorms": dorms, "out": out, "pending": pending,
                                                  "today": today})


@role_required(BOARDING)
def roll_call(request, dorm_id, session):
    dorm = get_object_or_404(_dorms(request.user), pk=dorm_id)
    session = session.upper()
    if session not in ("EVENING", "NIGHT"):
        raise PermissionDenied
    today = timezone.localdate()
    students = list(dorm.occupants().order_by("last_name"))
    on_exeat = set(Exeat.objects.filter(status="OUT", student__in=students).values_list("student_id", flat=True))
    in_sickbay = set(Student.objects.filter(pk__in=[s.pk for s in students], sickbay_visits__time_in__date=today,
                                            sickbay_visits__time_out__isnull=True).values_list("pk", flat=True))
    if request.method == "POST":
        statuses = {s.pk: request.POST.get(f"s_{s.pk}", "P") for s in students}
        save_roll_call(dorm, today, session, statuses, request.user)
        absent = [s for s in students if statuses[s.pk] == "A"]
        if absent:
            from core.models import Notification, User
            for u in User.objects.filter(Q(role=Role.DEPUTY, institution=dorm.institution) | Q(role=Role.PRINCIPAL)):
                Notification.objects.create(user=u, title=f"{len(absent)} boarder(s) missing at {session.lower()} roll call",
                                            body=f"{dorm}: " + ", ".join(s.full_name for s in absent))
        messages.success(request, f"{session.title()} roll call saved for {dorm}. {len(absent)} absent.")
        return redirect("boarding_home")
    existing = {r.student_id: r.status for r in BoardingRollCall.objects.filter(dorm=dorm, date=today, session=session)}
    rows = [{"s": s, "status": existing.get(s.pk) or ("EXEAT" if s.pk in on_exeat else "SICK" if s.pk in in_sickbay else "P")}
            for s in students]
    return render(request, "boarding/roll_call.html", {"title": f"{session.title()} roll call: {dorm}", "rows": rows,
                                                       "choices": BoardingRollCall.STATUS})


@role_required(BOARDING + (Role.BURSAR,))
def canteen(request):
    q = request.GET.get("q", "").strip()
    student = Student.objects.filter(pk=request.GET.get("student") or request.POST.get("student"), residence="BOARDER").first()
    matches = []
    if q and not student:
        matches = Student.objects.filter(residence="BOARDER", status="ACTIVE").filter(
            Q(admission_no__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))[:20]
    account = None
    if student:
        account, _ = PocketMoneyAccount.objects.get_or_create(student=student)
    if request.method == "POST" and account:
        kind = request.POST.get("kind")
        if kind == "DEPOSIT" and request.user.role not in (Role.BURSAR, Role.PRINCIPAL, Role.DIRECTOR, Role.DEPUTY) and not request.user.is_superuser:
            messages.error(request, "Deposits are recorded by the bursar.")
        else:
            try:
                amount = Decimal(request.POST.get("amount", ""))
                with transaction.atomic():
                    t = PocketMoneyTransaction(account=account, kind=kind, amount=amount,
                                               description=request.POST.get("description", "")[:120], recorded_by=request.user)
                    t.full_clean()
                    t.save()
                messages.success(request, f"{t.get_kind_display()} of {amount:,.0f} recorded. New balance {account.balance:,.0f}.")
            except (InvalidOperation, ValidationError) as e:
                messages.error(request, " ".join(getattr(e, "messages", ["Enter a valid amount."])))
        return redirect(f"{request.path}?student={student.pk}")
    return render(request, "boarding/canteen.html", {
        "title": "Pocket money and canteen", "q": q, "matches": matches, "student": student, "account": account,
        "history": account.transactions.all()[:15] if account else []})


@role_required(BOARDING)
def travel_list(request, pk):
    tl = get_object_or_404(TravelList.objects.select_related("institution", "term"), pk=pk)
    if request.method == "POST":
        entry = tl.entries.filter(pk=request.POST.get("entry")).first()
        if entry:
            entry.checked, entry.checked_at = True, timezone.now()
            entry.save(update_fields=["checked", "checked_at"])
        return redirect("travel_list", pk)
    entries = tl.entries.select_related("student__stream", "bus_route").order_by("mode", "bus_route__name", "student__last_name")
    return render(request, "boarding/travel_list.html", {"title": str(tl), "tl": tl, "entries": entries})

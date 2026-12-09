from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from boarding.services import gate_in, gate_out
from core.models import Role
from core.permissions import GATE, role_required
from students.models import Student

from .models import AuthorizedPickup, GatePass, PickupRelease, Visitor


@role_required(GATE)
def gate_desk(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "visitor_in":
            if not all(request.POST.get(k) for k in ("name", "id_number", "purpose", "host")):
                messages.error(request, "Name, ID number, purpose and host are required.")
            else:
                Visitor.objects.create(name=request.POST["name"], id_number=request.POST["id_number"],
                                       phone=request.POST.get("phone", ""), purpose=request.POST["purpose"],
                                       host=request.POST["host"], vehicle_reg=request.POST.get("vehicle_reg", ""),
                                       badge_no=request.POST.get("badge_no", ""), recorded_by=request.user)
                messages.success(request, f"{request.POST['name']} signed in.")
        elif action == "visitor_out":
            Visitor.objects.filter(pk=request.POST.get("visitor"), time_out__isnull=True).update(time_out=timezone.now())
            messages.success(request, "Visitor signed out.")
        elif action in ("pass_out", "pass_in"):
            gp = get_object_or_404(GatePass, pk=request.POST.get("pass"))
            if action == "pass_out":
                if not gp.is_valid_now:
                    messages.error(request, f"Gate pass {gp.pk} is not valid right now ({gp.get_status_display()}, "
                                            f"valid {timezone.localtime(gp.valid_from):%d %b %H:%M}–{timezone.localtime(gp.valid_until):%d %b %H:%M}).")
                else:
                    gate_out(gp)
                    messages.success(request, f"{gp.student or gp.staff} has left.")
            else:
                gate_in(gp)
                messages.success(request, f"{gp.student or gp.staff} is back.")
        return redirect("gate_desk")
    q = request.GET.get("q", "").strip()
    passes = GatePass.objects.filter(status__in=["ISSUED", "OUT"]).select_related("student", "staff").order_by("valid_until")
    if q:
        passes = passes.filter(Q(pk=q if q.isdigit() else 0) | Q(student__admission_no__icontains=q) |
                               Q(student__first_name__icontains=q) | Q(student__last_name__icontains=q))
    on_site = Visitor.objects.filter(time_out__isnull=True)
    today = Visitor.objects.filter(time_in__date=timezone.localdate())
    return render(request, "gate/desk.html", {"title": "Gate desk", "passes": passes[:50], "on_site": on_site,
                                              "today_count": today.count(), "q": q, "now": timezone.now()})


@role_required(GATE + (Role.TEACHER,))
def pickup_check(request):
    q = request.GET.get("q", "").strip()
    students = []
    if q:
        students = Student.objects.filter(institution__code="KG", status="ACTIVE").filter(
            Q(admission_no__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)).prefetch_related(
            "authorized_pickups")[:12]
    if request.method == "POST":
        student = get_object_or_404(Student, pk=request.POST["student"])
        pickup = AuthorizedPickup.objects.filter(pk=request.POST.get("pickup"), student=student, active=True).first()
        if not pickup:
            messages.error(request, "That person is not authorised to collect this child. Do not release the child; call the parent.")
        else:
            PickupRelease.objects.create(student=student, pickup=pickup, place="GATE", released_by=request.user)
            from core.sms import notify_guardians
            notify_guardians(student, f"{student.first_name} was picked up from school by {pickup.name} at "
                                      f"{timezone.localtime():%H:%M}.", purpose="pickup")
            messages.success(request, f"{student.first_name} released to {pickup.name}.")
        return redirect(f"{request.path}?q={q}")
    recent = PickupRelease.objects.filter(released_at__date=timezone.localdate()).select_related("student", "pickup")[:30]
    return render(request, "gate/pickup.html", {"title": "Kindergarten pickup", "q": q, "students": students, "recent": recent})

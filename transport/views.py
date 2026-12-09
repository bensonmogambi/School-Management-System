import datetime
import json
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import Device, Role, Term
from core.permissions import LEADERSHIP, TRANSPORT, role_required, user_has_role
from gate.models import AuthorizedPickup
from students.models import Student

from . import services
from .models import BusCheck, BusTrip, GpsPing, Route, SchoolTrip, Vehicle


def _routes_for(user):
    qs = Route.objects.filter(active=True).select_related("vehicle")
    if user.role == Role.TRANSPORT and not user.is_superuser and qs.filter(attendant_user=user).exists():
        return qs.filter(attendant_user=user)
    return qs


@role_required(TRANSPORT + (Role.BURSAR,))
def transport_home(request):
    today = timezone.localdate()
    soon = today + datetime.timedelta(days=30)
    vehicles = Vehicle.objects.filter(active=True)
    trips = BusTrip.objects.filter(date=today).select_related("route")
    routes = Route.objects.filter(active=True).select_related("vehicle", "driver", "attendant")
    return render(request, "transport/home.html", {"title": "Transport", "vehicles": vehicles, "trips": trips,
                                                   "routes": routes, "today": today, "soon": soon})


@role_required(TRANSPORT)
def bus_pick(request):
    if request.method == "POST":
        route = get_object_or_404(_routes_for(request.user), pk=request.POST["route"])
        odo = request.POST.get("odometer")
        trip = services.start_trip(route, request.POST["run"], request.user, int(odo) if odo and odo.isdigit() else None)
        return redirect("bus_trip", trip.pk)
    run = "AM" if timezone.localtime().hour < 12 else "PM"
    today_trips = BusTrip.objects.filter(date=timezone.localdate(), route__in=_routes_for(request.user)).select_related("route")
    return render(request, "transport/bus_pick.html", {"title": "Bus check-in", "routes": _routes_for(request.user),
                                                       "run": run, "trips": today_trips})


@role_required(TRANSPORT)
def bus_trip(request, pk):
    trip = get_object_or_404(BusTrip.objects.select_related("route"), pk=pk)
    if trip.route not in _routes_for(request.user):
        raise PermissionDenied
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "end":
                odo = request.POST.get("odometer")
                flagged = services.end_trip(trip, int(odo) if odo and odo.isdigit() else None)
                messages.success(request, "Trip ended." + (f" {len(flagged)} student(s) flagged as missed the bus; "
                                                           f"their class teachers will see it on the register." if flagged else ""))
                return redirect("bus_pick")
            student = get_object_or_404(Student, pk=request.POST["student"])
            pickup = AuthorizedPickup.objects.filter(pk=request.POST.get("pickup")).first()
            services.check(trip, student, action, request.user, pickup)
            messages.success(request, f"{student.first_name}: {dict(BusCheck.EVENTS)[action].lower()}.")
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        return redirect("bus_trip", pk)
    checks = {}
    for c in trip.checks.all():
        checks.setdefault(c.student_id, set()).add(c.event)
    rows = []
    for st in services.riders(trip.route, trip.run):
        s = st.student
        rows.append({"st": st, "s": s, "events": checks.get(s.pk, set()), "kg": services.is_kindergarten(s),
                     "pickups": s.authorized_pickups.filter(active=True) if services.is_kindergarten(s) else []})
    return render(request, "transport/bus_trip.html", {"title": f"{trip.route}: {trip.get_run_display()} run", "trip": trip,
                                                       "rows": rows})


@role_required(TRANSPORT + (Role.BURSAR,))
def route_profitability(request):
    term = Term.current()
    start = request.GET.get("start")
    end = request.GET.get("end")
    start = datetime.date.fromisoformat(start) if start else (term.opens if term else timezone.localdate().replace(month=1, day=1))
    end = datetime.date.fromisoformat(end) if end else (term.closes if term else timezone.localdate())
    rows = services.route_profitability(start, end)
    totals = {k: sum((r[k] for r in rows), Decimal("0")) for k in ("revenue", "fuel", "maintenance", "crew", "cost", "profit")}
    return render(request, "transport/profitability.html", {"title": "Route profitability", "rows": rows, "totals": totals,
                                                            "start": start, "end": end})


@role_required(TRANSPORT + LEADERSHIP + (Role.TEACHER,))
def school_trip(request, pk):
    trip = get_object_or_404(SchoolTrip.objects.prefetch_related("vehicles", "staff"), pk=pk)
    if request.method == "POST":
        p = trip.passengers.filter(pk=request.POST.get("passenger")).first()
        field = request.POST.get("field")
        if p and field in ("boarded_out", "boarded_back"):
            setattr(p, field, not getattr(p, field))
            p.save(update_fields=[field])
        return redirect("school_trip", pk)
    passengers = trip.passengers.select_related("student__stream", "student__institution").order_by("student__last_name")
    return render(request, "transport/school_trip.html", {"title": f"Passenger list: {trip.name}", "trip": trip,
                                                          "passengers": passengers})


@role_required(TRANSPORT + LEADERSHIP)
def live_map(request):
    return render(request, "transport/live_map.html", {"title": "Live bus map"})


@role_required(TRANSPORT + LEADERSHIP + (Role.PARENT,))
def positions(request):
    """Latest position per vehicle seen in the last 30 minutes. Parents only see their children's buses."""
    since = timezone.now() - datetime.timedelta(minutes=30)
    vehicles = Vehicle.objects.filter(active=True)
    if request.user.role == Role.PARENT and not request.user.is_superuser:
        vehicles = vehicles.filter(routes__riders__student__guardians__user=request.user,
                                   routes__riders__active=True).distinct()
    out = []
    for v in vehicles:
        p = v.pings.filter(recorded_at__gte=since).first()
        if p:
            out.append({"vehicle": v.reg_no, "routes": [r.name for r in v.routes.all()], "lat": float(p.latitude),
                        "lng": float(p.longitude), "speed": float(p.speed_kmh or 0),
                        "at": timezone.localtime(p.recorded_at).strftime("%H:%M:%S")})
    return JsonResponse({"vehicles": out})


@csrf_exempt
@require_POST
def gps_ping(request):
    """For GPS trackers or the driver's phone: POST JSON {"lat": -1.28, "lng": 36.82, "speed": 40, "timestamp": "..."}
    with header X-Device-Token."""
    device = Device.objects.filter(token=request.headers.get("X-Device-Token", ""), kind="gps", active=True).select_related(
        "vehicle").first()
    if not device or not device.vehicle:
        return JsonResponse({"error": "unknown device"}, status=403)
    try:
        body = json.loads(request.body.decode())
        lat, lng = Decimal(str(body["lat"])), Decimal(str(body["lng"]))
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError
    except (ValueError, KeyError, ArithmeticError):
        return JsonResponse({"error": "lat and lng required"}, status=400)
    when = timezone.now()
    if body.get("timestamp"):
        try:
            when = datetime.datetime.fromisoformat(body["timestamp"])
            when = timezone.make_aware(when) if timezone.is_naive(when) else when
        except ValueError:
            pass
    GpsPing.objects.create(vehicle=device.vehicle, recorded_at=when, latitude=round(lat, 6), longitude=round(lng, 6),
                           speed_kmh=body.get("speed"))
    return JsonResponse({"ok": True})

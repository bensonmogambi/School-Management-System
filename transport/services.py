"""Bus trips, check-in/check-off, kindergarten safe drop-off, missed-bus flags and route profitability."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from attendance.models import ClassAttendance
from core.sms import notify_guardians
from students.models import Student

from .models import BusCheck, BusTrip, FuelLog, MaintenanceLog, Route, StudentTransport

KG_CODE = "KG"


def riders(route, run):
    return [st for st in StudentTransport.objects.filter(route=route, active=True, student__status=Student.Status.ACTIVE)
            .select_related("student__institution", "stop").order_by("stop__order") if st.rides(run)]


def start_trip(route, run, user=None, odometer=None):
    trip, _ = BusTrip.objects.get_or_create(route=route, date=timezone.localdate(), run=run,
                                            defaults={"vehicle": route.vehicle})
    if not trip.started_at:
        trip.started_at = timezone.now()
        trip.odometer_start = odometer
        trip.save(update_fields=["started_at", "odometer_start"])
    return trip


def is_kindergarten(student):
    return student.institution.code == KG_CODE


@transaction.atomic
def check(trip, student, event, user=None, pickup=None):
    """Record a boarding or drop-off. Kindergarten children may only be dropped off to an authorised pickup person."""
    from gate.models import PickupRelease
    if trip.ended_at:
        raise ValidationError("This trip has ended.")
    if event == "DROPPED" and trip.run == "PM" and is_kindergarten(student):
        if pickup is None:
            raise ValidationError(f"{student.first_name} is in kindergarten: choose the authorised adult receiving the child, "
                                  f"or hold the child on the bus.")
        if pickup.student_id != student.pk or not pickup.active:
            raise ValidationError("That person is not on this child's authorised pickup list. Hold the child on the bus.")
    obj, created = BusCheck.objects.get_or_create(trip=trip, student=student, event=event,
                                                  defaults={"by": user, "released_to": pickup})
    if created and pickup is not None:
        PickupRelease.objects.create(student=student, pickup=pickup, place="BUS", released_by=user)
    if created and event in ("BOARDED", "DROPPED"):
        when = timezone.localtime(obj.at).strftime("%H:%M")
        if event == "BOARDED":
            text = f"{student.first_name} boarded school bus {trip.route.name} at {when}."
        else:
            to = f" and was received by {pickup.name}" if pickup else ""
            text = f"{student.first_name} was dropped off from bus {trip.route.name} at {when}{to}."
        notify_guardians(student, text, purpose="bus")
        BusCheck.objects.filter(pk=obj.pk).update(sms_sent=True)
    if created and event == "HELD":
        notify_guardians(student, f"{student.first_name} could not be released at the stop (no authorised adult) and is "
                                  f"being returned to school on bus {trip.route.name}. Please call the school.", purpose="bus")
    return obj


@transaction.atomic
def end_trip(trip, odometer=None):
    """Close a trip. On the morning run, riders who did not board are flagged missed-bus in class attendance."""
    trip.ended_at = timezone.now()
    trip.odometer_end = odometer
    trip.save(update_fields=["ended_at", "odometer_end"])
    if odometer and trip.vehicle and odometer > trip.vehicle.odometer_km:
        trip.vehicle.odometer_km = odometer
        trip.vehicle.save(update_fields=["odometer_km"])
    flagged = []
    if trip.run == "AM":
        boarded = set(trip.checks.filter(event="BOARDED").values_list("student_id", flat=True))
        for st in riders(trip.route, "AM"):
            if st.student_id in boarded:
                continue
            BusCheck.objects.get_or_create(trip=trip, student=st.student, event="NO_SHOW")
            att, _ = ClassAttendance.objects.get_or_create(date=trip.date, student=st.student,
                                                           defaults={"stream": st.student.stream, "status": "A"})
            if not att.missed_bus:
                att.missed_bus = True
                att.note = (att.note + " Missed the morning bus.").strip()
                att.save(update_fields=["missed_bus", "note"])
            flagged.append(st.student)
    return flagged


def route_profitability(start, end):
    """Revenue from transport fees billed (net of waivers) against fuel, maintenance and crew pay for each route."""
    from fees.models import InvoiceLine
    from hr.models import Payslip
    rows = []
    for route in Route.objects.select_related("vehicle", "driver", "attendant"):
        revenue = InvoiceLine.objects.filter(route=route, invoice__issued_on__range=(start, end)).aggregate(
            t=Sum("amount"))["t"] or Decimal("0")
        fuel = maint = Decimal("0")
        if route.vehicle_id:
            # A vehicle shared by several routes has its costs split evenly between them.
            share = route.vehicle.routes.count() or 1
            fuel = (FuelLog.objects.filter(vehicle=route.vehicle, date__range=(start, end)).aggregate(t=Sum("amount"))["t"]
                    or Decimal("0")) / share
            maint = (MaintenanceLog.objects.filter(vehicle=route.vehicle, date__range=(start, end)).aggregate(t=Sum("cost"))["t"]
                     or Decimal("0")) / share
        crew = Decimal("0")
        for person in (route.driver, route.attendant):
            if person is None:
                continue
            n_routes = person.driven_routes.count() + person.attended_routes.count() or 1
            slips = Payslip.objects.filter(staff=person, run__year__range=(start.year, end.year)).select_related("run")
            pay = [p for p in slips if (start.year, start.month) <= (p.run.year, p.run.month) <= (end.year, end.month)]
            crew += sum((p.gross + p.employer_nssf + p.employer_housing_levy for p in pay), Decimal("0")) / n_routes
        cost = fuel + maint + crew
        rows.append({"route": route, "riders": route.riders.filter(active=True).count(), "revenue": revenue,
                     "fuel": fuel, "maintenance": maint, "crew": crew, "cost": cost, "profit": revenue - cost,
                     "margin": float((revenue - cost) * 100 / revenue) if revenue else None})
    rows.sort(key=lambda r: -r["profit"])
    return rows

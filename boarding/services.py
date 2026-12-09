from django.db import transaction
from django.utils import timezone

from core.sms import notify_guardians
from gate.models import GatePass

from .models import Exeat, TravelList, TravelListEntry


@transaction.atomic
def approve_exeat(exeat, user):
    exeat.status, exeat.approved_by = "APPROVED", user
    exeat.save(update_fields=["status", "approved_by"])
    GatePass.objects.get_or_create(exeat=exeat, defaults={
        "student": exeat.student, "reason": f"{exeat.get_kind_display()}: {exeat.reason}", "valid_from": exeat.leave_at,
        "valid_until": exeat.return_by, "issued_by": user})
    notify_guardians(exeat.student, f"{exeat.get_kind_display().split(' ')[0]} approved for {exeat.student.first_name}: "
                                    f"out {timezone.localtime(exeat.leave_at):%d %b %H:%M}, back by "
                                    f"{timezone.localtime(exeat.return_by):%d %b %H:%M}.", purpose="exeat")
    return exeat


def gate_out(gate_pass):
    now = timezone.now()
    gate_pass.status, gate_pass.out_at = "OUT", now
    gate_pass.save(update_fields=["status", "out_at"])
    if gate_pass.exeat_id:
        Exeat.objects.filter(pk=gate_pass.exeat_id).update(status="OUT", left_at=now)


def gate_in(gate_pass):
    now = timezone.now()
    gate_pass.status, gate_pass.back_at = "BACK", now
    gate_pass.save(update_fields=["status", "back_at"])
    if gate_pass.exeat_id:
        Exeat.objects.filter(pk=gate_pass.exeat_id).update(status="RETURNED", returned_at=now)


def build_travel_list(travel_list):
    """Add every boarder of the institution, defaulting to the school bus if they ride one, else parent pickup."""
    from students.models import Student
    added = 0
    for s in Student.objects.filter(institution=travel_list.institution, residence="BOARDER", status="ACTIVE"):
        ride = s.transport.filter(active=True).first()
        _, created = TravelListEntry.objects.get_or_create(travel_list=travel_list, student=s, defaults={
            "mode": "SCHOOL_BUS" if ride else "PARENT", "bus_route": ride.route if ride else None})
        added += created
    return added

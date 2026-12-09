from django.conf import settings
from django.db import models
from django.utils import timezone

from students.models import Student


class Visitor(models.Model):
    name = models.CharField(max_length=120)
    id_number = models.CharField("ID / passport no.", max_length=20)
    phone = models.CharField(max_length=20, blank=True)
    purpose = models.CharField(max_length=160)
    host = models.CharField("Person / office visited", max_length=120)
    vehicle_reg = models.CharField(max_length=15, blank=True)
    badge_no = models.CharField(max_length=10, blank=True)
    time_in = models.DateTimeField(default=timezone.now)
    time_out = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-time_in"]

    def __str__(self):
        return f"{self.name} → {self.host} ({self.time_in:%d %b %H:%M})"


class GatePass(models.Model):
    """Permission for a student or staff member to leave the compound."""
    STATUS = [("ISSUED", "Issued"), ("OUT", "Out"), ("BACK", "Returned"), ("CANCELLED", "Cancelled")]
    student = models.ForeignKey(Student, null=True, blank=True, on_delete=models.CASCADE, related_name="gate_passes")
    staff = models.ForeignKey("hr.Staff", null=True, blank=True, on_delete=models.CASCADE, related_name="gate_passes")
    reason = models.CharField(max_length=200)
    valid_from = models.DateTimeField(default=timezone.now)
    valid_until = models.DateTimeField()
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    exeat = models.OneToOneField("boarding.Exeat", null=True, blank=True, on_delete=models.CASCADE, related_name="gate_pass")
    status = models.CharField(max_length=10, choices=STATUS, default="ISSUED")
    out_at = models.DateTimeField(null=True, blank=True)
    back_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-valid_from"]

    def __str__(self):
        who = self.student or self.staff
        return f"Gate pass {self.pk}: {who}"

    @property
    def is_valid_now(self):
        now = timezone.now()
        return self.status in ("ISSUED", "OUT") and self.valid_from <= now <= self.valid_until


class AuthorizedPickup(models.Model):
    """People allowed to collect a (kindergarten) child, with photo for checking at the gate or bus."""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="authorized_pickups")
    name = models.CharField(max_length=120)
    relationship = models.CharField(max_length=40)
    phone = models.CharField(max_length=20)
    id_number = models.CharField("ID number", max_length=20)
    photo = models.ImageField(upload_to="pickups/")
    active = models.BooleanField(default=True)
    added_on = models.DateField(default=timezone.localdate)

    def __str__(self):
        return f"{self.name} ({self.relationship}) for {self.student.first_name}"


class PickupRelease(models.Model):
    """Every time a child is handed over to an adult, at the gate or off the bus."""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="releases")
    pickup = models.ForeignKey(AuthorizedPickup, on_delete=models.PROTECT)
    released_at = models.DateTimeField(default=timezone.now)
    place = models.CharField(max_length=10, choices=[("GATE", "School gate"), ("BUS", "Bus stop")], default="GATE")
    released_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-released_at"]

    def __str__(self):
        return f"{self.student} released to {self.pickup.name}"

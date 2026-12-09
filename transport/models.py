from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.models import Term
from students.models import Student


class Vehicle(models.Model):
    reg_no = models.CharField("Registration", max_length=15, unique=True)
    make_model = models.CharField(max_length=60)
    capacity = models.PositiveSmallIntegerField()
    insurer = models.CharField(max_length=80, blank=True)
    insurance_expiry = models.DateField(null=True, blank=True)
    inspection_expiry = models.DateField("NTSA inspection expiry", null=True, blank=True)
    odometer_km = models.PositiveIntegerField(default=0)
    last_service_date = models.DateField(null=True, blank=True)
    last_service_km = models.PositiveIntegerField(default=0)
    service_interval_km = models.PositiveIntegerField(default=5000)
    active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.reg_no} ({self.make_model})"

    @property
    def next_service_km(self):
        return self.last_service_km + self.service_interval_km

    @property
    def service_due(self):
        return self.odometer_km >= self.next_service_km - 300


class Route(models.Model):
    name = models.CharField(max_length=80, unique=True)
    vehicle = models.ForeignKey(Vehicle, null=True, blank=True, on_delete=models.SET_NULL, related_name="routes")
    driver = models.ForeignKey("hr.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="driven_routes",
                               limit_choices_to={"job_title": "driver"})
    attendant = models.ForeignKey("hr.Staff", null=True, blank=True, on_delete=models.SET_NULL, related_name="attended_routes",
                                  limit_choices_to={"job_title": "attendant"})
    attendant_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="bus_routes", help_text="Login used on the bus to check students in")
    fee_two_way = models.DecimalField("Term fee, two-way", max_digits=10, decimal_places=2)
    fee_one_way = models.DecimalField("Term fee, one-way", max_digits=10, decimal_places=2)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Stop(models.Model):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    name = models.CharField(max_length=80)
    order = models.PositiveSmallIntegerField()
    morning_time = models.TimeField(null=True, blank=True)
    evening_time = models.TimeField(null=True, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    class Meta:
        ordering = ["route", "order"]

    def __str__(self):
        return f"{self.route}: {self.name}"


class StudentTransport(models.Model):
    SERVICE = [("TWO_WAY", "Two-way"), ("AM", "One-way, morning only"), ("PM", "One-way, evening only")]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="transport")
    route = models.ForeignKey(Route, on_delete=models.PROTECT, related_name="riders")
    stop = models.ForeignKey(Stop, on_delete=models.PROTECT)
    service = models.CharField(max_length=7, choices=SERVICE, default="TWO_WAY")
    active = models.BooleanField(default=True)
    start = models.DateField(default=timezone.localdate)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student"], condition=Q(active=True), name="one_active_route")]

    def __str__(self):
        return f"{self.student} — {self.route} @ {self.stop.name} ({self.get_service_display()})"

    @property
    def term_fee(self):
        return self.route.fee_two_way if self.service == "TWO_WAY" else self.route.fee_one_way

    def rides(self, run):
        return self.service == "TWO_WAY" or self.service == run


class BusTrip(models.Model):
    RUNS = [("AM", "Morning"), ("PM", "Evening")]
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="trips")
    date = models.DateField(default=timezone.localdate)
    run = models.CharField(max_length=2, choices=RUNS)
    vehicle = models.ForeignKey(Vehicle, null=True, blank=True, on_delete=models.SET_NULL)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    odometer_start = models.PositiveIntegerField(null=True, blank=True)
    odometer_end = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = [("route", "date", "run")]
        ordering = ["-date", "run"]

    def __str__(self):
        return f"{self.route} {self.date} {self.get_run_display()}"


class BusCheck(models.Model):
    EVENTS = [("BOARDED", "Boarded"), ("DROPPED", "Dropped off"), ("NO_SHOW", "Did not board"),
              ("HELD", "Held — no authorised pickup")]
    trip = models.ForeignKey(BusTrip, on_delete=models.CASCADE, related_name="checks")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="bus_checks")
    event = models.CharField(max_length=8, choices=EVENTS)
    at = models.DateTimeField(default=timezone.now)
    released_to = models.ForeignKey("gate.AuthorizedPickup", null=True, blank=True, on_delete=models.SET_NULL)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    sms_sent = models.BooleanField(default=False)

    class Meta:
        unique_together = [("trip", "student", "event")]
        ordering = ["at"]

    def __str__(self):
        return f"{self.student} {self.event} {self.trip}"


class FuelLog(models.Model):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="fuel_logs")
    date = models.DateField(default=timezone.localdate)
    litres = models.DecimalField(max_digits=7, decimal_places=2)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    odometer_km = models.PositiveIntegerField()
    station = models.CharField(max_length=80, blank=True)
    paid_from = models.ForeignKey("finance.Account", on_delete=models.PROTECT, limit_choices_to={"is_cash": True})
    reference = models.CharField(max_length=40, blank=True)
    posted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.vehicle.reg_no} {self.date} {self.litres}L"


class MaintenanceLog(models.Model):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="maintenance_logs")
    date = models.DateField(default=timezone.localdate)
    kind = models.CharField(max_length=10, choices=[("SERVICE", "Routine service"), ("REPAIR", "Repair"),
                                                    ("TYRES", "Tyres"), ("INSPECTION", "Inspection"), ("OTHER", "Other")])
    description = models.CharField(max_length=200)
    garage = models.CharField(max_length=80, blank=True)
    odometer_km = models.PositiveIntegerField()
    cost = models.DecimalField(max_digits=10, decimal_places=2)
    paid_from = models.ForeignKey("finance.Account", on_delete=models.PROTECT, limit_choices_to={"is_cash": True})
    posted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.vehicle.reg_no} {self.date} {self.description}"


class SchoolTrip(models.Model):
    """Trips and tours (academic, sports, educational) with a passenger list."""
    name = models.CharField(max_length=120)
    destination = models.CharField(max_length=120)
    depart_at = models.DateTimeField()
    return_at = models.DateTimeField()
    vehicles = models.ManyToManyField(Vehicle, blank=True)
    teacher_in_charge = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    cost_per_student = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    students = models.ManyToManyField(Student, through="TripPassenger", blank=True)
    staff = models.ManyToManyField("hr.Staff", blank=True)

    class Meta:
        ordering = ["-depart_at"]

    def __str__(self):
        return f"{self.name} ({self.depart_at:%d %b %Y})"


class TripPassenger(models.Model):
    trip = models.ForeignKey(SchoolTrip, on_delete=models.CASCADE, related_name="passengers")
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    consent_received = models.BooleanField(default=False)
    paid = models.BooleanField(default=False)
    boarded_out = models.BooleanField(default=False)
    boarded_back = models.BooleanField(default=False)

    class Meta:
        unique_together = [("trip", "student")]

    def __str__(self):
        return f"{self.student} on {self.trip}"


class GpsPing(models.Model):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="pings")
    recorded_at = models.DateTimeField(db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    speed_kmh = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)

    class Meta:
        ordering = ["-recorded_at"]

    def __str__(self):
        return f"{self.vehicle.reg_no} {self.recorded_at:%H:%M:%S}"

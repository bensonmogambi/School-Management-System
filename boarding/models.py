from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone

from core.models import Institution, Term
from students.models import Student


class Dorm(models.Model):
    name = models.CharField(max_length=60)
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="dorms")
    gender = models.CharField(max_length=1, choices=[("F", "Girls"), ("M", "Boys")])
    matron = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="dorms", help_text="Matron / patron in charge")

    class Meta:
        ordering = ["institution__order", "name"]

    def __str__(self):
        return self.name

    @property
    def capacity(self):
        return self.beds.count()

    def occupants(self):
        return Student.objects.filter(bed_allocations__bed__dorm=self, bed_allocations__active=True)


class Bed(models.Model):
    dorm = models.ForeignKey(Dorm, on_delete=models.CASCADE, related_name="beds")
    number = models.CharField(max_length=10)
    position = models.CharField(max_length=6, choices=[("SINGLE", "Single"), ("UPPER", "Upper bunk"), ("LOWER", "Lower bunk")],
                                default="SINGLE")

    class Meta:
        unique_together = [("dorm", "number")]
        ordering = ["dorm", "number"]

    def __str__(self):
        return f"{self.dorm} bed {self.number}"


class BedAllocation(models.Model):
    bed = models.ForeignKey(Bed, on_delete=models.CASCADE, related_name="allocations")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="bed_allocations")
    start = models.DateField(default=timezone.localdate)
    end = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["bed"], condition=Q(active=True), name="one_student_per_bed"),
            models.UniqueConstraint(fields=["student"], condition=Q(active=True), name="one_bed_per_student"),
        ]

    def __str__(self):
        return f"{self.student} → {self.bed}"

    def clean(self):
        if self.student_id and not self.student.is_boarder:
            raise ValidationError("Only boarders can be given a bed.")
        if self.student_id and self.bed_id and self.student.gender != self.bed.dorm.gender:
            raise ValidationError("Student's gender does not match the dorm.")


class Exeat(models.Model):
    KIND = [("EXEAT", "Exeat (overnight / home)"), ("OUTING", "Outing (same day)")]
    STATUS = [("REQUESTED", "Requested"), ("APPROVED", "Approved"), ("OUT", "Out of school"), ("RETURNED", "Returned"),
              ("REJECTED", "Rejected")]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="exeats")
    kind = models.CharField(max_length=6, choices=KIND, default="EXEAT")
    reason = models.CharField(max_length=200)
    leave_at = models.DateTimeField()
    return_by = models.DateTimeField()
    escort_name = models.CharField(max_length=120, blank=True)
    escort_phone = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="REQUESTED")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    left_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-leave_at"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.student} {self.leave_at:%d %b}"

    @property
    def overdue(self):
        return self.status == "OUT" and timezone.now() > self.return_by


class VisitingDay(models.Model):
    date = models.DateField()
    institutions = models.ManyToManyField(Institution)
    starts = models.TimeField()
    ends = models.TimeField()
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"Visiting day {self.date}"


class Visit(models.Model):
    visiting_day = models.ForeignKey(VisitingDay, on_delete=models.CASCADE, related_name="visits")
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    visitor_name = models.CharField(max_length=120)
    relationship = models.CharField(max_length=40)
    id_number = models.CharField(max_length=20, blank=True)
    time_in = models.TimeField(default=timezone.localtime)
    time_out = models.TimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.visitor_name} → {self.student}"


class TravelList(models.Model):
    KIND = [("OPENING", "Opening day"), ("CLOSING", "Closing day"), ("HALF_TERM", "Half term")]
    term = models.ForeignKey(Term, on_delete=models.CASCADE)
    kind = models.CharField(max_length=10, choices=KIND)
    date = models.DateField()
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE)

    class Meta:
        unique_together = [("term", "kind", "institution")]

    def __str__(self):
        return f"{self.get_kind_display()} {self.institution} {self.date}"


class TravelListEntry(models.Model):
    MODES = [("PARENT", "Picked up / dropped by parent"), ("SCHOOL_BUS", "School bus"), ("PUBLIC", "Public transport"),
             ("ESCORTED", "Escorted by staff")]
    travel_list = models.ForeignKey(TravelList, on_delete=models.CASCADE, related_name="entries")
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    mode = models.CharField(max_length=10, choices=MODES)
    destination = models.CharField(max_length=120, blank=True)
    bus_route = models.ForeignKey("transport.Route", null=True, blank=True, on_delete=models.SET_NULL)
    fare = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    checked = models.BooleanField(default=False, help_text="Left (closing) or arrived (opening)")
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("travel_list", "student")]

    def __str__(self):
        return f"{self.student} {self.get_mode_display()}"


class PocketMoneyAccount(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="pocket_money")
    daily_limit = models.DecimalField(max_digits=8, decimal_places=2, default=200)
    frozen = models.BooleanField(default=False)

    def __str__(self):
        return f"Pocket money {self.student}"

    @property
    def balance(self):
        dep = self.transactions.filter(kind="DEPOSIT").aggregate(t=Sum("amount"))["t"] or Decimal("0")
        wd = self.transactions.filter(kind="WITHDRAWAL").aggregate(t=Sum("amount"))["t"] or Decimal("0")
        return dep - wd

    def spent_today(self):
        return self.transactions.filter(kind="WITHDRAWAL", date__date=timezone.localdate()).aggregate(
            t=Sum("amount"))["t"] or Decimal("0")


class PocketMoneyTransaction(models.Model):
    account = models.ForeignKey(PocketMoneyAccount, on_delete=models.CASCADE, related_name="transactions")
    date = models.DateTimeField(default=timezone.now)
    kind = models.CharField(max_length=10, choices=[("DEPOSIT", "Deposit"), ("WITHDRAWAL", "Withdrawal / canteen")])
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    description = models.CharField(max_length=120, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    posted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.account.student} {self.kind} {self.amount}"

    def clean(self):
        if self.amount is None or self.amount <= 0:
            raise ValidationError("Amount must be positive.")
        if self.kind == "WITHDRAWAL" and not self.pk and self.account_id:
            acct = self.account
            if acct.frozen:
                raise ValidationError("This pocket money account is frozen.")
            if self.amount > acct.balance:
                raise ValidationError(f"Insufficient balance ({acct.balance}).")
            if acct.spent_today() + self.amount > acct.daily_limit:
                raise ValidationError(f"Daily limit of {acct.daily_limit} would be exceeded.")

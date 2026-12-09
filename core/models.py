import secrets

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class Role(models.TextChoices):
    DIRECTOR = "DIRECTOR", "Director"
    PRINCIPAL = "PRINCIPAL", "Principal"
    DEPUTY = "DEPUTY", "Deputy Principal"
    BURSAR = "BURSAR", "Accountant / Bursar"
    HR = "HR", "HR Officer"
    TEACHER = "TEACHER", "Teacher"
    MATRON = "MATRON", "Matron / Patron"
    GATE = "GATE", "Gate Staff"
    TRANSPORT = "TRANSPORT", "Transport Staff"
    NURSE = "NURSE", "Nurse (Sick Bay)"
    STORE = "STORE", "Storekeeper"
    LIBRARIAN = "LIBRARIAN", "Librarian"
    PARENT = "PARENT", "Parent / Guardian"
    ADMIN = "ADMIN", "System Administrator"


# Roles that see every institution. Everyone else is limited to their own institution.
SCHOOL_WIDE_ROLES = {Role.DIRECTOR, Role.PRINCIPAL, Role.BURSAR, Role.HR, Role.ADMIN, Role.TRANSPORT,
                     Role.GATE, Role.STORE, Role.LIBRARIAN, Role.NURSE}


class Curriculum(models.TextChoices):
    CBC = "CBC", "CBC (rubric levels)"
    K844 = "844", "8-4-4"


class Institution(models.Model):
    code = models.CharField(max_length=10, unique=True)  # KG, JSS, GHS
    name = models.CharField(max_length=120)
    curriculum = models.CharField(max_length=5, choices=Curriculum.choices, default=Curriculum.CBC)
    grading_scale = models.ForeignKey("GradingScale", null=True, blank=True, on_delete=models.SET_NULL)
    deputy = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="deputy_of",
                               limit_choices_to={"role": Role.DEPUTY})
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.TEACHER)
    institution = models.ForeignKey(Institution, null=True, blank=True, on_delete=models.SET_NULL,
                                    help_text="Required for deputies, teachers and matrons. Leave blank for school-wide roles.")
    phone = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def is_school_wide(self):
        return self.role in SCHOOL_WIDE_ROLES or self.is_superuser

    def has_role(self, *roles):
        return self.is_superuser or self.role in roles


class AcademicYear(models.Model):
    year = models.PositiveIntegerField(unique=True)
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ["-year"]

    def __str__(self):
        return str(self.year)

    def save(self, *args, **kwargs):
        if self.is_current:
            AcademicYear.objects.exclude(pk=self.pk).update(is_current=False)
        super().save(*args, **kwargs)


class Term(models.Model):
    year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="terms")
    number = models.PositiveSmallIntegerField(choices=[(1, "Term 1"), (2, "Term 2"), (3, "Term 3")])
    opens = models.DateField()
    closes = models.DateField()
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ["-year__year", "-number"]
        unique_together = [("year", "number")]

    def __str__(self):
        return f"{self.year} Term {self.number}"

    def save(self, *args, **kwargs):
        if self.is_current:
            Term.objects.exclude(pk=self.pk).update(is_current=False)
        super().save(*args, **kwargs)

    @classmethod
    def current(cls):
        return cls.objects.filter(is_current=True).first()


class GradingScale(models.Model):
    name = models.CharField(max_length=80)
    curriculum = models.CharField(max_length=5, choices=Curriculum.choices)

    def __str__(self):
        return self.name

    def band_for(self, score):
        if score is None:
            return None
        for band in self.bands.all():
            if band.min_score <= score <= band.max_score:
                return band
        return None


class GradeBand(models.Model):
    scale = models.ForeignKey(GradingScale, on_delete=models.CASCADE, related_name="bands")
    label = models.CharField(max_length=10)  # e.g. EE1, ME, A-
    description = models.CharField(max_length=80, blank=True)  # e.g. Exceeding Expectations
    min_score = models.DecimalField(max_digits=5, decimal_places=2)
    max_score = models.DecimalField(max_digits=5, decimal_places=2)
    points = models.DecimalField(max_digits=4, decimal_places=1, default=0)

    class Meta:
        ordering = ["-min_score"]

    def __str__(self):
        return f"{self.label} ({self.min_score}-{self.max_score})"


class AuditLog(models.Model):
    ACTIONS = [("create", "Create"), ("update", "Update"), ("delete", "Delete"), ("login", "Login"),
               ("view", "View sensitive"), ("export", "Export")]
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=10, choices=ACTIONS)
    model = models.CharField(max_length=100)
    object_id = models.CharField(max_length=64, blank=True)
    object_repr = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.timestamp:%Y-%m-%d %H:%M} {self.user} {self.action} {self.model} {self.object_repr}"


class SmsMessage(models.Model):
    STATUS = [("queued", "Queued"), ("sent", "Sent"), ("failed", "Failed")]
    created = models.DateTimeField(auto_now_add=True)
    to = models.CharField(max_length=20)
    body = models.TextField()
    purpose = models.CharField(max_length=40, blank=True)  # absence, fee_balance, bus, ...
    status = models.CharField(max_length=10, choices=STATUS, default="queued")
    provider_ref = models.CharField(max_length=100, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.to}: {self.body[:40]}"


class Notification(models.Model):
    """In-app notification for portal users (parents and staff)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    created = models.DateTimeField(auto_now_add=True)
    title = models.CharField(max_length=120)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=255, blank=True)
    read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.title


class DataRetentionPolicy(models.Model):
    """Kenya Data Protection Act, 2019: how long each record type is kept after a student or staff member leaves."""
    record_type = models.CharField(max_length=80, unique=True)
    retain_years = models.PositiveSmallIntegerField()
    action = models.CharField(max_length=20, choices=[("anonymise", "Anonymise"), ("delete", "Delete"), ("archive", "Archive")],
                              default="anonymise")
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = "data retention policies"

    def __str__(self):
        return f"{self.record_type}: {self.retain_years} years"


class Device(models.Model):
    """External device that posts data: biometric clock or GPS tracker."""
    KINDS = [("biometric", "Biometric clock"), ("gps", "GPS tracker")]
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=KINDS)
    token = models.CharField(max_length=64, unique=True, editable=False)
    active = models.BooleanField(default=True)
    vehicle = models.ForeignKey("transport.Vehicle", null=True, blank=True, on_delete=models.SET_NULL)

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = secrets.token_hex(24)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.get_kind_display()})"


class SchoolSetting(models.Model):
    """Key/value settings editable by the administrator (approval limits, SMS templates, etc)."""
    key = models.CharField(max_length=80, unique=True)
    value = models.TextField()
    description = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return self.key

    @classmethod
    def get(cls, key, default=None):
        obj = cls.objects.filter(key=key).first()
        return obj.value if obj else default

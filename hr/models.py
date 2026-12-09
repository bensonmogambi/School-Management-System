import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import Institution


class Staff(models.Model):
    class Category(models.TextChoices):
        TEACHER = "TEACHER", "Teacher"
        SUBORDINATE = "SUBORDINATE", "Subordinate worker"
        ADMIN = "ADMIN", "Administration"

    class Employer(models.TextChoices):
        TSC = "TSC", "TSC (paid by TSC)"
        BOM = "BOM", "BOM / school"

    JOB_TITLES = [
        ("teacher", "Teacher"), ("cook", "Cook"), ("cleaner", "Cleaner"), ("guard", "Guard"), ("driver", "Driver"),
        ("attendant", "Bus attendant"), ("groundsman", "Groundsman"), ("matron", "Matron / Patron"),
        ("nurse", "Nurse"), ("storekeeper", "Storekeeper"), ("librarian", "Librarian"), ("bursar", "Bursar / Accountant"),
        ("secretary", "Secretary"), ("lab_tech", "Lab technician"), ("other", "Other"),
    ]

    staff_no = models.CharField(max_length=20, unique=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="staff", help_text="Login account, if this person uses the system")
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60)
    gender = models.CharField(max_length=1, choices=[("F", "Female"), ("M", "Male")])
    photo = models.ImageField(upload_to="staff/", blank=True)
    category = models.CharField(max_length=12, choices=Category.choices)
    employer = models.CharField(max_length=3, choices=Employer.choices, default=Employer.BOM)
    job_title = models.CharField(max_length=20, choices=JOB_TITLES)
    institution = models.ForeignKey(Institution, null=True, blank=True, on_delete=models.SET_NULL)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    id_number = models.CharField("National ID", max_length=20, blank=True)
    kra_pin = models.CharField("KRA PIN", max_length=20, blank=True)
    nssf_no = models.CharField("NSSF no.", max_length=20, blank=True)
    shif_no = models.CharField("SHIF / SHA no.", max_length=20, blank=True)
    tsc_no = models.CharField("TSC number", max_length=20, blank=True)
    bank_name = models.CharField(max_length=60, blank=True)
    bank_account = models.CharField(max_length=40, blank=True)
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                       help_text="Monthly basic pay from the school. Zero for TSC-paid teachers.")
    date_joined = models.DateField(default=timezone.localdate)
    active = models.BooleanField(default=True)
    clock_pin = models.CharField(max_length=128, blank=True, help_text="Hashed PIN for the clock-in kiosk")
    qr_token = models.CharField(max_length=40, unique=True, editable=False)
    biometric_id = models.CharField(max_length=30, blank=True, help_text="Enrolment ID on the biometric clock")

    class Meta:
        ordering = ["last_name", "first_name"]
        verbose_name_plural = "staff"

    def save(self, *args, **kwargs):
        if not self.qr_token:
            self.qr_token = secrets.token_urlsafe(18)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.staff_no})"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def on_school_payroll(self):
        return self.employer == self.Employer.BOM and self.active


class StaffDocument(models.Model):
    TYPES = [
        ("TSC", "TSC registration"), ("CERT", "Academic / professional certificate"), ("GOOD_CONDUCT", "Certificate of good conduct"),
        ("LICENCE", "Driving licence"), ("PSV", "PSV badge"), ("MEDICAL", "Medical / food handler certificate"),
        ("CONTRACT", "Employment contract"), ("OTHER", "Other"),
    ]
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=15, choices=TYPES)
    number = models.CharField(max_length=60, blank=True)
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    file = models.FileField(upload_to="staff_docs/", blank=True)

    class Meta:
        ordering = ["expires_on"]

    def __str__(self):
        return f"{self.staff.full_name}: {self.get_doc_type_display()}"

    @property
    def days_to_expiry(self):
        if not self.expires_on:
            return None
        return (self.expires_on - timezone.localdate()).days


class StaffAttendance(models.Model):
    METHODS = [("BIOMETRIC", "Biometric"), ("QR", "QR code"), ("PIN", "PIN"), ("MANUAL", "Manual entry")]
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="attendance")
    date = models.DateField(default=timezone.localdate, db_index=True)
    clock_in = models.DateTimeField(null=True, blank=True)
    clock_out = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=10, choices=METHODS)
    device = models.ForeignKey("core.Device", null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        unique_together = [("staff", "date")]
        ordering = ["-date"]
        verbose_name_plural = "staff attendance"

    def __str__(self):
        return f"{self.staff.full_name} {self.date}"


class StatutorySetting(models.Model):
    """Configurable statutory rates. Check them against KRA, NSSF and SHA notices before each payroll year."""
    key = models.CharField(max_length=40, unique=True)
    value = models.DecimalField(max_digits=14, decimal_places=4)
    description = models.CharField(max_length=200)

    def __str__(self):
        return f"{self.key} = {self.value}"

    @classmethod
    def get(cls, key, default="0"):
        obj = cls.objects.filter(key=key).first()
        return obj.value if obj else Decimal(default)


class TaxBand(models.Model):
    """Monthly PAYE bands. upper = blank for the top band."""
    lower = models.DecimalField(max_digits=12, decimal_places=2)
    upper = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=5, decimal_places=2, help_text="Percent")

    class Meta:
        ordering = ["lower"]

    def __str__(self):
        return f"{self.lower}–{self.upper or '∞'} @ {self.rate}%"


class PayItem(models.Model):
    """Recurring allowance or deduction for a staff member."""
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="pay_items")
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=10, choices=[("EARNING", "Allowance / earning"), ("DEDUCTION", "Deduction")])
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    taxable = models.BooleanField(default=True, help_text="Earnings only")
    active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.staff.full_name} {self.name} {self.amount}"


class PayrollRun(models.Model):
    STATUS = [("DRAFT", "Draft"), ("APPROVED", "Approved"), ("POSTED", "Posted to ledger")]
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=10, choices=STATUS, default="DRAFT")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("year", "month")]
        ordering = ["-year", "-month"]

    def __str__(self):
        return f"Payroll {self.year}-{self.month:02d}"


class Payslip(models.Model):
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="payslips")
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name="payslips")
    basic = models.DecimalField(max_digits=12, decimal_places=2)
    allowances = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    non_taxable = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gross = models.DecimalField(max_digits=12, decimal_places=2)
    nssf = models.DecimalField(max_digits=12, decimal_places=2)
    shif = models.DecimalField(max_digits=12, decimal_places=2)
    housing_levy = models.DecimalField(max_digits=12, decimal_places=2)
    taxable_pay = models.DecimalField(max_digits=12, decimal_places=2)
    paye_before_relief = models.DecimalField(max_digits=12, decimal_places=2)
    personal_relief = models.DecimalField(max_digits=12, decimal_places=2)
    paye = models.DecimalField(max_digits=12, decimal_places=2)
    other_deductions = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    net = models.DecimalField(max_digits=12, decimal_places=2)
    employer_nssf = models.DecimalField(max_digits=12, decimal_places=2)
    employer_housing_levy = models.DecimalField(max_digits=12, decimal_places=2)
    lines = models.JSONField(default=list, help_text="Itemised allowances and deductions")

    class Meta:
        unique_together = [("run", "staff")]

    def __str__(self):
        return f"{self.staff.full_name} {self.run}"


class LeaveType(models.Model):
    name = models.CharField(max_length=60, unique=True)
    days_per_year = models.PositiveSmallIntegerField()
    paid = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class LeaveRequest(models.Model):
    STATUS = [("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected"), ("CANCELLED", "Cancelled")]
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT)
    start = models.DateField()
    end = models.DateField()
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="PENDING")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start"]

    def __str__(self):
        return f"{self.staff.full_name} {self.leave_type} {self.start}–{self.end}"

    @property
    def days(self):
        """Working days (Mon–Fri) in the range."""
        import datetime
        d, n = self.start, 0
        while d <= self.end:
            if d.weekday() < 5:
                n += 1
            d += datetime.timedelta(days=1)
        return n


class Appraisal(models.Model):
    RATING = [(1, "1 – Below expectations"), (2, "2 – Needs improvement"), (3, "3 – Meets expectations"),
              (4, "4 – Exceeds expectations"), (5, "5 – Outstanding")]
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="appraisals")
    period = models.CharField(max_length=40, help_text="e.g. 2026 Term 2 or 2026")
    appraiser = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    targets = models.TextField(help_text="Targets agreed at the start of the period")
    self_rating = models.PositiveSmallIntegerField(choices=RATING, null=True, blank=True)
    self_comment = models.TextField(blank=True)
    appraiser_rating = models.PositiveSmallIntegerField(choices=RATING, null=True, blank=True)
    strengths = models.TextField(blank=True)
    areas_to_improve = models.TextField(blank=True)
    agreed_actions = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=[("OPEN", "Open"), ("COMPLETE", "Complete")], default="OPEN")
    completed_on = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = [("staff", "period")]

    def __str__(self):
        return f"{self.staff.full_name} {self.period}"

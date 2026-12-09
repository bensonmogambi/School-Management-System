from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from core.models import Institution, Term
from students.models import Grade, Student


class FeeItem(models.Model):
    """A vote head on the fee structure."""
    class Category(models.TextChoices):
        TUITION = "TUITION", "Tuition"
        BOARDING = "BOARDING", "Boarding"
        TRANSPORT = "TRANSPORT", "Transport"
        OTHER = "OTHER", "Other"

    name = models.CharField(max_length=80, unique=True)
    category = models.CharField(max_length=10, choices=Category.choices, default=Category.TUITION)
    income_account = models.ForeignKey("finance.Account", null=True, blank=True, on_delete=models.SET_NULL,
                                       limit_choices_to={"type": "INCOME"})

    def __str__(self):
        return self.name


class FeeStructure(models.Model):
    RESIDENCE = [("ALL", "Day and boarding"), ("DAY", "Day scholars"), ("BOARDER", "Boarders")]
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE)
    grade = models.ForeignKey(Grade, null=True, blank=True, on_delete=models.CASCADE, help_text="Blank = all grades")
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name="fee_structures")
    residence = models.CharField(max_length=8, choices=RESIDENCE, default="ALL")
    due_date = models.DateField()

    class Meta:
        unique_together = [("institution", "grade", "term", "residence")]
        ordering = ["-term__year__year", "-term__number", "institution__order"]

    def __str__(self):
        return f"{self.institution} {self.grade or 'all grades'} {self.get_residence_display()} {self.term}"

    @property
    def total(self):
        return self.lines.aggregate(t=Sum("amount"))["t"] or Decimal("0")


class FeeStructureLine(models.Model):
    structure = models.ForeignKey(FeeStructure, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(FeeItem, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.item}: {self.amount}"


class Invoice(models.Model):
    number = models.CharField(max_length=20, unique=True)
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="invoices")
    term = models.ForeignKey(Term, on_delete=models.PROTECT)
    issued_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    posted = models.BooleanField(default=False, help_text="Posted to the ledger")

    class Meta:
        ordering = ["-issued_on", "-number"]
        unique_together = [("student", "term")]

    def __str__(self):
        return f"{self.number} {self.student.admission_no} {self.term}"

    @property
    def gross(self):
        return self.lines.filter(amount__gt=0).aggregate(t=Sum("amount"))["t"] or Decimal("0")

    @property
    def waivers(self):
        return -(self.lines.filter(amount__lt=0).aggregate(t=Sum("amount"))["t"] or Decimal("0"))

    @property
    def total(self):
        return self.lines.aggregate(t=Sum("amount"))["t"] or Decimal("0")


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(FeeItem, on_delete=models.PROTECT)
    description = models.CharField(max_length=160, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, help_text="Negative for scholarship waivers")
    scholarship = models.ForeignKey("Scholarship", null=True, blank=True, on_delete=models.SET_NULL)
    route = models.ForeignKey("transport.Route", null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return f"{self.description or self.item}: {self.amount}"


class Payment(models.Model):
    class Method(models.TextChoices):
        MPESA = "MPESA", "M-Pesa"
        BANK = "BANK", "Bank deposit"
        CASH = "CASH", "Cash"
        CHEQUE = "CHEQUE", "Cheque"

    receipt_no = models.CharField(max_length=20, unique=True)
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="payments")
    date = models.DateField(default=timezone.localdate)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=6, choices=Method.choices)
    reference = models.CharField(max_length=40, unique=True, help_text="M-Pesa code, bank slip or cheque number")
    payer = models.CharField(max_length=120, blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    posted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date", "-receipt_no"]

    def __str__(self):
        return f"{self.receipt_no} {self.student.admission_no} {self.amount}"


class MpesaTransaction(models.Model):
    """Every Paybill confirmation from Safaricom, matched or not."""
    trans_id = models.CharField(max_length=30, unique=True)
    trans_time = models.DateTimeField(null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    bill_ref = models.CharField("Account number entered", max_length=40, blank=True)
    msisdn = models.CharField(max_length=20, blank=True)
    payer_name = models.CharField(max_length=120, blank=True)
    raw = models.JSONField(default=dict)
    received = models.DateTimeField(auto_now_add=True)
    student = models.ForeignKey(Student, null=True, blank=True, on_delete=models.SET_NULL)
    payment = models.OneToOneField(Payment, null=True, blank=True, on_delete=models.SET_NULL)
    lunch_topup = models.OneToOneField("LunchTransaction", null=True, blank=True, on_delete=models.SET_NULL, related_name="mpesa")

    class Meta:
        ordering = ["-received"]

    def __str__(self):
        return f"{self.trans_id} {self.amount} ref={self.bill_ref}"

    @property
    def matched(self):
        return self.payment_id is not None or self.lunch_topup_id is not None


class StkPushRequest(models.Model):
    """A payment prompt sent to a parent's phone from the portal."""
    created = models.DateTimeField(auto_now_add=True)
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    phone = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    checkout_request_id = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=12, default="sent")
    purpose = models.CharField(max_length=6, choices=[("FEES", "School fees"), ("LUNCH", "Lunch top-up")], default="FEES")
    result = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"STK {self.student.admission_no} {self.amount} {self.status}"


class Sponsor(models.Model):
    KIND = [("DIRECTOR", "Director"), ("SCHOOL", "School"), ("COMPANY", "Company / organisation"),
            ("INDIVIDUAL", "Individual"), ("GOVT", "Government / county")]
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=KIND, default="SCHOOL")
    contact_person = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)

    def __str__(self):
        return self.name


class ScholarshipType(models.Model):
    """Sports, Academic, Director's. Coverage and renewal rules are set per type."""
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=60)
    covers_tuition = models.BooleanField(default=True)
    covers_boarding = models.BooleanField(default=False)
    covers_transport = models.BooleanField(default=False)
    covers_other = models.BooleanField(default=False)
    default_percent = models.DecimalField(max_digits=5, decimal_places=2, default=100)
    renewal_min_average = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True,
                                              help_text="Flag for review if the term average falls below this (%).")
    renewal_max_discipline = models.PositiveSmallIntegerField(null=True, blank=True,
                                                              help_text="Flag if major/serious discipline cases in the term exceed this.")
    renewal_condition = models.TextField(blank=True, help_text="Other conditions, e.g. represents the school in sport.")
    review_every_terms = models.PositiveSmallIntegerField(default=1)

    def __str__(self):
        return self.name

    def covered_categories(self):
        cats = []
        if self.covers_tuition:
            cats.append(FeeItem.Category.TUITION)
        if self.covers_boarding:
            cats.append(FeeItem.Category.BOARDING)
        if self.covers_transport:
            cats.append(FeeItem.Category.TRANSPORT)
        if self.covers_other:
            cats.append(FeeItem.Category.OTHER)
        return cats


class Scholarship(models.Model):
    STATUS = [("ACTIVE", "Active"), ("REVIEW", "Flagged for review"), ("SUSPENDED", "Suspended"), ("ENDED", "Ended")]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="scholarships")
    type = models.ForeignKey(ScholarshipType, on_delete=models.PROTECT)
    sponsor = models.ForeignKey(Sponsor, on_delete=models.PROTECT)
    percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True,
                                  help_text="Blank = the type's default percent")
    start_term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="+")
    end_term = models.ForeignKey(Term, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=STATUS, default="ACTIVE")
    review_reason = models.TextField(blank=True)
    last_reviewed = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"{self.student} — {self.type} ({self.sponsor})"

    @property
    def effective_percent(self):
        return self.percent if self.percent is not None else self.type.default_percent

    def applies_to(self, term):
        if self.status not in ("ACTIVE", "REVIEW"):
            return False
        start = (self.start_term.year.year, self.start_term.number)
        t = (term.year.year, term.number)
        if t < start:
            return False
        if self.end_term_id and t > (self.end_term.year.year, self.end_term.number):
            return False
        return True


class LunchPrice(models.Model):
    """Daily lunch price per institution. The latest price on or before a date applies."""
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="lunch_prices")
    daily_price = models.DecimalField(max_digits=8, decimal_places=2)
    effective_from = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["institution", "-effective_from"]
        unique_together = [("institution", "effective_from")]

    def __str__(self):
        return f"{self.institution}: {self.daily_price} a day from {self.effective_from}"

    @classmethod
    def for_date(cls, institution, date):
        p = cls.objects.filter(institution=institution, effective_from__lte=date).first()
        return p.daily_price if p else None


class LunchAccount(models.Model):
    """Prepaid lunch money. Parents top up (M-Pesa or cash); each school day a meal is charged."""
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="lunch_account")

    def __str__(self):
        return f"Lunch account {self.student}"

    @property
    def balance(self):
        agg = self.transactions.aggregate(t=Sum("amount"))
        return agg["t"] or Decimal("0")


class LunchTransaction(models.Model):
    KIND = [("TOPUP", "Top-up"), ("CHARGE", "Lunch served"), ("REFUND", "Refund / reversal")]
    account = models.ForeignKey(LunchAccount, on_delete=models.CASCADE, related_name="transactions")
    date = models.DateField(default=timezone.localdate, db_index=True)
    kind = models.CharField(max_length=6, choices=KIND)
    amount = models.DecimalField(max_digits=10, decimal_places=2, help_text="Positive for top-ups, negative for meals")
    method = models.CharField(max_length=6, choices=Payment.Method.choices, blank=True)
    reference = models.CharField(max_length=40, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created = models.DateTimeField(auto_now_add=True)
    posted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["account", "date"], condition=models.Q(kind="CHARGE"), name="one_lunch_per_day"),
            models.UniqueConstraint(fields=["reference"], condition=~models.Q(reference=""), name="unique_lunch_reference"),
        ]

    def __str__(self):
        return f"{self.account.student} {self.get_kind_display()} {self.amount} {self.date}"

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from core.models import AcademicYear, Institution


class Account(models.Model):
    class Type(models.TextChoices):
        ASSET = "ASSET", "Asset"
        LIABILITY = "LIABILITY", "Liability"
        EQUITY = "EQUITY", "Equity / Fund"
        INCOME = "INCOME", "Income"
        EXPENSE = "EXPENSE", "Expense"

    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=10, choices=Type.choices)
    is_cash = models.BooleanField(default=False, help_text="Cash, bank or M-Pesa: counts in the cash flow report")
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"

    @property
    def normal_debit(self):
        return self.type in (self.Type.ASSET, self.Type.EXPENSE)

    def balance(self, start=None, end=None):
        qs = self.lines.all()
        if start:
            qs = qs.filter(entry__date__gte=start)
        if end:
            qs = qs.filter(entry__date__lte=end)
        agg = qs.aggregate(d=Sum("debit"), c=Sum("credit"))
        d, c = agg["d"] or Decimal("0"), agg["c"] or Decimal("0")
        return d - c if self.normal_debit else c - d

    @classmethod
    def by_code(cls, code):
        return cls.objects.get(code=code)


class Department(models.Model):
    name = models.CharField(max_length=80)
    institution = models.ForeignKey(Institution, null=True, blank=True, on_delete=models.SET_NULL)
    head = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return self.name


class JournalEntry(models.Model):
    date = models.DateField(default=timezone.localdate, db_index=True)
    memo = models.CharField(max_length=200)
    reference = models.CharField(max_length=60, blank=True)
    source = models.CharField(max_length=30, blank=True)  # fees, payroll, petty_cash, supplier, transport, manual
    institution = models.ForeignKey(Institution, null=True, blank=True, on_delete=models.SET_NULL)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name_plural = "journal entries"

    def __str__(self):
        return f"{self.date} {self.memo}"

    def totals(self):
        agg = self.lines.aggregate(d=Sum("debit"), c=Sum("credit"))
        return agg["d"] or Decimal("0"), agg["c"] or Decimal("0")

    def is_balanced(self):
        d, c = self.totals()
        return d == c


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    debit = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    credit = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    description = models.CharField(max_length=160, blank=True)

    def clean(self):
        if self.debit and self.credit:
            raise ValidationError("A line is either a debit or a credit, not both.")
        if self.debit < 0 or self.credit < 0:
            raise ValidationError("Amounts must be positive.")

    def __str__(self):
        return f"{self.account.code} Dr {self.debit} Cr {self.credit}"


class Budget(models.Model):
    year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE)
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="budgets")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, limit_choices_to={"type": "EXPENSE"})
    amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        unique_together = [("year", "department", "account")]

    def __str__(self):
        return f"{self.year} {self.department} {self.account.name}: {self.amount}"

    def actual(self):
        agg = JournalLine.objects.filter(
            department=self.department, account=self.account, entry__date__year=self.year.year
        ).aggregate(d=Sum("debit"), c=Sum("credit"))
        return (agg["d"] or Decimal("0")) - (agg["c"] or Decimal("0"))


class ApprovalRule(models.Model):
    """Spending at or above min_amount needs a decision from approver_role, in order of level."""
    level = models.PositiveSmallIntegerField()
    min_amount = models.DecimalField(max_digits=14, decimal_places=2)
    approver_role = models.CharField(max_length=20)

    class Meta:
        ordering = ["level"]

    def __str__(self):
        return f"Level {self.level}: ≥ {self.min_amount} → {self.approver_role}"


class SpendRequest(models.Model):
    """Approval workflow for spending. Supplier payments, petty cash and direct expenses above the limit need one."""
    STATUS = [("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected"), ("SPENT", "Spent")]
    created = models.DateTimeField(auto_now_add=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="spend_requests")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, limit_choices_to={"type": "EXPENSE"})
    status = models.CharField(max_length=10, choices=STATUS, default="PENDING")

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.description} ({self.amount}) {self.status}"

    def required_rules(self):
        return ApprovalRule.objects.filter(min_amount__lte=self.amount).order_by("level")

    def next_rule(self):
        done = set(self.decisions.filter(approved=True).values_list("level", flat=True))
        for rule in self.required_rules():
            if rule.level not in done:
                return rule
        return None


class ApprovalDecision(models.Model):
    request = models.ForeignKey(SpendRequest, on_delete=models.CASCADE, related_name="decisions")
    level = models.PositiveSmallIntegerField()
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    approved = models.BooleanField()
    comment = models.CharField(max_length=200, blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.request} L{self.level} {'approved' if self.approved else 'rejected'}"


class Supplier(models.Model):
    name = models.CharField(max_length=120)
    kra_pin = models.CharField("KRA PIN", max_length=20, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    bank_details = models.CharField(max_length=200, blank=True)
    mpesa_till_or_paybill = models.CharField(max_length=40, blank=True)

    def __str__(self):
        return self.name


class SupplierBill(models.Model):
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="bills")
    bill_no = models.CharField("Supplier invoice no.", max_length=40)
    date = models.DateField(default=timezone.localdate)
    due_on = models.DateField(null=True, blank=True)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, limit_choices_to={"type": "EXPENSE"})
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    spend_request = models.ForeignKey(SpendRequest, null=True, blank=True, on_delete=models.SET_NULL)
    posted = models.BooleanField(default=False)

    class Meta:
        unique_together = [("supplier", "bill_no")]
        ordering = ["-date"]

    def __str__(self):
        return f"{self.supplier} {self.bill_no} {self.amount}"

    def clean(self):
        from .approvals import require_approval
        require_approval(self.amount, self.spend_request, "This bill")

    @property
    def paid(self):
        return self.payments.aggregate(t=Sum("amount"))["t"] or Decimal("0")

    @property
    def outstanding(self):
        return self.amount - self.paid


class SupplierPayment(models.Model):
    bill = models.ForeignKey(SupplierBill, on_delete=models.PROTECT, related_name="payments")
    date = models.DateField(default=timezone.localdate)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    paid_from = models.ForeignKey(Account, on_delete=models.PROTECT, limit_choices_to={"is_cash": True})
    reference = models.CharField(max_length=60)
    posted = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.bill.supplier} {self.amount} {self.date}"

    def clean(self):
        if self.bill_id and self.amount and not self.pk and self.amount > self.bill.outstanding:
            raise ValidationError(f"Only {self.bill.outstanding} is outstanding on this bill.")


class PettyCashFund(models.Model):
    name = models.CharField(max_length=80)
    custodian = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, limit_choices_to={"is_cash": True})
    float_amount = models.DecimalField(max_digits=12, decimal_places=2, help_text="Imprest amount")
    voucher_limit = models.DecimalField(max_digits=12, decimal_places=2, default=5000,
                                        help_text="Single vouchers above this need an approved spend request")

    def __str__(self):
        return self.name

    def balance(self):
        return self.account.balance()


class PettyCashVoucher(models.Model):
    fund = models.ForeignKey(PettyCashFund, on_delete=models.PROTECT, related_name="vouchers")
    number = models.CharField(max_length=20, unique=True)
    date = models.DateField(default=timezone.localdate)
    payee = models.CharField(max_length=120)
    purpose = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, limit_choices_to={"type": "EXPENSE"})
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    spend_request = models.ForeignKey(SpendRequest, null=True, blank=True, on_delete=models.SET_NULL)
    posted = models.BooleanField(default=False)

    def __str__(self):
        return f"PCV {self.number} {self.payee} {self.amount}"

    def clean(self):
        from .approvals import require_approval
        if self.fund_id and self.amount:
            if not self.pk and self.amount > self.fund.balance():
                raise ValidationError(f"Petty cash balance is only {self.fund.balance()}.")
            if self.amount > self.fund.voucher_limit:
                if not self.spend_request or self.spend_request.status not in ("APPROVED", "SPENT"):
                    raise ValidationError(f"Vouchers above {self.fund.voucher_limit} need an approved spend request.")
            else:
                return
        require_approval(self.amount, self.spend_request, "This voucher")


class OtherIncome(models.Model):
    """Money in that is not school fees: donations, hire of facilities, sale of produce."""
    date = models.DateField(default=timezone.localdate)
    payer = models.CharField(max_length=120)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    income_account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+",
                                       limit_choices_to={"type": "INCOME"})
    received_into = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+",
                                      limit_choices_to={"is_cash": True})
    reference = models.CharField(max_length=60, blank=True)
    posted = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = "other income"

    def __str__(self):
        return f"{self.date} {self.payer} {self.amount}"


class DirectExpense(models.Model):
    """Money out paid directly (no supplier bill), e.g. utility payments."""
    date = models.DateField(default=timezone.localdate)
    payee = models.CharField(max_length=120)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+", limit_choices_to={"type": "EXPENSE"})
    paid_from = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+", limit_choices_to={"is_cash": True})
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    spend_request = models.ForeignKey(SpendRequest, null=True, blank=True, on_delete=models.SET_NULL)
    reference = models.CharField(max_length=60, blank=True)
    posted = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.date} {self.payee} {self.amount}"

    def clean(self):
        from .approvals import require_approval
        require_approval(self.amount, self.spend_request, "This expense")

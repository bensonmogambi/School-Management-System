from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from students.models import Student


class ItemCategory(models.TextChoices):
    FOOD = "FOOD", "Food"
    UNIFORM = "UNIFORM", "Uniforms"
    STATIONERY = "STATIONERY", "Stationery"
    LAB = "LAB", "Lab supplies"
    CLEANING = "CLEANING", "Cleaning"
    OTHER = "OTHER", "Other"


class StoreItem(models.Model):
    name = models.CharField(max_length=100, unique=True)
    category = models.CharField(max_length=10, choices=ItemCategory.choices)
    unit = models.CharField(max_length=20, help_text="kg, bag, piece, ream, litre ...")
    reorder_level = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    selling_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                        help_text="For items sold to students, e.g. uniforms")

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return f"{self.name} ({self.unit})"

    @property
    def quantity(self):
        qin = self.movements.filter(kind__in=["IN", "ADJ_UP"]).aggregate(t=Sum("quantity"))["t"] or Decimal("0")
        qout = self.movements.filter(kind__in=["OUT", "ADJ_DOWN"]).aggregate(t=Sum("quantity"))["t"] or Decimal("0")
        return qin - qout

    @property
    def below_reorder(self):
        return self.quantity <= self.reorder_level


class StockMovement(models.Model):
    KINDS = [("IN", "Received"), ("OUT", "Issued"), ("ADJ_UP", "Adjustment up"), ("ADJ_DOWN", "Adjustment down (loss, spoilage)")]
    item = models.ForeignKey(StoreItem, on_delete=models.PROTECT, related_name="movements")
    date = models.DateField(default=timezone.localdate)
    kind = models.CharField(max_length=8, choices=KINDS)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    supplier = models.ForeignKey("finance.Supplier", null=True, blank=True, on_delete=models.SET_NULL)
    issued_to = models.CharField(max_length=120, blank=True, help_text="Kitchen, Lab, department or person")
    student = models.ForeignKey(Student, null=True, blank=True, on_delete=models.SET_NULL,
                                help_text="If issued or sold to a student (e.g. uniform)")
    reference = models.CharField(max_length=40, blank=True, help_text="Delivery note, requisition no.")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.date} {self.get_kind_display()} {self.quantity} {self.item.unit} {self.item.name}"

    def clean(self):
        if self.quantity is None or self.quantity <= 0:
            raise ValidationError("Quantity must be positive.")
        if self.kind in ("OUT", "ADJ_DOWN") and not self.pk and self.item_id and self.quantity > self.item.quantity:
            raise ValidationError(f"Only {self.item.quantity} {self.item.unit} in stock.")


class Book(models.Model):
    accession_no = models.CharField(max_length=20, unique=True, help_text="One record per physical copy")
    title = models.CharField(max_length=200)
    author = models.CharField(max_length=120, blank=True)
    isbn = models.CharField(max_length=20, blank=True)
    subject = models.CharField(max_length=60, blank=True)
    shelf = models.CharField(max_length=20, blank=True)
    condition = models.CharField(max_length=10, choices=[("GOOD", "Good"), ("WORN", "Worn"), ("DAMAGED", "Damaged"),
                                                         ("LOST", "Lost")], default="GOOD")

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return f"{self.title} [{self.accession_no}]"

    @property
    def on_loan(self):
        return self.loans.filter(returned_on__isnull=True).exists()


class Loan(models.Model):
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="loans")
    student = models.ForeignKey(Student, null=True, blank=True, on_delete=models.CASCADE, related_name="loans")
    staff = models.ForeignKey("hr.Staff", null=True, blank=True, on_delete=models.CASCADE, related_name="loans")
    issued_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField()
    returned_on = models.DateField(null=True, blank=True)
    fine = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-issued_on"]

    def __str__(self):
        return f"{self.book} → {self.student or self.staff}"

    def clean(self):
        if not self.student_id and not self.staff_id:
            raise ValidationError("Choose a student or a staff borrower.")
        if not self.pk and self.book_id and self.book.on_loan:
            raise ValidationError("This copy is already on loan.")

    @property
    def overdue(self):
        return self.returned_on is None and timezone.localdate() > self.due_on

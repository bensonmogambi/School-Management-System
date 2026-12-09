from django.contrib import admin
from django.utils import timezone

from .models import Book, Loan, StockMovement, StoreItem


@admin.register(StoreItem)
class StoreItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "unit", "quantity", "reorder_level", "below_reorder", "unit_cost", "selling_price")
    list_filter = ("category",)
    search_fields = ("name",)

    def below_reorder(self, obj):
        return obj.below_reorder
    below_reorder.boolean = True


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("date", "item", "kind", "quantity", "unit_cost", "issued_to", "student", "reference", "recorded_by")
    list_filter = ("kind", "item__category", "date")
    search_fields = ("item__name", "reference", "issued_to")
    autocomplete_fields = ["student"]
    readonly_fields = ("recorded_by",)

    def save_model(self, request, obj, form, change):
        obj.recorded_by = obj.recorded_by or request.user
        super().save_model(request, obj, form, change)


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("accession_no", "title", "author", "subject", "shelf", "condition", "on_loan")
    list_filter = ("subject", "condition")
    search_fields = ("accession_no", "title", "author", "isbn")

    def on_loan(self, obj):
        return obj.on_loan
    on_loan.boolean = True


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ("book", "student", "staff", "issued_on", "due_on", "returned_on", "overdue", "fine")
    list_filter = (("returned_on", admin.EmptyFieldListFilter),)
    search_fields = ("book__title", "book__accession_no", "student__admission_no", "student__last_name")
    autocomplete_fields = ["book", "student"]
    readonly_fields = ("issued_by",)
    actions = ["mark_returned"]

    def overdue(self, obj):
        return obj.overdue
    overdue.boolean = True

    def save_model(self, request, obj, form, change):
        obj.issued_by = obj.issued_by or request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="Mark selected as returned today")
    def mark_returned(self, request, queryset):
        queryset.filter(returned_on__isnull=True).update(returned_on=timezone.localdate())

from django.contrib import admin, messages
from django.utils.html import format_html

from core.admin_mixins import ReadOnlyAdmin, ScopedAdmin

from . import services
from .models import (FeeItem, FeeStructure, FeeStructureLine, Invoice, InvoiceLine, LunchAccount, LunchPrice, LunchTransaction,
                     MpesaTransaction, Payment, Scholarship, ScholarshipType, Sponsor, StkPushRequest)


@admin.register(FeeItem)
class FeeItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "income_account")


class FeeStructureLineInline(admin.TabularInline):
    model = FeeStructureLine
    extra = 3


@admin.register(FeeStructure)
class FeeStructureAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("institution", "grade", "residence", "term", "due_date", "total")
    list_filter = ("term", "institution", "residence")
    inlines = [FeeStructureLineInline]


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0

    # Lines of a posted invoice are fixed; otherwise the role's own permissions apply.
    def has_change_permission(self, request, obj=None):
        return not (obj and obj.posted) and super().has_change_permission(request, obj)

    def has_add_permission(self, request, obj=None):
        return not (obj and obj.posted) and super().has_add_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.posted) and super().has_delete_permission(request, obj)


@admin.register(Invoice)
class InvoiceAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("number", "student", "term", "issued_on", "due_on", "gross", "waivers", "total", "posted")
    list_filter = ("term", "student__institution", "posted")
    search_fields = ("number", "student__admission_no", "student__last_name")
    autocomplete_fields = ["student"]
    readonly_fields = ("number", "posted")
    inlines = [InvoiceLineInline]

    def save_model(self, request, obj, form, change):
        if not obj.number:
            obj.number = services.next_number(Invoice, "number", "INV")
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        from finance.posting import post_invoice
        post_invoice(form.instance)


@admin.register(Payment)
class PaymentAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("receipt_no", "date", "student", "amount", "method", "reference", "posted", "receipt")
    list_filter = ("method", "date", "student__institution")
    search_fields = ("receipt_no", "reference", "student__admission_no", "student__last_name")
    autocomplete_fields = ["student"]
    readonly_fields = ("receipt_no", "received_by", "posted")
    date_hierarchy = "date"

    def has_change_permission(self, request, obj=None):
        # Posted payments are corrected by a new entry, never edited; everything still needs the role's permission.
        return (obj is None or not obj.posted) and super().has_change_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if not obj.receipt_no:
            obj.receipt_no = services.next_number(Payment, "receipt_no", "RCT")
            obj.received_by = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description="Receipt")
    def receipt(self, obj):
        return format_html('<a href="/fees/receipt/{}/" target="_blank">Print</a>', obj.pk)


@admin.register(MpesaTransaction)
class MpesaTransactionAdmin(admin.ModelAdmin):
    list_display = ("trans_id", "trans_time", "amount", "bill_ref", "msisdn", "payer_name", "student", "matched")
    list_filter = (("payment", admin.EmptyFieldListFilter), ("lunch_topup", admin.EmptyFieldListFilter))
    search_fields = ("trans_id", "bill_ref", "msisdn", "payer_name")
    autocomplete_fields = ["student"]
    fields = ("trans_id", "trans_time", "amount", "bill_ref", "msisdn", "payer_name", "student", "payment", "lunch_topup", "raw")
    readonly_fields = ("trans_id", "trans_time", "amount", "bill_ref", "msisdn", "payer_name", "payment", "lunch_topup", "raw")
    actions = ["rematch"]

    def has_add_permission(self, request):
        return False

    def matched(self, obj):
        return obj.matched
    matched.boolean = True

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.student_id and not obj.matched:
            services.match_mpesa(obj)
            messages.success(request, f"Payment receipted to {obj.student}.")

    @admin.action(description="Try matching again by account number")
    def rematch(self, request, queryset):
        n = sum(1 for t in queryset.filter(payment__isnull=True, lunch_topup__isnull=True) if services.match_mpesa(t))
        self.message_user(request, f"Matched {n} transaction(s). For the rest, pick the student and save.")


@admin.register(StkPushRequest)
class StkPushRequestAdmin(ReadOnlyAdmin):
    list_display = ("created", "student", "phone", "amount", "status")
    list_filter = ("status",)


@admin.register(Sponsor)
class SponsorAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "contact_person", "phone")
    search_fields = ("name",)


@admin.register(ScholarshipType)
class ScholarshipTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "default_percent", "covers_tuition", "covers_boarding", "covers_transport",
                    "renewal_min_average", "review_every_terms")


@admin.register(Scholarship)
class ScholarshipAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("student", "type", "sponsor", "effective_percent", "start_term", "end_term", "status", "review_reason")
    list_filter = ("status", "type", "sponsor")
    search_fields = ("student__admission_no", "student__last_name", "sponsor__name")
    autocomplete_fields = ["student"]
    actions = ["confirm_renewal", "suspend"]

    @admin.action(description="Confirm renewal (clear review flag)")
    def confirm_renewal(self, request, queryset):
        from .scholarships import confirm_renewal
        for s in queryset:
            confirm_renewal(s, request.user)
        self.message_user(request, f"Renewed {queryset.count()} scholarship(s).")

    @admin.action(description="Suspend selected scholarships")
    def suspend(self, request, queryset):
        queryset.update(status="SUSPENDED")


@admin.register(LunchPrice)
class LunchPriceAdmin(admin.ModelAdmin):
    list_display = ("institution", "daily_price", "effective_from")
    list_filter = ("institution",)


class LunchTransactionInline(admin.TabularInline):
    model = LunchTransaction
    extra = 0
    can_delete = False
    fields = ("date", "kind", "amount", "method", "reference", "recorded_by")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(LunchAccount)
class LunchAccountAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("student", "balance")
    search_fields = ("student__admission_no", "student__first_name", "student__last_name")
    autocomplete_fields = ["student"]
    inlines = [LunchTransactionInline]


@admin.register(LunchTransaction)
class LunchTransactionAdmin(ScopedAdmin):
    institution_path = "account__student__institution"
    list_display = ("date", "account", "kind", "amount", "method", "reference", "recorded_by", "posted")
    list_filter = ("kind", "method", "date")
    search_fields = ("account__student__admission_no", "reference")
    readonly_fields = ("recorded_by", "posted")

    def has_change_permission(self, request, obj=None):
        # Recorded transactions are never edited; the list still needs the role's own permission.
        return obj is None and super().has_change_permission(request, obj)

    def save_model(self, request, obj, form, change):
        obj.recorded_by = obj.recorded_by or request.user
        super().save_model(request, obj, form, change)

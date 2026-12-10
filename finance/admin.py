from decimal import Decimal

from django import forms
from django.contrib import admin

from core.admin_mixins import ReadOnlyAdmin

from .approvals import notify_next_approver
from .models import (Account, ApprovalDecision, ApprovalRule, Budget, Department, DirectExpense, JournalEntry, JournalLine,
                     OtherIncome, PettyCashFund, PettyCashVoucher, SpendRequest, Supplier, SupplierBill, SupplierPayment)


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "type", "is_cash", "active", "current_balance")
    list_filter = ("type", "is_cash", "active")
    search_fields = ("code", "name")

    @admin.display(description="Balance")
    def current_balance(self, obj):
        return f"{obj.balance():,.2f}"


class BalancedLines(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        d = c = Decimal("0")
        for f in self.forms:
            if f.cleaned_data and not f.cleaned_data.get("DELETE"):
                d += f.cleaned_data.get("debit") or 0
                c += f.cleaned_data.get("credit") or 0
        if d != c:
            raise forms.ValidationError(f"Debits ({d}) must equal credits ({c}).")
        if d == 0:
            raise forms.ValidationError("Enter at least one debit and one credit.")


class JournalLineInline(admin.TabularInline):
    model = JournalLine
    formset = BalancedLines
    extra = 2


@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    list_display = ("date", "memo", "reference", "source", "debit_total", "created_by")
    list_filter = ("source", "date")
    search_fields = ("memo", "reference")
    date_hierarchy = "date"
    inlines = [JournalLineInline]
    readonly_fields = ("created_by",)

    def has_change_permission(self, request, obj=None):
        # System-generated entries are corrected with a new reversing entry, never edited.
        return (obj is None or obj.source in ("", "manual")) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.source = obj.source or "manual"
        obj.created_by = obj.created_by or request.user
        super().save_model(request, obj, form, change)

    @admin.display(description="Amount")
    def debit_total(self, obj):
        return f"{obj.totals()[0]:,.2f}"


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "institution", "head")


@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ("year", "department", "account", "amount", "spent")
    list_filter = ("year", "department")

    def spent(self, obj):
        return f"{obj.actual():,.2f}"


@admin.register(ApprovalRule)
class ApprovalRuleAdmin(admin.ModelAdmin):
    list_display = ("level", "min_amount", "approver_role")


class DecisionInline(admin.TabularInline):
    model = ApprovalDecision
    extra = 0
    can_delete = False
    readonly_fields = ("level", "decided_by", "approved", "comment", "decided_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(SpendRequest)
class SpendRequestAdmin(admin.ModelAdmin):
    list_display = ("created", "description", "amount", "department", "requested_by", "status")
    list_filter = ("status", "department")
    readonly_fields = ("requested_by", "status")
    inlines = [DecisionInline]

    def save_model(self, request, obj, form, change):
        new = obj.pk is None
        if new:
            obj.requested_by = request.user
            if not obj.required_rules().exists():
                obj.status = "APPROVED"  # below every limit: no approval needed
        super().save_model(request, obj, form, change)
        if new and obj.status == "PENDING":
            notify_next_approver(obj)


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "kra_pin", "phone", "email")
    search_fields = ("name", "kra_pin")


class SupplierPaymentInline(admin.TabularInline):
    model = SupplierPayment
    extra = 0


@admin.register(SupplierBill)
class SupplierBillAdmin(admin.ModelAdmin):
    list_display = ("date", "supplier", "bill_no", "description", "amount", "outstanding", "due_on", "posted")
    list_filter = ("supplier", "posted")
    search_fields = ("bill_no", "supplier__name", "description")
    readonly_fields = ("posted",)
    inlines = [SupplierPaymentInline]


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(admin.ModelAdmin):
    list_display = ("date", "bill", "amount", "paid_from", "reference", "posted")
    readonly_fields = ("posted",)


@admin.register(PettyCashFund)
class PettyCashFundAdmin(admin.ModelAdmin):
    list_display = ("name", "custodian", "float_amount", "voucher_limit", "balance")


@admin.register(PettyCashVoucher)
class PettyCashVoucherAdmin(admin.ModelAdmin):
    list_display = ("number", "date", "fund", "payee", "purpose", "amount", "account", "posted")
    list_filter = ("fund", "account")
    readonly_fields = ("posted",)


@admin.register(OtherIncome)
class OtherIncomeAdmin(admin.ModelAdmin):
    list_display = ("date", "payer", "description", "amount", "income_account", "received_into", "posted")
    readonly_fields = ("posted",)


@admin.register(DirectExpense)
class DirectExpenseAdmin(admin.ModelAdmin):
    list_display = ("date", "payee", "description", "amount", "account", "paid_from", "posted")
    list_filter = ("account",)
    readonly_fields = ("posted",)


admin.site.register(ApprovalDecision, ReadOnlyAdmin)

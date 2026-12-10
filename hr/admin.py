from django import forms
from django.contrib import admin
from django.contrib.auth.hashers import make_password
from django.utils.html import format_html

from core.admin_mixins import ReadOnlyAdmin, ScopedAdmin

from .models import (Appraisal, LeaveRequest, LeaveType, PayItem, PayrollRun, Payslip, Staff, StaffAttendance,
                     StaffDocument, StatutorySetting, TaxBand)


class StaffForm(forms.ModelForm):
    new_pin = forms.CharField(required=False, max_length=6, label="Set clock-in PIN",
                              help_text="4–6 digits. Leave blank to keep the current PIN.")

    class Meta:
        model = Staff
        exclude = ("clock_pin",)

    def clean_new_pin(self):
        pin = self.cleaned_data.get("new_pin")
        if pin and (not pin.isdigit() or not 4 <= len(pin) <= 6):
            raise forms.ValidationError("PIN must be 4 to 6 digits.")
        return pin


class StaffDocumentInline(admin.TabularInline):
    model = StaffDocument
    extra = 0


class PayItemInline(admin.TabularInline):
    model = PayItem
    extra = 0


@admin.register(Staff)
class StaffAdmin(ScopedAdmin):
    form = StaffForm
    list_display = ("staff_no", "full_name", "category", "employer", "job_title", "institution", "phone", "active", "qr")
    list_filter = ("category", "employer", "job_title", "institution", "active")
    search_fields = ("staff_no", "first_name", "last_name", "tsc_no", "id_number", "phone")
    inlines = [StaffDocumentInline, PayItemInline]

    def save_model(self, request, obj, form, change):
        pin = form.cleaned_data.get("new_pin")
        if pin:
            obj.clock_pin = make_password(pin)
        super().save_model(request, obj, form, change)

    def get_list_display(self, request):
        # The badge's QR code clocks a person in, so only HR (and leadership above it) may open it.
        from core.models import Role
        from core.permissions import HR_ROLES, user_has_role
        cols = super().get_list_display(request)
        return cols if user_has_role(request.user, HR_ROLES) else tuple(c for c in cols if c != "qr")

    @admin.display(description="QR badge")
    def qr(self, obj):
        return format_html('<a href="/hr/badge/{}/" target="_blank">Badge</a>', obj.pk)


@admin.register(StaffDocument)
class StaffDocumentAdmin(admin.ModelAdmin):
    list_display = ("staff", "doc_type", "number", "expires_on", "days_left")
    list_filter = ("doc_type",)
    search_fields = ("staff__first_name", "staff__last_name", "number")

    def days_left(self, obj):
        d = obj.days_to_expiry
        if d is None:
            return "—"
        colour = "#b42318" if d < 0 else "#b54708" if d <= 30 else "inherit"
        return format_html('<span style="color:{}">{}</span>', colour, "expired" if d < 0 else f"{d} days")


@admin.register(StaffAttendance)
class StaffAttendanceAdmin(admin.ModelAdmin):
    list_display = ("date", "staff", "clock_in", "clock_out", "method")
    list_filter = ("date", "method")
    date_hierarchy = "date"


@admin.register(StatutorySetting)
class StatutorySettingAdmin(admin.ModelAdmin):
    list_display = ("key", "value", "description")


@admin.register(TaxBand)
class TaxBandAdmin(admin.ModelAdmin):
    list_display = ("lower", "upper", "rate")


class PayslipInline(admin.TabularInline):
    model = Payslip
    extra = 0
    fields = ("staff", "gross", "nssf", "shif", "housing_levy", "paye", "other_deductions", "net")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PayrollRun)
class PayrollRunAdmin(admin.ModelAdmin):
    list_display = ("__str__", "status", "created_by", "approved_by", "open_link")
    readonly_fields = ("status", "created_by", "approved_by")
    inlines = [PayslipInline]

    def save_model(self, request, obj, form, change):
        obj.created_by = obj.created_by or request.user
        super().save_model(request, obj, form, change)

    @admin.display(description="")
    def open_link(self, obj):
        return format_html('<a href="/hr/payroll/{}/">Open payroll</a>', obj.pk)


@admin.register(Payslip)
class PayslipAdmin(ReadOnlyAdmin):
    list_display = ("run", "staff", "gross", "paye", "net")
    list_filter = ("run",)


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "days_per_year", "paid")


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ("staff", "leave_type", "start", "end", "days", "status", "decided_by")
    list_filter = ("status", "leave_type")
    readonly_fields = ("decided_by",)
    actions = ["approve", "reject"]

    @admin.action(description="Approve selected")
    def approve(self, request, queryset):
        queryset.filter(status="PENDING").update(status="APPROVED", decided_by=request.user)

    @admin.action(description="Reject selected")
    def reject(self, request, queryset):
        queryset.filter(status="PENDING").update(status="REJECTED", decided_by=request.user)


@admin.register(Appraisal)
class AppraisalAdmin(admin.ModelAdmin):
    list_display = ("staff", "period", "appraiser", "self_rating", "appraiser_rating", "status")
    list_filter = ("period", "status")

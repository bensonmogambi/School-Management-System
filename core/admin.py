from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .admin_mixins import ReadOnlyAdmin
from .models import (AcademicYear, AuditLog, DataRetentionPolicy, Device, GradeBand, GradingScale, Institution,
                     Notification, SchoolSetting, SmsMessage, Term, User)
from .roles import sync_user

admin.site.site_header = "School Management System"
admin.site.site_title = "School admin"
admin.site.index_title = "Records"


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "get_full_name", "role", "institution", "phone", "is_active")
    list_filter = ("role", "institution", "is_active")
    search_fields = ("username", "first_name", "last_name", "phone", "email")
    fieldsets = BaseUserAdmin.fieldsets + (("School role", {"fields": ("role", "institution", "phone")}),)
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("School role", {"fields": ("first_name", "last_name", "role", "institution", "phone")}),)

    # Accounts that can approve spending or see everything. Only a superuser or the Director creates or edits them,
    # so an HR officer can manage the staff's logins without being able to promote anyone (or themselves).
    PROTECTED_ROLES = ("DIRECTOR", "PRINCIPAL", "ADMIN")

    def _may_manage_leaders(self, request):
        return request.user.is_superuser or request.user.role == "DIRECTOR"

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if request.user.is_superuser:
            return fieldsets
        hidden = {"is_staff", "is_superuser", "groups", "user_permissions"}  # set from the role automatically
        return [(name, {**opts, "fields": [f for f in opts["fields"] if f not in hidden]}) for name, opts in fieldsets]

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "role" and not self._may_manage_leaders(request):
            kwargs["choices"] = [(v, l) for v, l in db_field.choices if v not in self.PROTECTED_ROLES]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None):
        if obj is not None and (obj.is_superuser or obj.role in self.PROTECTED_ROLES) \
                and not self._may_manage_leaders(request):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and (obj.is_superuser or obj.role in self.PROTECTED_ROLES) \
                and not self._may_manage_leaders(request):
            return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        from .models import Role
        obj.is_staff = obj.role != Role.PARENT
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        sync_user(form.instance)


class GradeBandInline(admin.TabularInline):
    model = GradeBand
    extra = 0


@admin.register(GradingScale)
class GradingScaleAdmin(admin.ModelAdmin):
    list_display = ("name", "curriculum")
    inlines = [GradeBandInline]


@admin.register(Institution)
class InstitutionAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "curriculum", "grading_scale", "deputy")


class TermInline(admin.TabularInline):
    model = Term
    extra = 0


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ("year", "is_current")
    inlines = [TermInline]


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
    list_display = ("__str__", "opens", "closes", "is_current")
    list_filter = ("year",)


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ("timestamp", "user", "action", "model", "object_repr", "ip_address")
    list_filter = ("action", "model", "user")
    search_fields = ("object_repr", "object_id", "user__username")
    date_hierarchy = "timestamp"


@admin.register(SmsMessage)
class SmsMessageAdmin(ReadOnlyAdmin):
    list_display = ("created", "to", "purpose", "status", "body")
    list_filter = ("status", "purpose")
    search_fields = ("to", "body")
    actions = ["resend"]

    @admin.action(description="Resend selected failed messages")
    def resend(self, request, queryset):
        from .sms import send_sms
        n = 0
        for m in queryset.filter(status="failed"):
            send_sms(m.to, m.body, m.purpose)
            n += 1
        self.message_user(request, f"Resent {n} message(s).")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("created", "user", "title", "read")
    list_filter = ("read",)


@admin.register(DataRetentionPolicy)
class DataRetentionPolicyAdmin(admin.ModelAdmin):
    list_display = ("record_type", "retain_years", "action")


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "vehicle", "active", "token")
    readonly_fields = ("token",)


@admin.register(SchoolSetting)
class SchoolSettingAdmin(admin.ModelAdmin):
    list_display = ("key", "value", "description")

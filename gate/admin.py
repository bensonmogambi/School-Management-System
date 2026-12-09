from django.contrib import admin
from django.utils.html import format_html

from core.admin_mixins import ScopedAdmin

from .models import AuthorizedPickup, GatePass, PickupRelease, Visitor


@admin.register(Visitor)
class VisitorAdmin(admin.ModelAdmin):
    list_display = ("time_in", "name", "id_number", "purpose", "host", "time_out", "recorded_by")
    search_fields = ("name", "id_number", "phone", "host")
    date_hierarchy = "time_in"
    readonly_fields = ("recorded_by",)

    def save_model(self, request, obj, form, change):
        obj.recorded_by = obj.recorded_by or request.user
        super().save_model(request, obj, form, change)


@admin.register(GatePass)
class GatePassAdmin(admin.ModelAdmin):
    list_display = ("pk", "student", "staff", "reason", "valid_from", "valid_until", "status")
    list_filter = ("status",)
    autocomplete_fields = ["student"]
    readonly_fields = ("issued_by", "out_at", "back_at", "exeat")

    def save_model(self, request, obj, form, change):
        obj.issued_by = obj.issued_by or request.user
        super().save_model(request, obj, form, change)


@admin.register(AuthorizedPickup)
class AuthorizedPickupAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("photo_tag", "name", "relationship", "phone", "student", "active")
    list_filter = ("active", "student__institution")
    search_fields = ("name", "id_number", "student__admission_no", "student__first_name")
    autocomplete_fields = ["student"]

    @admin.display(description="Photo")
    def photo_tag(self, obj):
        return format_html('<img src="{}" style="height:48px;border-radius:4px">', obj.photo.url) if obj.photo else ""


@admin.register(PickupRelease)
class PickupReleaseAdmin(admin.ModelAdmin):
    list_display = ("released_at", "student", "pickup", "place", "released_by")
    list_filter = ("place",)
    date_hierarchy = "released_at"

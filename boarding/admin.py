from django.contrib import admin

from core.admin_mixins import ScopedAdmin

from . import services
from .models import (Bed, BedAllocation, Dorm, Exeat, PocketMoneyAccount, PocketMoneyTransaction, TravelList,
                     TravelListEntry, Visit, VisitingDay)


class BedInline(admin.TabularInline):
    model = Bed
    extra = 0


@admin.register(Dorm)
class DormAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("name", "institution", "gender", "matron", "capacity", "occupied")
    inlines = [BedInline]

    def occupied(self, obj):
        return obj.occupants().count()


@admin.register(BedAllocation)
class BedAllocationAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("student", "bed", "start", "end", "active")
    list_filter = ("active", "bed__dorm")
    autocomplete_fields = ["student"]


@admin.register(Exeat)
class ExeatAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("student", "kind", "leave_at", "return_by", "status", "approved_by", "overdue")
    list_filter = ("status", "kind")
    autocomplete_fields = ["student"]
    readonly_fields = ("approved_by", "left_at", "returned_at")
    actions = ["approve", "reject"]

    def overdue(self, obj):
        return obj.overdue
    overdue.boolean = True

    @admin.action(description="Approve selected (issues gate passes)")
    def approve(self, request, queryset):
        for e in queryset.filter(status="REQUESTED"):
            services.approve_exeat(e, request.user)

    @admin.action(description="Reject selected")
    def reject(self, request, queryset):
        queryset.filter(status="REQUESTED").update(status="REJECTED", approved_by=request.user)


class VisitInline(admin.TabularInline):
    model = Visit
    extra = 0
    autocomplete_fields = ["student"]


@admin.register(VisitingDay)
class VisitingDayAdmin(admin.ModelAdmin):
    list_display = ("date", "starts", "ends")
    filter_horizontal = ("institutions",)
    inlines = [VisitInline]


class TravelEntryInline(admin.TabularInline):
    model = TravelListEntry
    extra = 0
    autocomplete_fields = ["student"]


@admin.register(TravelList)
class TravelListAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("__str__", "term", "date", "entries_count")
    inlines = [TravelEntryInline]
    actions = ["fill"]

    def entries_count(self, obj):
        return obj.entries.count()

    @admin.action(description="Add all boarders to selected lists")
    def fill(self, request, queryset):
        n = sum(services.build_travel_list(t) for t in queryset)
        self.message_user(request, f"Added {n} boarder(s).")


@admin.register(PocketMoneyAccount)
class PocketMoneyAccountAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("student", "balance", "daily_limit", "frozen")
    search_fields = ("student__admission_no", "student__last_name")
    autocomplete_fields = ["student"]


@admin.register(PocketMoneyTransaction)
class PocketMoneyTransactionAdmin(ScopedAdmin):
    institution_path = "account__student__institution"
    list_display = ("date", "account", "kind", "amount", "description", "recorded_by")
    list_filter = ("kind",)
    readonly_fields = ("recorded_by", "posted")

    def save_model(self, request, obj, form, change):
        obj.recorded_by = obj.recorded_by or request.user
        super().save_model(request, obj, form, change)

    def has_change_permission(self, request, obj=None):
        # Recorded transactions are never edited; the list still needs the role's own permission.
        return obj is None and super().has_change_permission(request, obj)

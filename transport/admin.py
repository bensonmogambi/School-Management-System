from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html

from core.admin_mixins import ScopedAdmin

from .models import (BusCheck, BusTrip, FuelLog, GpsPing, MaintenanceLog, Route, SchoolTrip, Stop, StudentTransport,
                     TripPassenger, Vehicle)


def _expiry(d):
    if not d:
        return "—"
    days = (d - timezone.localdate()).days
    colour = "#b42318" if days < 0 else "#b54708" if days <= 30 else "inherit"
    return format_html('<span style="color:{}">{}</span>', colour, d.strftime("%d %b %Y"))


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ("reg_no", "make_model", "capacity", "insurance", "inspection", "odometer_km", "next_service_km", "service_due")
    list_filter = ("active",)

    def insurance(self, obj):
        return _expiry(obj.insurance_expiry)

    def inspection(self, obj):
        return _expiry(obj.inspection_expiry)

    def service_due(self, obj):
        return obj.service_due
    service_due.boolean = True


class StopInline(admin.TabularInline):
    model = Stop
    extra = 1


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ("name", "vehicle", "driver", "attendant", "fee_two_way", "fee_one_way", "riders_count", "active")
    inlines = [StopInline]

    def riders_count(self, obj):
        return obj.riders.filter(active=True).count()


@admin.register(StudentTransport)
class StudentTransportAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("student", "route", "stop", "service", "active")
    list_filter = ("route", "service", "active")
    autocomplete_fields = ["student"]


class BusCheckInline(admin.TabularInline):
    model = BusCheck
    extra = 0


@admin.register(BusTrip)
class BusTripAdmin(admin.ModelAdmin):
    list_display = ("date", "route", "run", "vehicle", "started_at", "ended_at")
    list_filter = ("route", "run", "date")
    inlines = [BusCheckInline]


@admin.register(FuelLog)
class FuelLogAdmin(admin.ModelAdmin):
    list_display = ("date", "vehicle", "litres", "amount", "odometer_km", "station", "posted")
    list_filter = ("vehicle",)
    readonly_fields = ("posted",)


@admin.register(MaintenanceLog)
class MaintenanceLogAdmin(admin.ModelAdmin):
    list_display = ("date", "vehicle", "kind", "description", "cost", "odometer_km", "posted")
    list_filter = ("vehicle", "kind")
    readonly_fields = ("posted",)


class PassengerInline(admin.TabularInline):
    model = TripPassenger
    extra = 0
    autocomplete_fields = ["student"]


@admin.register(SchoolTrip)
class SchoolTripAdmin(admin.ModelAdmin):
    list_display = ("name", "destination", "depart_at", "return_at", "teacher_in_charge", "passenger_list")
    filter_horizontal = ("vehicles", "staff")
    inlines = [PassengerInline]

    @admin.display(description="List")
    def passenger_list(self, obj):
        return format_html('<a href="/transport/school-trip/{}/" target="_blank">Passenger list</a>', obj.pk)


@admin.register(GpsPing)
class GpsPingAdmin(admin.ModelAdmin):
    list_display = ("recorded_at", "vehicle", "latitude", "longitude", "speed_kmh")
    list_filter = ("vehicle",)

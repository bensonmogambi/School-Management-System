from django.contrib import admin

from core.admin_mixins import ScopedAdmin

from .models import BoardingRollCall, ClassAttendance


@admin.register(ClassAttendance)
class ClassAttendanceAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("date", "student", "stream", "status", "missed_bus", "sms_sent", "marked_by")
    list_filter = ("date", "status", "missed_bus", "stream__grade__institution", "stream")
    search_fields = ("student__admission_no", "student__last_name")
    date_hierarchy = "date"


@admin.register(BoardingRollCall)
class BoardingRollCallAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("date", "session", "student", "dorm", "status", "checked_by")
    list_filter = ("date", "session", "status", "dorm")
    date_hierarchy = "date"

from django.contrib import admin

from core.admin_mixins import ScopedAdmin

from .models import (Exam, Homework, HomeworkSubmission, Mark, Period, ReportComment, Substitution, TeacherAllocation,
                     TimetableSlot)


@admin.register(TeacherAllocation)
class TeacherAllocationAdmin(ScopedAdmin):
    institution_path = "stream__grade__institution"
    list_display = ("teacher", "subject", "stream", "year", "lessons_per_week")
    list_filter = ("year", "stream__grade__institution", "subject")
    search_fields = ("teacher__first_name", "teacher__last_name", "subject__name")


@admin.register(Period)
class PeriodAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("institution", "number", "start", "end", "is_break", "label")
    list_filter = ("institution",)


@admin.register(TimetableSlot)
class TimetableSlotAdmin(ScopedAdmin):
    institution_path = "stream__grade__institution"
    list_display = ("term", "stream", "day", "period", "subject", "teacher", "room")
    list_filter = ("term", "stream__grade__institution", "stream", "day", "teacher")


@admin.register(Substitution)
class SubstitutionAdmin(ScopedAdmin):
    institution_path = "slot__stream__grade__institution"
    list_display = ("date", "slot", "absent_teacher", "substitute", "reason")
    list_filter = ("date",)


@admin.register(Exam)
class ExamAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("name", "kind", "term", "institution", "out_of", "weight", "locked")
    list_filter = ("term", "institution", "kind", "locked")
    filter_horizontal = ("grades",)


@admin.register(Mark)
class MarkAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("exam", "student", "subject", "score", "level", "entered_by", "updated")
    list_filter = ("exam", "subject")
    search_fields = ("student__admission_no", "student__last_name")
    autocomplete_fields = ["student"]


@admin.register(ReportComment)
class ReportCommentAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("student", "term", "conduct")
    list_filter = ("term",)
    autocomplete_fields = ["student"]


class SubmissionInline(admin.TabularInline):
    model = HomeworkSubmission
    extra = 0
    autocomplete_fields = ["student"]


@admin.register(Homework)
class HomeworkAdmin(ScopedAdmin):
    institution_path = "stream__grade__institution"
    list_display = ("title", "stream", "subject", "teacher", "set_on", "due_on")
    list_filter = ("stream__grade__institution", "subject", "due_on")
    inlines = [SubmissionInline]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        hw = form.instance
        for s in hw.stream.students.filter(status="ACTIVE"):
            HomeworkSubmission.objects.get_or_create(homework=hw, student=s)

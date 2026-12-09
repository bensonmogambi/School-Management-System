from django.contrib import admin, messages
from django.db import transaction
from django.utils.html import format_html

from core.admin_mixins import ScopedAdmin
from core.audit import log_sensitive_view
from core.models import Role

from .models import (Application, DisciplineRecord, EmergencyContact, Grade, Guardian, LeavingCertificate, SickBayVisit,
                     Stream, Student, Subject, Transfer)


class StreamInline(admin.TabularInline):
    model = Stream
    extra = 0


@admin.register(Grade)
class GradeAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("name", "institution", "order")
    list_filter = ("institution",)
    inlines = [StreamInline]


@admin.register(Stream)
class StreamAdmin(ScopedAdmin):
    institution_path = "grade__institution"
    list_display = ("__str__", "class_teacher", "student_count")
    list_filter = ("grade__institution", "grade")

    def student_count(self, obj):
        return obj.students.filter(status="ACTIVE").count()


@admin.register(Subject)
class SubjectAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("name", "code", "institution", "compulsory")
    list_filter = ("institution",)


class GuardianInline(admin.TabularInline):
    model = Guardian.students.through
    extra = 1
    verbose_name = "Guardian"
    verbose_name_plural = "Guardians (create guardians under Guardians, then link here)"
    autocomplete_fields = ["guardian"]


class EmergencyContactInline(admin.TabularInline):
    model = EmergencyContact
    extra = 1


@admin.register(Student)
class StudentAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("admission_no", "full_name", "institution", "stream", "residence", "status", "data_consent", "photo_tag")
    list_filter = ("institution", "stream__grade", "residence", "takes_lunch", "status", "gender", "data_consent")
    search_fields = ("admission_no", "upi", "first_name", "middle_name", "last_name")
    filter_horizontal = ("subjects",)
    inlines = [GuardianInline, EmergencyContactInline]
    fieldsets = (
        ("Identity", {"fields": ("admission_no", "upi", "first_name", "middle_name", "last_name", "gender", "date_of_birth", "photo")}),
        ("Placement", {"fields": ("institution", "stream", "residence", "takes_lunch", "status", "subjects", "admitted_on", "left_on")}),
        ("Health (sensitive)", {"fields": ("medical_notes",), "classes": ("collapse",)}),
        ("Data protection consent", {"fields": ("data_consent", "photo_consent", "consent_date", "consent_given_by")}),
    )

    @admin.display(description="Photo")
    def photo_tag(self, obj):
        return format_html('<img src="{}" style="height:32px;border-radius:4px">', obj.photo.url) if obj.photo else ""


@admin.register(Guardian)
class GuardianAdmin(admin.ModelAdmin):
    list_display = ("name", "relationship", "phone", "email", "receives_sms", "user")
    search_fields = ("name", "phone", "id_number", "students__admission_no")
    filter_horizontal = ("students",)


@admin.register(Application)
class ApplicationAdmin(ScopedAdmin):
    institution_path = "institution"
    list_display = ("applied_on", "first_name", "last_name", "institution", "grade", "residence", "stage", "assessment_score")
    list_filter = ("stage", "institution", "grade")
    search_fields = ("first_name", "last_name", "guardian_phone", "upi")
    actions = ["enrol"]

    @admin.action(description="Enrol selected accepted applicants (creates student and guardian)")
    def enrol(self, request, queryset):
        from fees.services import next_number
        n = 0
        for app in queryset.filter(stage__in=[Application.Stage.ACCEPTED, Application.Stage.OFFERED], student__isnull=True):
            with transaction.atomic():
                adm = next_number(Student, "admission_no", f"{app.institution.code}/")
                s = Student.objects.create(admission_no=adm, upi=app.upi, first_name=app.first_name, last_name=app.last_name,
                                           gender=app.gender, date_of_birth=app.date_of_birth, institution=app.institution,
                                           residence=app.residence, stream=app.grade.streams.first())
                s.subjects.set(app.institution.subjects.filter(compulsory=True))
                g = Guardian.objects.filter(phone=app.guardian_phone).first() or Guardian.objects.create(
                    name=app.guardian_name, relationship=app.guardian_relationship, phone=app.guardian_phone,
                    email=app.guardian_email)
                g.students.add(s)
                app.student, app.stage = s, Application.Stage.ENROLLED
                app.save(update_fields=["student", "stage"])
                n += 1
        self.message_user(request, f"Enrolled {n} student(s). Record parental data consent on each new student.")


@admin.register(Transfer)
class TransferAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("date", "student", "direction", "other_school", "to_institution")
    list_filter = ("direction",)
    autocomplete_fields = ["student"]


@admin.register(LeavingCertificate)
class LeavingCertificateAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("serial_no", "student", "issued_on", "reason", "print_link")
    autocomplete_fields = ["student"]
    readonly_fields = ("issued_by",)

    def save_model(self, request, obj, form, change):
        if not obj.issued_by_id:
            obj.issued_by = request.user
        super().save_model(request, obj, form, change)
        s = obj.student
        if s.status == Student.Status.ACTIVE:
            s.status, s.left_on = Student.Status.LEFT, obj.issued_on
            s.save(update_fields=["status", "left_on"])

    @admin.display(description="Print")
    def print_link(self, obj):
        return format_html('<a href="/students/leaving-certificate/{}/" target="_blank">Print</a>', obj.pk)


class DisciplineAccess:
    """Discipline records: deputies and the Principal only (plus the system superuser)."""

    def _allowed(self, request):
        u = request.user
        return u.is_superuser or u.role in (Role.PRINCIPAL, Role.DEPUTY)

    def has_module_permission(self, request):
        return self._allowed(request)

    def has_view_permission(self, request, obj=None):
        return self._allowed(request)

    def has_add_permission(self, request):
        return self._allowed(request)

    def has_change_permission(self, request, obj=None):
        return self._allowed(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.role == Role.PRINCIPAL


@admin.register(DisciplineRecord)
class DisciplineRecordAdmin(DisciplineAccess, ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("date", "student", "category", "severity", "parent_informed", "recorded_by")
    list_filter = ("severity", "category", "student__institution")
    search_fields = ("student__admission_no", "student__first_name", "student__last_name", "category")
    autocomplete_fields = ["student"]
    readonly_fields = ("recorded_by",)

    def save_model(self, request, obj, form, change):
        if not obj.recorded_by_id:
            obj.recorded_by = request.user
        super().save_model(request, obj, form, change)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.get_object(request, object_id)
        if obj:
            log_sensitive_view(request.user, obj, "Opened discipline record")
        return super().change_view(request, object_id, form_url, extra_context)


@admin.register(SickBayVisit)
class SickBayVisitAdmin(ScopedAdmin):
    institution_path = "student__institution"
    list_display = ("time_in", "student", "complaint", "outcome", "parent_notified", "time_out")
    list_filter = ("outcome", "parent_notified")
    autocomplete_fields = ["student"]
    readonly_fields = ("attended_by",)
    actions = ["notify_parent"]

    def save_model(self, request, obj, form, change):
        if not obj.attended_by_id:
            obj.attended_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="SMS parents about selected visits")
    def notify_parent(self, request, queryset):
        from core.sms import notify_guardians
        for v in queryset.select_related("student"):
            notify_guardians(v.student, f"{v.student.first_name} visited the school sick bay today "
                                        f"({v.complaint[:60]}). Outcome: {v.get_outcome_display()}.", purpose="sick_bay")
            v.parent_notified = True
            v.save(update_fields=["parent_notified"])
        messages.success(request, "Parents notified.")

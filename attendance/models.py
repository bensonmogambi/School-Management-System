from django.conf import settings
from django.db import models
from django.utils import timezone

from students.models import Stream, Student


class ClassAttendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "P", "Present"
        ABSENT = "A", "Absent"
        LATE = "L", "Late"
        EXCUSED = "E", "Excused"

    date = models.DateField(default=timezone.localdate, db_index=True)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="attendance")
    stream = models.ForeignKey(Stream, on_delete=models.SET_NULL, null=True)
    status = models.CharField(max_length=1, choices=Status.choices, default=Status.PRESENT)
    note = models.CharField(max_length=120, blank=True)
    missed_bus = models.BooleanField(default=False, help_text="Set when the student was on the bus list but not checked in.")
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    marked_at = models.DateTimeField(auto_now=True)
    sms_sent = models.BooleanField(default=False)

    class Meta:
        unique_together = [("date", "student")]
        ordering = ["-date", "student__last_name"]
        verbose_name_plural = "class attendance"

    def __str__(self):
        return f"{self.date} {self.student} {self.get_status_display()}"


class BoardingRollCall(models.Model):
    SESSIONS = [("EVENING", "Evening"), ("NIGHT", "Night")]
    STATUS = [("P", "Present"), ("A", "Absent"), ("EXEAT", "On exeat"), ("SICK", "In sick bay")]
    date = models.DateField(default=timezone.localdate, db_index=True)
    session = models.CharField(max_length=8, choices=SESSIONS)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="roll_calls")
    dorm = models.ForeignKey("boarding.Dorm", null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=5, choices=STATUS, default="P")
    note = models.CharField(max_length=120, blank=True)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    checked_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("date", "session", "student")]
        ordering = ["-date", "session"]

    def __str__(self):
        return f"{self.date} {self.session} {self.student} {self.status}"

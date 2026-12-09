from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import AcademicYear, Institution, Term
from students.models import Grade, Stream, Student, Subject

DAYS = [(1, "Monday"), (2, "Tuesday"), (3, "Wednesday"), (4, "Thursday"), (5, "Friday"), (6, "Saturday")]


class TeacherAllocation(models.Model):
    """Which teacher teaches which subject to which stream. Also decides who may enter marks."""
    year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE)
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="allocations")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    stream = models.ForeignKey(Stream, on_delete=models.CASCADE, related_name="allocations")
    lessons_per_week = models.PositiveSmallIntegerField(default=5)

    class Meta:
        unique_together = [("year", "subject", "stream")]
        ordering = ["stream", "subject"]

    def __str__(self):
        return f"{self.teacher} — {self.subject} — {self.stream}"


class Period(models.Model):
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="periods")
    number = models.PositiveSmallIntegerField()
    start = models.TimeField()
    end = models.TimeField()
    is_break = models.BooleanField(default=False)
    label = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ["institution", "start"]
        unique_together = [("institution", "number")]

    def __str__(self):
        return self.label or f"P{self.number} {self.start:%H:%M}-{self.end:%H:%M}"


class TimetableSlot(models.Model):
    term = models.ForeignKey(Term, on_delete=models.CASCADE)
    stream = models.ForeignKey(Stream, on_delete=models.CASCADE, related_name="slots")
    day = models.PositiveSmallIntegerField(choices=DAYS)
    period = models.ForeignKey(Period, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="slots")
    room = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ["day", "period__start"]
        constraints = [
            models.UniqueConstraint(fields=["term", "stream", "day", "period"], name="one_lesson_per_stream_period"),
            models.UniqueConstraint(fields=["term", "teacher", "day", "period"], name="teacher_not_double_booked"),
        ]

    def __str__(self):
        return f"{self.get_day_display()} {self.period} {self.stream} {self.subject}"


class Substitution(models.Model):
    date = models.DateField(default=timezone.localdate)
    slot = models.ForeignKey(TimetableSlot, on_delete=models.CASCADE, related_name="substitutions")
    absent_teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    substitute = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="substitutions")
    reason = models.CharField(max_length=120, blank=True)
    arranged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        unique_together = [("date", "slot")]
        ordering = ["-date"]

    def __str__(self):
        return f"{self.date} {self.slot}: {self.substitute or 'unassigned'}"


class Exam(models.Model):
    KIND = [("CAT", "CAT / Opener"), ("MID", "Mid-term"), ("END", "End-term"), ("MOCK", "Mock"), ("ASSESS", "CBC assessment")]
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=6, choices=KIND, default="END")
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name="exams")
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE)
    grades = models.ManyToManyField(Grade)
    out_of = models.PositiveSmallIntegerField(default=100)
    weight = models.PositiveSmallIntegerField(default=100, help_text="Percent this exam counts toward the term report.")
    starts = models.DateField(null=True, blank=True)
    locked = models.BooleanField(default=False, help_text="Locked exams cannot have marks changed.")

    class Meta:
        ordering = ["-term__year__year", "-term__number", "name"]

    def __str__(self):
        return f"{self.name} — {self.term}"


class Mark(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="marks")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="marks")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    level = models.CharField(max_length=10, blank=True, help_text="CBC rubric level when entered directly (e.g. ME2).")
    comment = models.CharField(max_length=200, blank=True)
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("exam", "student", "subject")]

    def __str__(self):
        return f"{self.student} {self.subject} {self.score if self.score is not None else self.level}"

    @property
    def percent(self):
        if self.score is None:
            return None
        return float(self.score) * 100 / self.exam.out_of


class ReportComment(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="report_comments")
    term = models.ForeignKey(Term, on_delete=models.CASCADE)
    class_teacher_comment = models.TextField(blank=True)
    principal_comment = models.TextField(blank=True)
    conduct = models.CharField(max_length=40, blank=True)
    next_term_opens = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = [("student", "term")]

    def __str__(self):
        return f"Report comment {self.student} {self.term}"


class Homework(models.Model):
    stream = models.ForeignKey(Stream, on_delete=models.CASCADE, related_name="homework")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    instructions = models.TextField(blank=True)
    attachment = models.FileField(upload_to="homework/", blank=True)
    set_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField()
    max_score = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-due_on"]
        verbose_name_plural = "homework"

    def __str__(self):
        return f"{self.title} ({self.stream}, due {self.due_on})"


class HomeworkSubmission(models.Model):
    STATUS = [("pending", "Not yet in"), ("submitted", "Submitted"), ("late", "Late"), ("missing", "Missing")]
    homework = models.ForeignKey(Homework, on_delete=models.CASCADE, related_name="submissions")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="homework_submissions")
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    feedback = models.CharField(max_length=200, blank=True)

    class Meta:
        unique_together = [("homework", "student")]

    def __str__(self):
        return f"{self.homework} — {self.student}"

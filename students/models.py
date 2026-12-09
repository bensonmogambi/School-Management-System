from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import Institution


class Grade(models.Model):
    """A year level within an institution, e.g. PP1, Grade 7, Form 3."""
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="grades")
    name = models.CharField(max_length=40)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["institution__order", "order"]
        unique_together = [("institution", "name")]

    def __str__(self):
        return f"{self.name}"


class Stream(models.Model):
    grade = models.ForeignKey(Grade, on_delete=models.CASCADE, related_name="streams")
    name = models.CharField(max_length=40, help_text="e.g. East, Blue, A")
    class_teacher = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="class_streams")

    class Meta:
        ordering = ["grade__institution__order", "grade__order", "name"]
        unique_together = [("grade", "name")]

    def __str__(self):
        return f"{self.grade.name} {self.name}"

    @property
    def institution(self):
        return self.grade.institution


class Subject(models.Model):
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="subjects")
    code = models.CharField(max_length=10)
    name = models.CharField(max_length=80)
    compulsory = models.BooleanField(default=True)

    class Meta:
        ordering = ["institution__order", "name"]
        unique_together = [("institution", "code")]

    def __str__(self):
        return self.name


class Student(models.Model):
    class Residence(models.TextChoices):
        DAY = "DAY", "Day scholar"
        BOARDER = "BOARDER", "Boarder"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        SUSPENDED = "SUSPENDED", "Suspended"
        TRANSFERRED = "TRANSFERRED", "Transferred out"
        LEFT = "LEFT", "Left"
        GRADUATED = "GRADUATED", "Graduated"

    admission_no = models.CharField("Admission number", max_length=20, unique=True)
    upi = models.CharField("UPI / NEMIS number", max_length=30, blank=True)
    first_name = models.CharField(max_length=60)
    middle_name = models.CharField(max_length=60, blank=True)
    last_name = models.CharField(max_length=60)
    gender = models.CharField(max_length=1, choices=[("F", "Female"), ("M", "Male")])
    date_of_birth = models.DateField(null=True, blank=True)
    photo = models.ImageField(upload_to="students/", blank=True)
    institution = models.ForeignKey(Institution, on_delete=models.PROTECT, related_name="students")
    stream = models.ForeignKey(Stream, null=True, blank=True, on_delete=models.SET_NULL, related_name="students")
    residence = models.CharField(max_length=10, choices=Residence.choices, default=Residence.DAY)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    takes_lunch = models.BooleanField(default=False, help_text="Day scholar who buys school lunch (paid daily from the lunch account)")
    subjects = models.ManyToManyField(Subject, blank=True, related_name="students")
    admitted_on = models.DateField(default=timezone.localdate)
    left_on = models.DateField(null=True, blank=True)
    medical_notes = models.TextField(blank=True, help_text="Allergies, conditions, medication. Sensitive.")
    # Kenya Data Protection Act consent (a child's data needs a parent's or guardian's consent).
    data_consent = models.BooleanField("Parental consent to process data", default=False)
    photo_consent = models.BooleanField("Consent to use photos", default=False)
    consent_date = models.DateField(null=True, blank=True)
    consent_given_by = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["institution__order", "stream", "last_name", "first_name"]

    def __str__(self):
        return f"{self.full_name} ({self.admission_no})"

    @property
    def full_name(self):
        return " ".join(p for p in [self.first_name, self.middle_name, self.last_name] if p)

    @property
    def grade(self):
        return self.stream.grade if self.stream_id else None

    @property
    def is_boarder(self):
        return self.residence == self.Residence.BOARDER

    def primary_phone(self):
        g = self.guardians.filter(is_primary=True).first() or self.guardians.first()
        return g.phone if g else ""


class Guardian(models.Model):
    students = models.ManyToManyField(Student, related_name="guardians")
    name = models.CharField(max_length=120)
    relationship = models.CharField(max_length=30, help_text="Mother, Father, Guardian, ...")
    phone = models.CharField(max_length=20)
    alt_phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    id_number = models.CharField("National ID", max_length=20, blank=True)
    is_primary = models.BooleanField(default=True)
    receives_sms = models.BooleanField(default=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="guardian", help_text="Parent portal login")

    def __str__(self):
        return f"{self.name} ({self.relationship})"


class EmergencyContact(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="emergency_contacts")
    name = models.CharField(max_length=120)
    relationship = models.CharField(max_length=30)
    phone = models.CharField(max_length=20)

    def __str__(self):
        return f"{self.name} {self.phone}"


class Application(models.Model):
    """Admissions pipeline."""
    class Stage(models.TextChoices):
        APPLIED = "APPLIED", "Applied"
        ASSESSMENT = "ASSESSMENT", "Interview / assessment"
        OFFERED = "OFFERED", "Offered"
        ACCEPTED = "ACCEPTED", "Accepted"
        ENROLLED = "ENROLLED", "Enrolled"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    applied_on = models.DateField(default=timezone.localdate)
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE)
    grade = models.ForeignKey(Grade, on_delete=models.CASCADE)
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60)
    gender = models.CharField(max_length=1, choices=[("F", "Female"), ("M", "Male")])
    date_of_birth = models.DateField(null=True, blank=True)
    upi = models.CharField("UPI / NEMIS number", max_length=30, blank=True)
    previous_school = models.CharField(max_length=120, blank=True)
    residence = models.CharField(max_length=10, choices=Student.Residence.choices, default=Student.Residence.DAY)
    guardian_name = models.CharField(max_length=120)
    guardian_relationship = models.CharField(max_length=30, default="Parent")
    guardian_phone = models.CharField(max_length=20)
    guardian_email = models.EmailField(blank=True)
    stage = models.CharField(max_length=12, choices=Stage.choices, default=Stage.APPLIED)
    assessment_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    student = models.OneToOneField(Student, null=True, blank=True, on_delete=models.SET_NULL, related_name="application")

    class Meta:
        ordering = ["-applied_on"]

    def __str__(self):
        return f"{self.first_name} {self.last_name} → {self.grade} ({self.get_stage_display()})"


class Transfer(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="transfers")
    direction = models.CharField(max_length=3, choices=[("IN", "Transfer in"), ("OUT", "Transfer out"),
                                                        ("INT", "Between our institutions")])
    other_school = models.CharField(max_length=120, blank=True)
    to_institution = models.ForeignKey(Institution, null=True, blank=True, on_delete=models.SET_NULL)
    date = models.DateField(default=timezone.localdate)
    reason = models.TextField(blank=True)

    def __str__(self):
        return f"{self.student} {self.get_direction_display()} {self.date}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        s = self.student
        if self.direction == "OUT":
            s.status, s.left_on = Student.Status.TRANSFERRED, self.date
            s.save(update_fields=["status", "left_on"])
        elif self.direction == "INT" and self.to_institution_id:
            s.institution, s.stream = self.to_institution, None
            s.save(update_fields=["institution", "stream"])


class LeavingCertificate(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="leaving_certificate")
    serial_no = models.CharField(max_length=30, unique=True)
    issued_on = models.DateField(default=timezone.localdate)
    reason = models.CharField(max_length=120, default="Completed course")
    conduct = models.CharField(max_length=120, default="Good")
    remarks = models.TextField(blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return f"Leaving certificate {self.serial_no}"


class DisciplineRecord(models.Model):
    """Visible to deputies and the Principal only."""
    SEVERITY = [("minor", "Minor"), ("major", "Major"), ("serious", "Serious")]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="discipline_records")
    date = models.DateField(default=timezone.localdate)
    category = models.CharField(max_length=60)
    severity = models.CharField(max_length=10, choices=SEVERITY, default="minor")
    description = models.TextField()
    action_taken = models.TextField(blank=True)
    parent_informed = models.BooleanField(default=False)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.student} {self.date} {self.category}"


class SickBayVisit(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="sickbay_visits")
    time_in = models.DateTimeField(default=timezone.now)
    time_out = models.DateTimeField(null=True, blank=True)
    complaint = models.TextField()
    temperature = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    treatment = models.TextField(blank=True)
    outcome = models.CharField(max_length=20, choices=[("class", "Returned to class"), ("dorm", "Rest in dorm"),
                                                       ("home", "Sent home"), ("hospital", "Referred to hospital")],
                               default="class")
    parent_notified = models.BooleanField(default=False)
    attended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-time_in"]

    def __str__(self):
        return f"{self.student} {self.time_in:%Y-%m-%d %H:%M}"

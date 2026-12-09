"""Kenya Data Protection Act: anonymise or delete personal data that has passed its retention period.
Run with --dry-run first to see what would change."""
import datetime

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import DataRetentionPolicy


def years_ago(n):
    today = timezone.localdate()
    try:
        return today.replace(year=today.year - n)
    except ValueError:
        return today - datetime.timedelta(days=365 * n)


class Command(BaseCommand):
    help = "Apply the data retention policy to records of students who have left and to old operational logs."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")

    def years(self, record_type, default):
        p = DataRetentionPolicy.objects.filter(record_type=record_type).first()
        return p.retain_years if p else default

    def handle(self, *args, dry_run=False, **opts):
        from attendance.models import BoardingRollCall, ClassAttendance
        from gate.models import AuthorizedPickup, GatePass, Visitor
        from students.models import DisciplineRecord, SickBayVisit, Student
        from transport.models import BusCheck, GpsPing

        left = Student.objects.exclude(status="ACTIVE").exclude(left_on__isnull=True)
        plan = [
            ("attendance", ClassAttendance.objects.filter(student__in=left.filter(
                left_on__lt=years_ago(self.years("Student attendance", 3))))),
            ("roll calls", BoardingRollCall.objects.filter(student__in=left.filter(
                left_on__lt=years_ago(self.years("Student attendance", 3))))),
            ("sick bay", SickBayVisit.objects.filter(student__in=left.filter(
                left_on__lt=years_ago(self.years("Student medical / sick bay records", 5))))),
            ("discipline", DisciplineRecord.objects.filter(student__in=left.filter(
                left_on__lt=years_ago(self.years("Discipline records", 3))))),
            ("pickup persons", AuthorizedPickup.objects.filter(student__in=left.filter(
                left_on__lt=years_ago(self.years("Authorised pickup photos", 1))))),
            ("visitors", Visitor.objects.filter(time_in__date__lt=years_ago(self.years("Visitor log and gate passes", 1)))),
            ("gate passes", GatePass.objects.filter(valid_until__date__lt=years_ago(self.years("Visitor log and gate passes", 1)))),
            ("bus checks", BusCheck.objects.filter(at__date__lt=years_ago(self.years("Bus check-in and GPS history", 1)))),
            ("GPS pings", GpsPing.objects.filter(recorded_at__date__lt=years_ago(self.years("Bus check-in and GPS history", 1)))),
        ]
        with transaction.atomic():
            for label, qs in plan:
                n = qs.count()
                if n:
                    self.stdout.write(f"{'Would delete' if dry_run else 'Deleting'} {n} {label}")
                    if not dry_run:
                        for obj in qs.filter(photo__isnull=False) if label == "pickup persons" else []:
                            obj.photo.delete(save=False)
                        qs.delete()
            # Medical notes on the student record itself.
            stale = left.filter(left_on__lt=years_ago(self.years("Student medical / sick bay records", 5))).exclude(medical_notes="")
            if stale.exists():
                self.stdout.write(f"{'Would clear' if dry_run else 'Clearing'} medical notes for {stale.count()} former student(s)")
                if not dry_run:
                    stale.update(medical_notes="")
            if dry_run:
                transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS("Dry run complete." if dry_run else "Retention policy applied."))

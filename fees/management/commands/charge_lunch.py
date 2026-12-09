"""Run each school day after registers are marked (e.g. 13:00): charges lunch to every lunch-taker marked present."""
import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from fees.lunch import charge_present, lunch_students
from students.models import Student


class Command(BaseCommand):
    help = "Charge today's lunch to every student who takes lunch and is marked present. Safe to run more than once."

    def add_arguments(self, parser):
        parser.add_argument("--date", help="YYYY-MM-DD (default today)")

    def handle(self, *args, date=None, **opts):
        day = datetime.date.fromisoformat(date) if date else timezone.localdate()
        n = charge_present(lunch_students(Student.objects.all()), day)
        self.stdout.write(self.style.SUCCESS(f"Charged {n} lunch(es) for {day}."))

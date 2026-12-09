"""One-time (and safe to re-run) setup: institutions, grading scales, chart of accounts, statutory rates, role groups."""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import Curriculum, DataRetentionPolicy, GradeBand, GradingScale, Institution, SchoolSetting
from core.roles import setup_groups

# Grading scales are editable after setup. These follow common Kenyan practice; confirm them with the academic office.
SCALES = {
    "CBC 4-level (Pre-primary)": ("CBC", [
        ("EE", "Exceeding Expectations", 80, 100, 4), ("ME", "Meeting Expectations", 50, 79.99, 3),
        ("AE", "Approaching Expectations", 30, 49.99, 2), ("BE", "Below Expectations", 0, 29.99, 1)]),
    "CBC 8-level (Junior School)": ("CBC", [
        ("EE1", "Exceeding Expectations", 90, 100, 8), ("EE2", "Exceeding Expectations", 75, 89.99, 7),
        ("ME1", "Meeting Expectations", 58, 74.99, 6), ("ME2", "Meeting Expectations", 41, 57.99, 5),
        ("AE1", "Approaching Expectations", 31, 40.99, 4), ("AE2", "Approaching Expectations", 21, 30.99, 3),
        ("BE1", "Below Expectations", 11, 20.99, 2), ("BE2", "Below Expectations", 0, 10.99, 1)]),
    "8-4-4 (KCSE 12-point)": ("844", [
        ("A", "", 80, 100, 12), ("A-", "", 75, 79.99, 11), ("B+", "", 70, 74.99, 10), ("B", "", 65, 69.99, 9),
        ("B-", "", 60, 64.99, 8), ("C+", "", 55, 59.99, 7), ("C", "", 50, 54.99, 6), ("C-", "", 45, 49.99, 5),
        ("D+", "", 40, 44.99, 4), ("D", "", 35, 39.99, 3), ("D-", "", 30, 34.99, 2), ("E", "", 0, 29.99, 1)]),
}

INSTITUTIONS = [
    ("KG", "Kindergarten", Curriculum.CBC, "CBC 4-level (Pre-primary)", 1),
    ("JSS", "Junior Secondary", Curriculum.CBC, "CBC 8-level (Junior School)", 2),
    ("GHS", "Girls' High School", Curriculum.K844, "8-4-4 (KCSE 12-point)", 3),
]

RETENTION = [
    ("Student academic records (marks, report cards)", 10, "archive", "Kept for transcripts and verification."),
    ("Student attendance", 3, "delete", ""),
    ("Student medical / sick bay records", 5, "delete", "Sensitive personal data."),
    ("Discipline records", 3, "delete", "Sensitive; access limited to deputies and the Principal."),
    ("Fee and payment records", 7, "archive", "Financial records retained for audit and tax purposes."),
    ("Staff records and payroll", 7, "archive", "Financial and employment records."),
    ("Visitor log and gate passes", 1, "delete", ""),
    ("Bus check-in and GPS history", 1, "delete", ""),
    ("Authorised pickup photos", 1, "delete", "Deleted one year after the child leaves kindergarten."),
]

SETTINGS = [
    ("ABSENCE_SMS", "1", "1 = SMS parents when a student is marked absent"),
    ("BUS_SMS", "1", "1 = SMS parents on bus boarding and drop-off"),
    ("LUNCH_ALLOW_CREDIT", "1", "1 = serve lunch even when the lunch account is empty (balance goes negative); 0 = refuse"),
    ("DOC_EXPIRY_ALERT_DAYS", "30", "Days before a staff document or vehicle certificate expires to start alerting"),
]


class Command(BaseCommand):
    help = "Create institutions, grading scales, chart of accounts, statutory rates, role groups and defaults."

    @transaction.atomic
    def handle(self, *args, **opts):
        from fees.models import FeeItem, ScholarshipType
        from finance.models import Account, ApprovalRule
        from finance.posting import CHART_OF_ACCOUNTS
        from hr.models import LeaveType, StatutorySetting, TaxBand
        from hr.payroll import DEFAULT_BANDS, DEFAULT_SETTINGS

        scales = {}
        for name, (curr, bands) in SCALES.items():
            scale, created = GradingScale.objects.get_or_create(name=name, defaults={"curriculum": curr})
            if created:
                for label, desc, lo, hi, pts in bands:
                    GradeBand.objects.create(scale=scale, label=label, description=desc, min_score=Decimal(str(lo)),
                                             max_score=Decimal(str(hi)), points=pts)
            scales[name] = scale
        for code, name, curr, scale, order in INSTITUTIONS:
            Institution.objects.get_or_create(code=code, defaults={"name": name, "curriculum": curr,
                                                                    "grading_scale": scales[scale], "order": order})
        for code, name, typ, is_cash in CHART_OF_ACCOUNTS:
            Account.objects.get_or_create(code=code, defaults={"name": name, "type": typ, "is_cash": is_cash})
        for name, cat, acct in [("Tuition", "TUITION", "4000"), ("Boarding", "BOARDING", "4010"),
                                ("Transport", "TRANSPORT", "4020"), ("Activity", "OTHER", "4090"),
                                ("Lunch", "OTHER", "4090"), ("Development", "OTHER", "4090")]:
            FeeItem.objects.get_or_create(name=name, defaults={"category": cat, "income_account": Account.objects.get(code=acct)})
        for code, name, tuition, boarding, transport, pct, min_avg in [
            ("SPORTS", "Sports scholarship", True, False, False, 50, None),
            ("ACADEMIC", "Academic scholarship", True, True, False, 100, 70),
            ("DIRECTOR", "Director's scholarship", True, True, True, 100, None),
        ]:
            ScholarshipType.objects.get_or_create(code=code, defaults={
                "name": name, "covers_tuition": tuition, "covers_boarding": boarding, "covers_transport": transport,
                "default_percent": pct, "renewal_min_average": min_avg,
                "renewal_max_discipline": 0 if code != "DIRECTOR" else None,
                "renewal_condition": "Represents the school in at least one sport each term." if code == "SPORTS" else ""})
        if not ApprovalRule.objects.exists():
            ApprovalRule.objects.create(level=1, min_amount=Decimal("20000"), approver_role="PRINCIPAL")
            ApprovalRule.objects.create(level=2, min_amount=Decimal("100000"), approver_role="DIRECTOR")
        for key, value, desc in DEFAULT_SETTINGS:
            StatutorySetting.objects.get_or_create(key=key, defaults={"value": Decimal(value), "description": desc})
        if not TaxBand.objects.exists():
            for lo, hi, rate in DEFAULT_BANDS:
                TaxBand.objects.create(lower=Decimal(lo), upper=Decimal(hi) if hi else None, rate=Decimal(rate))
        for name, days in [("Annual", 30), ("Sick", 14), ("Maternity", 90), ("Paternity", 14), ("Compassionate", 5)]:
            LeaveType.objects.get_or_create(name=name, defaults={"days_per_year": days})
        for rt, years, action, notes in RETENTION:
            DataRetentionPolicy.objects.get_or_create(record_type=rt, defaults={"retain_years": years, "action": action, "notes": notes})
        for k, v, d in SETTINGS:
            SchoolSetting.objects.get_or_create(key=k, defaults={"value": v, "description": d})
        setup_groups()
        self.stdout.write(self.style.SUCCESS(
            "School set up. Review grading scales, approval limits and statutory rates in the admin before going live."))

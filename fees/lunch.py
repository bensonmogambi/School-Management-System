"""Daily lunch: prepaid lunch accounts, top-ups, one charge per student per school day."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from attendance.models import ClassAttendance
from core.models import SchoolSetting
from core.sms import notify_guardians
from students.models import Student

from .models import LunchAccount, LunchPrice, LunchTransaction

LOW_BALANCE_DAYS = 2  # SMS parents when the balance drops below this many days of lunch


def account_for(student):
    acct, _ = LunchAccount.objects.get_or_create(student=student)
    return acct


@transaction.atomic
def topup(student, amount, method, reference="", user=None, date=None, notify=True):
    amount = Decimal(amount)
    if amount <= 0:
        raise ValueError("Amount must be positive.")
    acct = account_for(student)
    t = LunchTransaction.objects.create(account=acct, kind="TOPUP", amount=amount, method=method,
                                        reference=(reference or "").strip().upper(), recorded_by=user,
                                        date=date or timezone.localdate())
    if notify:
        bal = acct.balance
        transaction.on_commit(lambda: notify_guardians(
            student, f"Lunch top-up of KES {amount:,.0f} received for {student.first_name} ({student.admission_no}). "
                     f"Lunch balance: KES {bal:,.0f}.", purpose="lunch"))
    return t


def _low_balance_sms(student, before, after, price):
    threshold = price * LOW_BALANCE_DAYS
    if before >= threshold > after:
        days = max(int(after // price), 0) if price else 0
        notify_guardians(student, f"{student.first_name}'s lunch balance is KES {after:,.0f} "
                                  f"({'enough for ' + str(days) + ' more day(s)' if after > 0 else 'please top up'}). "
                                  f"Pay via M-Pesa with account LUNCH {student.admission_no}.", purpose="lunch_low")


@transaction.atomic
def charge(student, date=None, user=None):
    """Charge one lunch. Returns the transaction, or None if already charged or no price is set."""
    date = date or timezone.localdate()
    price = LunchPrice.for_date(student.institution, date)
    if price is None:
        return None
    acct = account_for(student)
    if acct.transactions.filter(kind="CHARGE", date=date).exists():
        return None
    allow_credit = SchoolSetting.get("LUNCH_ALLOW_CREDIT", "1") == "1"
    before = acct.balance
    if not allow_credit and before < price:
        raise ValueError(f"{student.full_name} has only KES {before:,.0f} on the lunch account.")
    try:
        with transaction.atomic():
            t = LunchTransaction.objects.create(account=acct, kind="CHARGE", amount=-price, date=date, recorded_by=user)
    except IntegrityError:
        return None
    _low_balance_sms(student, before, before - price, price)
    return t


@transaction.atomic
def reverse(student, date, user=None):
    """Undo a lunch charged by mistake (the child was not served)."""
    acct = account_for(student)
    ch = acct.transactions.filter(kind="CHARGE", date=date).first()
    if not ch or acct.transactions.filter(kind="REFUND", date=date).exists():
        return None
    return LunchTransaction.objects.create(account=acct, kind="REFUND", amount=-ch.amount, date=date, recorded_by=user,
                                           reference=f"REV-{ch.pk}")


def lunch_students(qs=None):
    qs = qs if qs is not None else Student.objects.all()
    return qs.filter(takes_lunch=True, status=Student.Status.ACTIVE)


def charge_present(students, date=None, user=None):
    """Charge every lunch-taker marked present (or late) on the class register for the day."""
    date = date or timezone.localdate()
    present = set(ClassAttendance.objects.filter(date=date, status__in=["P", "L"], student__in=students)
                  .values_list("student_id", flat=True))
    charged = 0
    for s in students.select_related("institution"):
        if s.pk in present and charge(s, date, user):
            charged += 1
    return charged


def day_summary(date, institutions):
    tx = LunchTransaction.objects.filter(date=date, account__student__institution__in=institutions)
    meals = tx.filter(kind="CHARGE").count() - tx.filter(kind="REFUND").count()
    sales = -(tx.filter(kind__in=["CHARGE", "REFUND"]).aggregate(t=Sum("amount"))["t"] or Decimal("0"))
    topups = tx.filter(kind="TOPUP").aggregate(t=Sum("amount"))["t"] or Decimal("0")
    return {"meals": meals, "sales": sales, "topups": topups}

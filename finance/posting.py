"""Double-entry posting. Every money event in the system goes through post()."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from core.middleware import get_current_user

from .models import Account, JournalEntry, JournalLine

# System account codes (created by the seed command; names can be changed, codes should not).
CASH = "1000"
BANK = "1010"
MPESA = "1020"
PETTY_CASH = "1030"
FEES_RECEIVABLE = "1100"
POCKET_MONEY_CASH = "1040"
PAYABLES = "2000"
POCKET_MONEY_HELD = "2100"
LUNCH_MONEY_HELD = "2110"
PAYE_PAYABLE = "2200"
NSSF_PAYABLE = "2210"
SHIF_PAYABLE = "2220"
HOUSING_LEVY_PAYABLE = "2230"
OTHER_DEDUCTIONS_PAYABLE = "2240"
NET_SALARIES_PAYABLE = "2300"
ACCUMULATED_FUND = "3000"
TUITION_INCOME = "4000"
BOARDING_INCOME = "4010"
TRANSPORT_INCOME = "4020"
LUNCH_INCOME = "4030"
OTHER_FEE_INCOME = "4090"
OTHER_INCOME = "4100"
SALARIES = "5000"
EMPLOYER_NSSF = "5010"
EMPLOYER_HOUSING_LEVY = "5011"
SCHOLARSHIPS = "5100"
FUEL = "5200"
VEHICLE_MAINTENANCE = "5210"

CHART_OF_ACCOUNTS = [
    (CASH, "Cash on hand", "ASSET", True), (BANK, "Bank account", "ASSET", True),
    (MPESA, "M-Pesa Paybill", "ASSET", True), (PETTY_CASH, "Petty cash", "ASSET", True),
    (POCKET_MONEY_CASH, "Pocket money cash box", "ASSET", True),
    (FEES_RECEIVABLE, "Student fees receivable", "ASSET", False),
    (PAYABLES, "Accounts payable (suppliers)", "LIABILITY", False),
    (POCKET_MONEY_HELD, "Pocket money held for students", "LIABILITY", False),
    (LUNCH_MONEY_HELD, "Lunch money prepaid by parents", "LIABILITY", False),
    (PAYE_PAYABLE, "PAYE payable", "LIABILITY", False), (NSSF_PAYABLE, "NSSF payable", "LIABILITY", False),
    (SHIF_PAYABLE, "SHIF payable", "LIABILITY", False), (HOUSING_LEVY_PAYABLE, "Housing levy payable", "LIABILITY", False),
    (OTHER_DEDUCTIONS_PAYABLE, "Other payroll deductions payable", "LIABILITY", False),
    (NET_SALARIES_PAYABLE, "Net salaries payable", "LIABILITY", False),
    (ACCUMULATED_FUND, "Accumulated fund", "EQUITY", False),
    (TUITION_INCOME, "Tuition fees", "INCOME", False), (BOARDING_INCOME, "Boarding fees", "INCOME", False),
    (TRANSPORT_INCOME, "Transport fees", "INCOME", False), (LUNCH_INCOME, "Lunch sales (daily)", "INCOME", False), (OTHER_FEE_INCOME, "Other fee income", "INCOME", False),
    (OTHER_INCOME, "Other income (donations, hire, sales)", "INCOME", False),
    (SALARIES, "Salaries and wages", "EXPENSE", False), (EMPLOYER_NSSF, "Employer NSSF", "EXPENSE", False),
    (EMPLOYER_HOUSING_LEVY, "Employer housing levy", "EXPENSE", False),
    (SCHOLARSHIPS, "Scholarships and fee waivers", "EXPENSE", False),
    (FUEL, "Fuel", "EXPENSE", False), (VEHICLE_MAINTENANCE, "Vehicle maintenance", "EXPENSE", False),
    ("5300", "Food and catering", "EXPENSE", False), ("5400", "Stationery and teaching materials", "EXPENSE", False),
    ("5500", "Utilities (water, electricity, internet)", "EXPENSE", False), ("5600", "Repairs and maintenance", "EXPENSE", False),
    ("5700", "Lab supplies", "EXPENSE", False), ("5800", "Sports and co-curricular", "EXPENSE", False),
    ("5900", "General and administrative", "EXPENSE", False),
]


def acct(code):
    return Account.objects.get(code=code)


@transaction.atomic
def post(date, memo, lines, reference="", source="", institution=None):
    """lines: iterable of (account_or_code, debit, credit[, department]). Zero lines are dropped."""
    clean = []
    for line in lines:
        account, debit, credit = line[0], Decimal(line[1] or 0), Decimal(line[2] or 0)
        department = line[3] if len(line) > 3 else None
        if not debit and not credit:
            continue
        if isinstance(account, str):
            account = acct(account)
        clean.append((account, debit, credit, department))
    total_d = sum(l[1] for l in clean)
    total_c = sum(l[2] for l in clean)
    if total_d != total_c:
        raise ValidationError(f"Journal does not balance: debits {total_d} ≠ credits {total_c} ({memo})")
    if not clean:
        return None
    entry = JournalEntry.objects.create(date=date, memo=memo[:200], reference=reference[:60], source=source,
                                        institution=institution, created_by=get_current_user())
    JournalLine.objects.bulk_create([
        JournalLine(entry=entry, account=a, debit=d, credit=c, department=dep) for a, d, c, dep in clean
    ])
    return entry


CATEGORY_INCOME = {"TUITION": TUITION_INCOME, "BOARDING": BOARDING_INCOME, "TRANSPORT": TRANSPORT_INCOME,
                   "OTHER": OTHER_FEE_INCOME}


def income_account_for(item):
    return item.income_account or acct(CATEGORY_INCOME.get(item.category, OTHER_FEE_INCOME))


def post_invoice(invoice):
    """Dr fees receivable / Cr income for each charge; Dr scholarships / Cr receivable for each waiver."""
    if invoice.posted:
        return None
    lines = []
    for line in invoice.lines.select_related("item"):
        if line.amount > 0:
            lines += [(FEES_RECEIVABLE, line.amount, 0), (income_account_for(line.item), 0, line.amount)]
        elif line.amount < 0:
            lines += [(SCHOLARSHIPS, -line.amount, 0), (FEES_RECEIVABLE, 0, -line.amount)]
    entry = post(invoice.issued_on, f"Invoice {invoice.number} {invoice.student.full_name}", lines,
                 reference=invoice.number, source="fees", institution=invoice.student.institution)
    type(invoice).objects.filter(pk=invoice.pk).update(posted=True)
    return entry


PAYMENT_ACCOUNT = {"MPESA": MPESA, "BANK": BANK, "CASH": CASH, "CHEQUE": BANK}


def post_payment(payment):
    if payment.posted:
        return None
    entry = post(payment.date, f"Fee payment {payment.receipt_no} {payment.student.full_name}",
                 [(PAYMENT_ACCOUNT[payment.method], payment.amount, 0), (FEES_RECEIVABLE, 0, payment.amount)],
                 reference=payment.reference, source="fees", institution=payment.student.institution)
    type(payment).objects.filter(pk=payment.pk).update(posted=True)
    return entry


def _mark(obj):
    type(obj).objects.filter(pk=obj.pk).update(posted=True)


def post_supplier_bill(bill):
    if bill.posted:
        return None
    entry = post(bill.date, f"Bill {bill.bill_no} {bill.supplier}: {bill.description}",
                 [(bill.account, bill.amount, 0, bill.department), (PAYABLES, 0, bill.amount)],
                 reference=bill.bill_no, source="supplier")
    _mark(bill)
    return entry


def post_supplier_payment(pay):
    if pay.posted:
        return None
    entry = post(pay.date, f"Payment to {pay.bill.supplier} for {pay.bill.bill_no}",
                 [(PAYABLES, pay.amount, 0), (pay.paid_from, 0, pay.amount)], reference=pay.reference, source="supplier")
    _mark(pay)
    return entry


def post_petty_voucher(v):
    if v.posted:
        return None
    entry = post(v.date, f"Petty cash {v.number} {v.payee}: {v.purpose}",
                 [(v.account, v.amount, 0, v.department), (v.fund.account, 0, v.amount)], reference=v.number,
                 source="petty_cash")
    _mark(v)
    return entry


def post_other_income(i):
    if i.posted:
        return None
    entry = post(i.date, f"{i.description} from {i.payer}", [(i.received_into, i.amount, 0), (i.income_account, 0, i.amount)],
                 reference=i.reference, source="income")
    _mark(i)
    return entry


def post_direct_expense(e):
    if e.posted:
        return None
    entry = post(e.date, f"{e.description} to {e.payee}", [(e.account, e.amount, 0, e.department), (e.paid_from, 0, e.amount)],
                 reference=e.reference, source="expense")
    _mark(e)
    return entry


def post_fuel(f):
    if f.posted:
        return None
    entry = post(f.date, f"Fuel {f.vehicle.reg_no} {f.litres}L", [(FUEL, f.amount, 0), (f.paid_from, 0, f.amount)],
                 reference=f.reference or f"FUEL-{f.pk}", source="transport")
    _mark(f)
    return entry


def post_maintenance(m):
    if m.posted:
        return None
    entry = post(m.date, f"{m.get_kind_display()} {m.vehicle.reg_no}: {m.description}",
                 [(VEHICLE_MAINTENANCE, m.cost, 0), (m.paid_from, 0, m.cost)], reference=f"MNT-{m.pk}", source="transport")
    _mark(m)
    return entry


def post_pocket_money(t):
    if t.posted:
        return None
    if t.kind == "DEPOSIT":
        lines = [(POCKET_MONEY_CASH, t.amount, 0), (POCKET_MONEY_HELD, 0, t.amount)]
    else:
        lines = [(POCKET_MONEY_HELD, t.amount, 0), (POCKET_MONEY_CASH, 0, t.amount)]
    entry = post(t.date.date() if hasattr(t.date, "date") else t.date,
                 f"Pocket money {t.get_kind_display().lower()} {t.account.student.full_name}", lines,
                 reference=f"PM-{t.pk}", source="pocket_money")
    _mark(t)
    return entry


def post_lunch(t):
    """Top-up: cash in, held for the parent. Meal served: held money becomes lunch income. Refund reverses a meal."""
    if t.posted:
        return None
    amt = abs(t.amount)
    name = t.account.student.full_name
    if t.kind == "TOPUP":
        lines = [(PAYMENT_ACCOUNT.get(t.method or "CASH", CASH), amt, 0), (LUNCH_MONEY_HELD, 0, amt)]
        memo = f"Lunch top-up {name}"
    elif t.kind == "CHARGE":
        lines = [(LUNCH_MONEY_HELD, amt, 0), (LUNCH_INCOME, 0, amt)]
        memo = f"Lunch served {name}"
    else:
        lines = [(LUNCH_INCOME, amt, 0), (LUNCH_MONEY_HELD, 0, amt)]
        memo = f"Lunch reversed {name}"
    entry = post(t.date, memo, lines, reference=t.reference or f"LUNCH-{t.pk}", source="lunch",
                 institution=t.account.student.institution)
    _mark(t)
    return entry


def post_payroll(run):
    from hr.models import Payslip
    slips = Payslip.objects.filter(run=run)
    tot = {f: sum((getattr(s, f) for s in slips), Decimal("0")) for f in
           ["gross", "nssf", "shif", "housing_levy", "paye", "other_deductions", "net", "employer_nssf", "employer_housing_levy"]}
    import calendar
    import datetime
    date = datetime.date(run.year, run.month, calendar.monthrange(run.year, run.month)[1])
    lines = [
        (SALARIES, tot["gross"], 0), (EMPLOYER_NSSF, tot["employer_nssf"], 0),
        (EMPLOYER_HOUSING_LEVY, tot["employer_housing_levy"], 0),
        (PAYE_PAYABLE, 0, tot["paye"]), (NSSF_PAYABLE, 0, tot["nssf"] + tot["employer_nssf"]),
        (SHIF_PAYABLE, 0, tot["shif"]), (HOUSING_LEVY_PAYABLE, 0, tot["housing_levy"] + tot["employer_housing_levy"]),
        (OTHER_DEDUCTIONS_PAYABLE, 0, tot["other_deductions"]), (NET_SALARIES_PAYABLE, 0, tot["net"]),
    ]
    return post(date, f"Payroll {run.year}-{run.month:02d}", lines, reference=f"PAY-{run.year}{run.month:02d}", source="payroll")

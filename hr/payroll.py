"""Payroll with Kenyan statutory deductions. All rates come from StatutorySetting and TaxBand, so they can be updated
without code changes when KRA, NSSF or SHA publish new rates."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from .models import PayrollRun, Payslip, Staff, StatutorySetting, TaxBand

ZERO = Decimal("0")

# Defaults seeded on first setup. Verify against current KRA / NSSF / SHA notices before relying on them.
DEFAULT_SETTINGS = [
    ("NSSF_RATE", "6", "NSSF employee rate, % of pensionable pay (employer matches)"),
    ("NSSF_UPPER_LIMIT", "72000", "NSSF upper earnings limit per month (KES)"),
    ("SHIF_RATE", "2.75", "SHIF rate, % of gross pay"),
    ("SHIF_MINIMUM", "300", "SHIF minimum monthly contribution (KES)"),
    ("HOUSING_LEVY_RATE", "1.5", "Affordable Housing Levy, % of gross (employee; employer matches)"),
    ("PERSONAL_RELIEF", "2400", "PAYE personal relief per month (KES)"),
    ("SHIF_DEDUCTIBLE", "1", "1 = SHIF is deducted before PAYE is computed"),
    ("HOUSING_LEVY_DEDUCTIBLE", "1", "1 = Housing levy is deducted before PAYE is computed"),
]
DEFAULT_BANDS = [("0", "24000", "10"), ("24000.01", "32333", "25"), ("32333.01", "500000", "30"),
                 ("500000.01", "800000", "32.5"), ("800000.01", None, "35")]


def m(x):
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def paye_on(taxable):
    tax = ZERO
    for b in TaxBand.objects.all():
        if taxable < b.lower:
            break
        top = taxable if b.upper is None else min(taxable, b.upper)
        width = top - (b.lower - Decimal("0.01") if b.lower > 0 else ZERO)
        if width > 0:
            tax += width * b.rate / 100
    return m(tax)


def compute(staff):
    S = StatutorySetting.get
    earnings = [(p.name, p.amount, p.taxable) for p in staff.pay_items.filter(active=True, kind="EARNING")]
    deductions = [(p.name, p.amount) for p in staff.pay_items.filter(active=True, kind="DEDUCTION")]
    basic = staff.basic_salary
    allowances = sum((a for _, a, t in earnings if t), ZERO)
    non_taxable = sum((a for _, a, t in earnings if not t), ZERO)
    gross = basic + allowances + non_taxable
    taxable_gross = basic + allowances
    nssf = m(min(taxable_gross, S("NSSF_UPPER_LIMIT")) * S("NSSF_RATE") / 100)
    shif = m(max(gross * S("SHIF_RATE") / 100, S("SHIF_MINIMUM"))) if gross > 0 else ZERO
    housing = m(gross * S("HOUSING_LEVY_RATE") / 100)
    taxable = taxable_gross - nssf
    if S("SHIF_DEDUCTIBLE") == 1:
        taxable -= shif
    if S("HOUSING_LEVY_DEDUCTIBLE") == 1:
        taxable -= housing
    taxable = max(taxable, ZERO)
    paye_gross = paye_on(taxable)
    relief = min(S("PERSONAL_RELIEF"), paye_gross)
    paye = paye_gross - relief
    other = sum((a for _, a in deductions), ZERO)
    net = gross - nssf - shif - housing - paye - other
    lines = ([{"name": n, "amount": str(a), "kind": "earning", "taxable": t} for n, a, t in earnings]
             + [{"name": n, "amount": str(a), "kind": "deduction"} for n, a in deductions])
    return dict(basic=basic, allowances=allowances, non_taxable=non_taxable, gross=gross, nssf=nssf, shif=shif,
                housing_levy=housing, taxable_pay=taxable, paye_before_relief=paye_gross, personal_relief=relief,
                paye=paye, other_deductions=other, net=net, employer_nssf=nssf, employer_housing_levy=housing, lines=lines)


@transaction.atomic
def generate(run):
    if run.status != "DRAFT":
        raise ValueError("Only draft payroll runs can be regenerated.")
    run.payslips.all().delete()
    count = 0
    for staff in Staff.objects.filter(active=True, employer=Staff.Employer.BOM):
        values = compute(staff)
        if values["gross"] <= 0:
            continue
        Payslip.objects.create(run=run, staff=staff, **values)
        count += 1
    return count


@transaction.atomic
def approve_and_post(run, user):
    from finance.posting import post_payroll
    if run.status == "POSTED":
        raise ValueError("Already posted.")
    if not run.payslips.exists():
        raise ValueError("Generate payslips first.")
    run.status, run.approved_by = "POSTED", user
    run.save(update_fields=["status", "approved_by"])
    post_payroll(run)
    return run

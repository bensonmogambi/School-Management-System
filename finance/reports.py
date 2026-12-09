"""Accountant reports: trial balance, income statement, cash flow, budget vs actual."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Sum

from .models import Account, Budget, JournalLine

ZERO = Decimal("0")


def trial_balance(as_of):
    rows, total_d, total_c = [], ZERO, ZERO
    agg = (JournalLine.objects.filter(entry__date__lte=as_of).values("account")
           .annotate(d=Sum("debit"), c=Sum("credit")))
    sums = {a["account"]: (a["d"] or ZERO, a["c"] or ZERO) for a in agg}
    for acct in Account.objects.all():
        d, c = sums.get(acct.pk, (ZERO, ZERO))
        net = d - c
        if net == 0:
            continue
        dr, cr = (net, ZERO) if net > 0 else (ZERO, -net)
        rows.append({"account": acct, "debit": dr, "credit": cr})
        total_d += dr
        total_c += cr
    return {"rows": rows, "total_debit": total_d, "total_credit": total_c, "balanced": total_d == total_c}


def _movement(types, start, end):
    agg = (JournalLine.objects.filter(entry__date__gte=start, entry__date__lte=end, account__type__in=types)
           .values("account").annotate(d=Sum("debit"), c=Sum("credit")))
    return {a["account"]: (a["d"] or ZERO, a["c"] or ZERO) for a in agg}


def income_statement(start, end):
    mov = _movement(["INCOME", "EXPENSE"], start, end)
    income, expense = [], []
    for acct in Account.objects.filter(type__in=["INCOME", "EXPENSE"]):
        d, c = mov.get(acct.pk, (ZERO, ZERO))
        amount = c - d if acct.type == "INCOME" else d - c
        if amount:
            (income if acct.type == "INCOME" else expense).append({"account": acct, "amount": amount})
    ti = sum((r["amount"] for r in income), ZERO)
    te = sum((r["amount"] for r in expense), ZERO)
    return {"income": income, "expense": expense, "total_income": ti, "total_expense": te, "surplus": ti - te}


def cash_flow(start, end):
    """Direct method: every cash movement, classified by the account on the other side of the entry."""
    cash_ids = set(Account.objects.filter(is_cash=True).values_list("pk", flat=True))

    def cash_balance(before):
        agg = JournalLine.objects.filter(account_id__in=cash_ids, entry__date__lt=before).aggregate(d=Sum("debit"), c=Sum("credit"))
        return (agg["d"] or ZERO) - (agg["c"] or ZERO)

    import datetime
    opening = cash_balance(start)
    closing = cash_balance(end + datetime.timedelta(days=1))
    inflows, outflows = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    lines = (JournalLine.objects.filter(entry__date__gte=start, entry__date__lte=end)
             .select_related("account", "entry").order_by("entry_id"))
    by_entry = defaultdict(list)
    for l in lines:
        by_entry[l.entry_id].append(l)
    for entry_lines in by_entry.values():
        cash_net = sum((l.debit - l.credit for l in entry_lines if l.account_id in cash_ids), ZERO)
        if cash_net == 0:
            continue  # transfers between cash accounts, or no cash at all
        others = [l for l in entry_lines if l.account_id not in cash_ids]
        weight = sum((abs(l.debit - l.credit) for l in others), ZERO) or Decimal("1")
        for l in others:
            share = cash_net * abs(l.debit - l.credit) / weight
            label = l.account.name
            if share > 0:
                inflows[label] += share
            else:
                outflows[label] += -share
    tin, tout = sum(inflows.values(), ZERO), sum(outflows.values(), ZERO)
    return {"opening": opening, "closing": closing,
            "inflows": sorted(inflows.items(), key=lambda x: -x[1]), "outflows": sorted(outflows.items(), key=lambda x: -x[1]),
            "total_in": tin, "total_out": tout, "net": tin - tout}


def budget_vs_actual(year):
    rows = []
    for b in Budget.objects.filter(year=year).select_related("department", "account"):
        actual = b.actual()
        rows.append({"budget": b, "actual": actual, "remaining": b.amount - actual,
                     "used_pct": float(actual * 100 / b.amount) if b.amount else 0})
    return rows

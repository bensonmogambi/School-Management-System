import datetime

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import AcademicYear, Role, Term
from core.permissions import FINANCE, role_required

from . import posting, reports
from .approvals import decide
from .models import Account, JournalEntry, SpendRequest, SupplierBill


def _period(request):
    term = Term.current()
    today = timezone.localdate()
    default_start = term.opens if term else today.replace(month=1, day=1)
    start = request.GET.get("start")
    end = request.GET.get("end")
    start = datetime.date.fromisoformat(start) if start else default_start
    end = datetime.date.fromisoformat(end) if end else today
    return start, end


@role_required(FINANCE)
def finance_home(request):
    start, end = _period(request)
    cash = [(a, a.balance()) for a in Account.objects.filter(is_cash=True, active=True)]
    inc = reports.income_statement(start, end)
    receivable = Account.by_code(posting.FEES_RECEIVABLE).balance()
    payable = Account.by_code(posting.PAYABLES).balance()
    bills_due = [b for b in SupplierBill.objects.select_related("supplier").order_by("due_on") if b.outstanding > 0][:10]
    year = AcademicYear.objects.filter(is_current=True).first()
    budgets = reports.budget_vs_actual(year) if year else []
    return render(request, "finance/home.html", {
        "title": "Finance overview", "start": start, "end": end, "cash": cash, "cash_total": sum(b for _, b in cash),
        "inc": inc, "receivable": receivable, "payable": payable, "bills_due": bills_due,
        "pending": SpendRequest.objects.filter(status="PENDING").count(),
        "budgets_over": [b for b in budgets if b["used_pct"] >= 90],
        "recent": JournalEntry.objects.prefetch_related("lines__account")[:12]})


@role_required(FINANCE)
def trial_balance(request):
    _, end = _period(request)
    return render(request, "finance/trial_balance.html", {"title": "Trial balance", "end": end, "tb": reports.trial_balance(end)})


@role_required(FINANCE)
def income_statement(request):
    start, end = _period(request)
    return render(request, "finance/income_statement.html", {"title": "Income statement", "start": start, "end": end,
                                                             "r": reports.income_statement(start, end)})


@role_required(FINANCE)
def cash_flow(request):
    start, end = _period(request)
    return render(request, "finance/cash_flow.html", {"title": "Cash flow", "start": start, "end": end,
                                                      "r": reports.cash_flow(start, end)})


@role_required(FINANCE)
def budgets(request):
    year = AcademicYear.objects.filter(pk=request.GET.get("year")).first() or AcademicYear.objects.filter(is_current=True).first()
    return render(request, "finance/budgets.html", {"title": "Budgets vs actual", "year": year,
                                                    "years": AcademicYear.objects.all(),
                                                    "rows": reports.budget_vs_actual(year) if year else []})


@role_required((Role.DIRECTOR, Role.PRINCIPAL, Role.BURSAR, Role.DEPUTY))
def approvals(request):
    if request.method == "POST":
        req = get_object_or_404(SpendRequest, pk=request.POST["request"])
        try:
            decide(req, request.user, request.POST.get("decision") == "approve", request.POST.get("comment", ""))
            messages.success(request, f"Recorded your decision on '{req.description}'.")
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        return redirect("approvals")
    pending = []
    for r in SpendRequest.objects.filter(status="PENDING").select_related("requested_by", "department", "account"):
        rule = r.next_rule()
        pending.append({"r": r, "rule": rule, "mine": rule is not None and (request.user.is_superuser or rule.approver_role == request.user.role),
                        "decisions": r.decisions.select_related("decided_by")})
    mine = SpendRequest.objects.filter(requested_by=request.user)[:20]
    return render(request, "finance/approvals.html", {"title": "Spending approvals", "pending": pending, "mine": mine,
                                                      "roles": dict(Role.choices)})

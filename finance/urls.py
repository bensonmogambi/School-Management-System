from django.urls import path

from . import views

urlpatterns = [
    path("", views.finance_home, name="finance_home"),
    path("trial-balance/", views.trial_balance, name="trial_balance"),
    path("income-statement/", views.income_statement, name="income_statement"),
    path("cash-flow/", views.cash_flow, name="cash_flow"),
    path("budgets/", views.budgets, name="budgets"),
    path("approvals/", views.approvals, name="approvals"),
]

"""Sidebar menu, filtered by role."""
from django.urls import reverse

from .models import Role
from .permissions import (ACADEMIC, BOARDING, FINANCE, GATE, HR_ROLES, LEADERSHIP, STORE, TRANSPORT, user_has_role)

R = Role
MENU = [
    ("Overview", [
        ("Dashboard", "home", None),
        ("Notifications", "notifications", None),
    ]),
    ("Students", [
        ("Find a student", "student_list", LEADERSHIP + (R.TEACHER, R.BURSAR, R.MATRON, R.NURSE, R.GATE)),
        ("Students present today", "present_today", LEADERSHIP + (R.TEACHER,)),
        ("Take class attendance", "attendance_pick", ACADEMIC),
        ("Admissions", "/admin/students/application/", LEADERSHIP),
        ("Sick bay", "/admin/students/sickbayvisit/", LEADERSHIP + (R.NURSE, R.MATRON)),
        ("Discipline", "/admin/students/disciplinerecord/", (R.PRINCIPAL, R.DEPUTY)),
    ]),
    ("Academics", [
        ("Enter marks", "marks_pick", ACADEMIC),
        ("Results and ranking", "results_pick", ACADEMIC),
        ("Report cards", "reports_pick", ACADEMIC),
        ("Timetable", "timetable", ACADEMIC),
        ("Substitutions", "substitutions", LEADERSHIP),
        ("Homework", "/admin/academics/homework/", ACADEMIC),
    ]),
    ("Fees", [
        ("Fees overview", "fees_home", FINANCE + (R.DEPUTY,)),
        ("Record a payment", "payment_new", FINANCE),
        ("Daily lunch", "lunch", FINANCE + (R.DEPUTY, R.TEACHER)),
        ("Generate invoices", "generate_invoices", FINANCE),
        ("Arrears aging", "arrears", FINANCE + (R.DEPUTY,)),
        ("Unmatched M-Pesa", "/admin/fees/mpesatransaction/?payment__isempty=1&lunch_topup__isempty=1", FINANCE),
        ("Scholarships", "scholarship_review", FINANCE + (R.DEPUTY,)),
    ]),
    ("Finance", [
        ("Finance overview", "finance_home", FINANCE),
        ("Approvals", "approvals", (R.DIRECTOR, R.PRINCIPAL, R.BURSAR, R.DEPUTY)),
        ("Income statement", "income_statement", FINANCE),
        ("Cash flow", "cash_flow", FINANCE),
        ("Trial balance", "trial_balance", FINANCE),
        ("Budgets", "budgets", FINANCE),
    ]),
    ("HR and payroll", [
        ("Staff present today", "staff_present", HR_ROLES + LEADERSHIP),
        ("Clock-in kiosk", "clock_kiosk", HR_ROLES + (R.GATE,)),
        ("Payroll", "/admin/hr/payrollrun/", HR_ROLES + (R.BURSAR,)),
        ("Expiring documents", "expiring_documents", HR_ROLES + (R.TRANSPORT,)),
        ("Leave", "/admin/hr/leaverequest/", HR_ROLES + LEADERSHIP),
    ]),
    ("Boarding", [
        ("Dorms and roll call", "boarding_home", BOARDING),
        ("Canteen (pocket money)", "canteen", BOARDING + (R.BURSAR,)),
        ("Exeats", "/admin/boarding/exeat/", BOARDING),
        ("Travel lists", "/admin/boarding/travellist/", BOARDING),
    ]),
    ("Transport", [
        ("Bus check-in", "bus_pick", TRANSPORT),
        ("Transport overview", "transport_home", TRANSPORT + (R.BURSAR,)),
        ("Route profitability", "route_profitability", TRANSPORT + (R.BURSAR,)),
        ("Live bus map", "live_map", TRANSPORT + LEADERSHIP),
        ("Trips and tours", "/admin/transport/schooltrip/", TRANSPORT + LEADERSHIP),
    ]),
    ("Gate", [
        ("Gate desk", "gate_desk", GATE),
        ("Kindergarten pickup", "pickup_check", GATE + (R.TEACHER,)),
    ]),
    ("Operations", [
        ("Store", "/admin/operations/storeitem/", STORE),
        ("Library", "/admin/operations/loan/", (R.LIBRARIAN, R.PRINCIPAL, R.DIRECTOR)),
    ]),
    ("Parent portal", [
        ("My children", "portal_home", (R.PARENT,)),
    ]),
    ("System", [
        ("All records (admin)", "/admin/", tuple(r for r in Role.values if r != R.PARENT)),
        ("Audit log", "/admin/core/auditlog/", (R.DIRECTOR, R.PRINCIPAL)),
    ]),
]


def menu_for(user, path):
    sections = []
    for title, items in MENU:
        links = []
        for label, target, roles in items:
            if roles is not None and not user_has_role(user, roles):
                continue
            if user.role == R.PARENT and roles is None and target == "home":
                target = "portal_home"
            url = target if target.startswith("/") else reverse(target)
            links.append({"label": label, "url": url, "active": path == url})
        if links:
            sections.append({"title": title, "links": links})
    return sections

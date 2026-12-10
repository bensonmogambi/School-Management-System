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
        ("Admit a student", "student_admit", LEADERSHIP),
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
        ("Staff records", "/admin/hr/staff/", HR_ROLES),
        ("Add staff member", "/admin/hr/staff/add/", HR_ROLES),
        ("Login accounts", "/admin/core/user/", HR_ROLES),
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


# Outline icons (24x24, drawn with stroke) for each sidebar section.
ICONS = {
    "Overview": "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z",
    "Students": "M16 20v-1.5A3.5 3.5 0 0 0 12.5 15h-5A3.5 3.5 0 0 0 4 18.5V20M10 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M20 20v-1.5a3.5 3.5 0 0 0-2.5-3.35M15.5 4.15a3.5 3.5 0 0 1 0 6.7",
    "Academics": "M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5zM4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5",
    "Fees": "M3 7h18v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM3 7l2-3h14l2 3M16 13.5h.01",
    "Finance": "M4 20V10M10 20V4M16 20v-7M22 20H2",
    "HR and payroll": "M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2M3 8a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM3 13h18",
    "Boarding": "M3 19V6M3 15h18v4M21 15v-3a3 3 0 0 0-3-3h-7v6M7 12a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3",
    "Transport": "M5 17V6a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v11M5 12h14M5 17h14v2H5zM8 20v1M16 20v1M8 15h.01M16 15h.01",
    "Gate": "M12 3 4 6v6c0 4.5 3.4 8.2 8 9 4.6-.8 8-4.5 8-9V6zM9 12l2 2 4-4",
    "Operations": "M21 8 12 3 3 8v8l9 5 9-5zM3 8l9 5 9-5M12 13v8",
    "Parent portal": "M20.8 5.6a5 5 0 0 0-7.1 0L12 7.3l-1.7-1.7a5 5 0 0 0-7.1 7.1L12 21.5l8.8-8.8a5 5 0 0 0 0-7.1",
    "System": "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1",
}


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
            sections.append({"title": title, "links": links, "icon": ICONS.get(title, ""),
                             "open": any(l["active"] for l in links)})
    return sections

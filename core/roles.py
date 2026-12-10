"""Maps each role to the records it may view or change in the back office. Applied by `manage.py setup_roles`
and automatically whenever a user's role is saved."""
from django.contrib.auth.models import Group, Permission

from .models import Role

ALL = ("view", "add", "change", "delete")
EDIT = ("view", "add", "change")
VIEW = ("view",)

ALL_APPS = ["core", "students", "academics", "attendance", "fees", "finance", "hr", "boarding", "transport", "gate", "operations"]

# (app_label, model_name or "*", actions)
ROLE_PERMISSIONS = {
    Role.DIRECTOR: [(a, "*", EDIT) for a in ALL_APPS],
    Role.PRINCIPAL: [(a, "*", EDIT) for a in ALL_APPS],
    Role.DEPUTY: [("students", "*", EDIT), ("academics", "*", EDIT), ("attendance", "*", EDIT), ("boarding", "*", EDIT),
                  ("gate", "*", EDIT), ("fees", "invoice", VIEW), ("fees", "payment", VIEW), ("fees", "scholarship", VIEW),
                  ("hr", "staff", VIEW), ("hr", "leaverequest", EDIT), ("hr", "appraisal", EDIT), ("core", "term", VIEW),
                  ("transport", "studenttransport", VIEW), ("transport", "schooltrip", VIEW), ("operations", "*", VIEW)],
    Role.BURSAR: [("fees", "*", ALL), ("finance", "*", ALL), ("students", "student", VIEW), ("students", "guardian", VIEW),
                  ("transport", "fuellog", EDIT), ("transport", "maintenancelog", EDIT), ("transport", "route", VIEW),
                  ("boarding", "pocketmoneyaccount", EDIT), ("boarding", "pocketmoneytransaction", EDIT),
                  ("operations", "storeitem", VIEW), ("operations", "stockmovement", VIEW), ("hr", "payrollrun", VIEW),
                  ("hr", "payslip", VIEW), ("core", "term", VIEW), ("core", "smsmessage", VIEW)],
    Role.HR: [("hr", "*", ALL), ("core", "user", EDIT), ("core", "institution", VIEW)],
    Role.TEACHER: [("students", "student", VIEW), ("students", "stream", VIEW), ("students", "subject", VIEW),
                   ("academics", "homework", ALL), ("academics", "homeworksubmission", EDIT), ("academics", "mark", EDIT),
                   ("academics", "reportcomment", EDIT), ("academics", "exam", VIEW), ("academics", "timetableslot", VIEW),
                   ("academics", "teacherallocation", VIEW), ("attendance", "classattendance", EDIT)],
    Role.MATRON: [("boarding", "*", EDIT), ("attendance", "boardingrollcall", EDIT), ("students", "student", VIEW),
                  ("students", "sickbayvisit", EDIT)],
    Role.GATE: [("gate", "*", EDIT), ("boarding", "exeat", VIEW), ("students", "student", VIEW)],
    Role.TRANSPORT: [("transport", "*", ALL), ("hr", "staff", VIEW), ("hr", "staffdocument", EDIT),
                     ("students", "student", VIEW), ("core", "device", EDIT)],
    Role.NURSE: [("students", "sickbayvisit", ALL), ("students", "student", VIEW)],
    Role.STORE: [("operations", "storeitem", ALL), ("operations", "stockmovement", ALL), ("finance", "supplier", VIEW)],
    Role.LIBRARIAN: [("operations", "book", ALL), ("operations", "loan", ALL), ("students", "student", VIEW)],
    Role.ADMIN: [(a, "*", ALL) for a in ALL_APPS],
    Role.PARENT: [],
}


def _perms_for(rules):
    perms = Permission.objects.none()
    for app, model, actions in rules:
        qs = Permission.objects.filter(content_type__app_label=app,
                                       codename__regex=r"^(%s)_" % "|".join(actions))
        if model != "*":
            qs = qs.filter(content_type__model=model)
        perms = perms | qs
    return perms.distinct()


def setup_groups():
    for role, rules in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=Role(role).label)
        group.permissions.set(_perms_for(rules))


def sync_user(user):
    """Put the user in their role's group and give back-office access to staff roles."""
    groups = {Role(r).label for r in ROLE_PERMISSIONS}
    user.groups.remove(*Group.objects.filter(name__in=groups))
    group = Group.objects.filter(name=Role(user.role).label).first()
    if group:
        user.groups.add(group)

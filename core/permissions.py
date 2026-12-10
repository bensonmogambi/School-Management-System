"""Role-based access helpers used by views and the admin."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import Institution, Role

# Who may do what. Superusers and ADMIN may do everything.
LEADERSHIP = (Role.DIRECTOR, Role.PRINCIPAL, Role.DEPUTY)
ACADEMIC = LEADERSHIP + (Role.TEACHER,)
FINANCE = (Role.DIRECTOR, Role.PRINCIPAL, Role.BURSAR)
HR_ROLES = (Role.DIRECTOR, Role.PRINCIPAL, Role.HR)
BOARDING = LEADERSHIP + (Role.MATRON,)
TRANSPORT = (Role.DIRECTOR, Role.PRINCIPAL, Role.TRANSPORT)
GATE = LEADERSHIP + (Role.GATE,)
DISCIPLINE = (Role.PRINCIPAL, Role.DEPUTY)  # Director excluded on purpose: the spec limits it to deputies and the Principal.
HEALTH = LEADERSHIP + (Role.NURSE, Role.MATRON)
STORE = (Role.DIRECTOR, Role.PRINCIPAL, Role.BURSAR, Role.STORE)
LIBRARY = ACADEMIC + (Role.LIBRARIAN,)
STAFF_ROLES = [r for r in Role.values if r != Role.PARENT]


def user_has_role(user, roles):
    if not user.is_authenticated:
        return False
    return user.is_superuser or user.role == Role.ADMIN or user.role in roles


def role_required(*roles):
    flat = []
    for r in roles:
        flat.extend(r if isinstance(r, (list, tuple)) else [r])

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not user_has_role(request.user, flat):
                raise PermissionDenied("Your role does not have access to this page.")
            return view(request, *args, **kwargs)
        wrapped.allowed_roles = tuple(flat)  # read by can_open() to hide links a user could not follow
        return wrapped
    return decorator


def can_open(user, url):
    """Whether this user may open an address in the app: used to show only links and buttons that work for them.
    Back-office addresses are checked against model permissions; app pages against the roles their view allows."""
    from urllib.parse import urlparse

    from django.urls import Resolver404, resolve
    if not user.is_authenticated:
        return False
    path = urlparse(url).path
    if path.startswith("/admin/"):
        parts = [p for p in path.split("/") if p]
        if len(parts) < 3:
            return user.is_staff
        app, model = parts[1], parts[2]
        action = "add" if parts[-1] == "add" else "view"
        return user.has_perm(f"{app}.{action}_{model}") or (action == "view" and user.has_perm(f"{app}.change_{model}"))
    try:
        func = resolve(path).func
    except Resolver404:
        return False
    roles = getattr(func, "allowed_roles", None)
    return True if roles is None else user_has_role(user, roles)


def staff_required(view):
    return role_required(*STAFF_ROLES)(view)


def visible_institutions(user):
    """Institutions this user may see. School-wide roles see all; others only their own."""
    qs = Institution.objects.all()
    if user.is_superuser or user.is_school_wide:
        return qs
    if user.institution_id:
        return qs.filter(pk=user.institution_id)
    return qs.none()


def scope_by_institution(qs, user, field="institution"):
    if user.is_superuser or user.is_school_wide:
        return qs
    return qs.filter(**{f"{field}__in": visible_institutions(user)})

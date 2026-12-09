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
        return wrapped
    return decorator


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

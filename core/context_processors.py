from django.conf import settings


def school(request):
    ctx = {"SCHOOL_NAME": settings.SCHOOL_NAME, "CURRENCY": settings.CURRENCY}
    user = getattr(request, "user", None)
    if settings.DEMO_MODE and not (user and user.is_authenticated) and request.path == "/accounts/login/":
        ctx["demo_accounts"] = demo_accounts()
        ctx["DEMO_PASSWORD"] = settings.DEMO_PASSWORD
    if user is not None and user.is_authenticated:
        from .nav import menu_for
        ctx["unread_notifications"] = user.notifications.filter(read=False).count()
        ctx["menu"] = menu_for(user, request.path)
    return ctx


def demo_accounts():
    """One active account per role, for the demo sign-in buttons."""
    from .models import Role, User
    seen, accounts = set(), []
    for u in User.objects.filter(is_active=True, is_superuser=False).select_related("institution").order_by("username"):
        key = (u.role, u.institution_id) if u.role == Role.DEPUTY else u.role
        if key in seen:
            continue
        seen.add(key)
        accounts.append({"username": u.username, "role": u.get_role_display(),
                         "detail": u.institution.name if u.institution_id else (u.get_full_name() or u.username)})
    labels = {r.label: i for i, r in enumerate(Role)}
    return sorted(accounts, key=lambda a: labels.get(a["role"], len(labels)))

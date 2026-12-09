from django.conf import settings


def school(request):
    ctx = {"SCHOOL_NAME": settings.SCHOOL_NAME, "CURRENCY": settings.CURRENCY}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        from .nav import menu_for
        ctx["unread_notifications"] = user.notifications.filter(read=False).count()
        ctx["menu"] = menu_for(user, request.path)
    return ctx

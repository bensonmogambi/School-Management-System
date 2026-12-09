"""Audit log: records who created, changed or deleted any record in the school's apps, and when."""
import datetime
import decimal

from django.contrib.auth.signals import user_logged_in
from django.db.models.fields.files import FieldFile
from django.db.models.signals import post_delete, post_save, pre_save

from .middleware import get_current_ip, get_current_user

AUDITED_APPS = {"core", "students", "academics", "attendance", "fees", "finance", "hr", "boarding",
                "transport", "gate", "operations", "portal"}
SKIP_MODELS = {"AuditLog", "SmsMessage", "Notification", "GpsPing"}
SKIP_FIELDS = {"password", "clock_pin", "last_login", "token", "qr_token"}


def _serialise(value):
    if isinstance(value, (datetime.date, datetime.datetime, datetime.time)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, FieldFile):
        return value.name or ""
    return value if isinstance(value, (int, float, str, bool, type(None))) else str(value)


def _snapshot(instance):
    data = {}
    for f in instance._meta.concrete_fields:
        if f.name in SKIP_FIELDS:
            continue
        data[f.name] = _serialise(getattr(instance, f.attname))
    return data


def _audited(sender):
    meta = sender._meta
    return meta.app_label in AUDITED_APPS and sender.__name__ not in SKIP_MODELS


def _write(action, instance, changes):
    from .models import AuditLog
    try:
        repr_ = str(instance)[:255]
    except Exception:
        repr_ = ""
    AuditLog.objects.create(
        user=get_current_user(), action=action, model=f"{instance._meta.app_label}.{instance.__class__.__name__}",
        object_id=str(instance.pk), object_repr=repr_, changes=changes, ip_address=get_current_ip(),
    )


def on_pre_save(sender, instance, **kwargs):
    if not _audited(sender) or not instance.pk:
        return
    try:
        old = sender.objects.get(pk=instance.pk)
        instance._audit_before = _snapshot(old)
    except sender.DoesNotExist:
        instance._audit_before = None


def on_post_save(sender, instance, created, **kwargs):
    if not _audited(sender):
        return
    after = _snapshot(instance)
    if created:
        _write("create", instance, {"after": after})
        return
    before = getattr(instance, "_audit_before", None) or {}
    diff = {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}
    if diff:
        _write("update", instance, diff)


def on_post_delete(sender, instance, **kwargs):
    if _audited(sender):
        _write("delete", instance, {"before": _snapshot(instance)})


def on_login(sender, request, user, **kwargs):
    from .models import AuditLog
    AuditLog.objects.create(user=user, action="login", model="core.User", object_id=str(user.pk),
                            object_repr=str(user), ip_address=request.META.get("REMOTE_ADDR"))


def log_sensitive_view(user, instance, note=""):
    """Call when someone opens a sensitive record (discipline, medical)."""
    from .models import AuditLog
    AuditLog.objects.create(user=user, action="view", model=f"{instance._meta.app_label}.{instance.__class__.__name__}",
                            object_id=str(instance.pk), object_repr=str(instance)[:255], changes={"note": note})


def connect():
    pre_save.connect(on_pre_save, dispatch_uid="audit_pre_save")
    post_save.connect(on_post_save, dispatch_uid="audit_post_save")
    post_delete.connect(on_post_delete, dispatch_uid="audit_post_delete")
    user_logged_in.connect(on_login, dispatch_uid="audit_login")

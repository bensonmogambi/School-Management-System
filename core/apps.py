from django.apps import AppConfig
from django.db.models.signals import post_save


def _sync_role(sender, instance, created, **kwargs):
    from .models import Role
    from .roles import sync_user
    is_staff = instance.role != Role.PARENT or instance.is_superuser
    if instance.is_staff != is_staff:
        type(instance).objects.filter(pk=instance.pk).update(is_staff=is_staff)
    sync_user(instance)


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "School setup and access"

    def ready(self):
        from . import audit
        audit.connect()
        post_save.connect(_sync_role, sender=self.get_model("User"), dispatch_uid="sync_user_role")

from django.contrib import admin

from .permissions import visible_institutions


class ScopedAdmin(admin.ModelAdmin):
    """Limits records to the institutions the signed-in user may see (deputies and teachers see only their own)."""
    institution_path = None

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        u = request.user
        if self.institution_path and not (u.is_superuser or u.is_school_wide):
            qs = qs.filter(**{f"{self.institution_path}__in": visible_institutions(u)})
        return qs

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        u = request.user
        if not (u.is_superuser or u.is_school_wide):
            insts = visible_institutions(u)
            model = db_field.related_model.__name__
            if model == "Student":
                kwargs["queryset"] = db_field.related_model.objects.filter(institution__in=insts)
            elif model == "Stream":
                kwargs["queryset"] = db_field.related_model.objects.filter(grade__institution__in=insts)
            elif model == "Institution":
                kwargs["queryset"] = insts
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# --- Related-record links in the back office ------------------------------------------------------------
# On a read-only field Django links a related record (a class, an institution, a user) to its edit page even
# when the person viewing cannot open that page, so the click ends in "403 Forbidden". Show plain text instead.
import contextvars  # noqa: E402

from django.contrib import admin as _admin  # noqa: E402
from django.contrib.admin import helpers as _helpers  # noqa: E402

_current_request = contextvars.ContextVar("admin_request", default=None)
_each_context = _admin.AdminSite.each_context


def _each_context_remembering_request(self, request):
    _current_request.set(request)
    return _each_context(self, request)


_get_admin_url = _helpers.AdminReadonlyField.get_admin_url


def _get_admin_url_if_allowed(self, remote_field, remote_obj):
    request = _current_request.get()
    opts = remote_field.model._meta
    if request is not None and not (request.user.has_perm(f"{opts.app_label}.view_{opts.model_name}")
                                    or request.user.has_perm(f"{opts.app_label}.change_{opts.model_name}")):
        return str(remote_obj)
    return _get_admin_url(self, remote_field, remote_obj)


_admin.AdminSite.each_context = _each_context_remembering_request
_helpers.AdminReadonlyField.get_admin_url = _get_admin_url_if_allowed

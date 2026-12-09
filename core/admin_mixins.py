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

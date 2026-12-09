from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import FileResponse
from django.urls import include, path

from core import views as core_views


def service_worker(request):
    resp = FileResponse(open(settings.BASE_DIR / "static" / "js" / "sw.js", "rb"), content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    resp["Cache-Control"] = "no-cache"
    return resp


urlpatterns = [
    path("", core_views.home, name="home"),
    path("notifications/", core_views.notifications, name="notifications"),
    path("sw.js", service_worker),
    path("accounts/", include("django.contrib.auth.urls")),
    path("admin/", admin.site.urls),
    path("students/", include("students.urls")),
    path("attendance/", include("attendance.urls")),
    path("academics/", include("academics.urls")),
    path("fees/", include("fees.urls")),
    path("finance/", include("finance.urls")),
    path("hr/", include("hr.urls")),
    path("boarding/", include("boarding.urls")),
    path("transport/", include("transport.urls")),
    path("gate/", include("gate.urls")),
    path("portal/", include("portal.urls")),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

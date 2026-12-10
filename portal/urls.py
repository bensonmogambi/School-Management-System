from django.urls import path

from . import views

urlpatterns = [
    path("", views.portal_home, name="portal_home"),
    path("child/<int:pk>/", views.child, name="portal_child"),
    path("child/<int:pk>/report/<int:term_id>/", views.report, name="portal_report"),
    path("child/<int:pk>/report/<int:term_id>/pdf/", views.report_pdf, name="portal_report_pdf"),
    path("child/<int:pk>/pay/", views.pay, name="portal_pay"),
]

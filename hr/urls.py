from django.urls import path

from . import views

urlpatterns = [
    path("", views.staff_present, name="staff_present"),
    path("clock/", views.clock_kiosk, name="clock_kiosk"),
    path("api/biometric/", views.biometric_punch, name="biometric_punch"),
    path("badge/<int:pk>/", views.badge, name="staff_badge"),
    path("payroll/<int:pk>/", views.payroll_run, name="payroll_run"),
    path("payslip/<int:pk>/", views.payslip, name="payslip"),
    path("my-payslips/", views.my_payslips, name="my_payslips"),
    path("documents/", views.expiring_documents, name="expiring_documents"),
]

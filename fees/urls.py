from django.urls import path

from . import views

urlpatterns = [
    path("", views.fees_home, name="fees_home"),
    path("pay/", views.payment_new, name="payment_new"),
    path("receipt/<int:pk>/", views.receipt, name="receipt"),
    path("statement/<int:student_id>/", views.statement, name="statement"),
    path("invoices/generate/", views.generate_invoices, name="generate_invoices"),
    path("arrears/", views.arrears, name="arrears"),
    path("arrears/sms/", views.send_balance_sms, name="send_balance_sms"),
    path("lunch/", views.lunch, name="lunch"),
    path("scholarships/", views.scholarship_review, name="scholarship_review"),
    path("mpesa/validation/", views.mpesa_validation, name="mpesa_validation"),
    path("mpesa/confirmation/", views.mpesa_confirmation, name="mpesa_confirmation"),
    path("mpesa/stk/", views.mpesa_stk_callback, name="mpesa_stk"),
]

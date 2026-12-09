from django.urls import path

from . import views

urlpatterns = [
    path("", views.gate_desk, name="gate_desk"),
    path("pickup/", views.pickup_check, name="pickup_check"),
]

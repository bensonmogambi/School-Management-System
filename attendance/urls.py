from django.urls import path

from . import views

urlpatterns = [
    path("", views.present_today, name="present_today"),
    path("take/", views.pick, name="attendance_pick"),
    path("take/<int:stream_id>/", views.take, name="take_attendance"),
]

from django.urls import path

from . import views

urlpatterns = [
    path("", views.student_list, name="student_list"),
    path("admit/", views.admit, name="student_admit"),
    path("<int:pk>/", views.student_detail, name="student_detail"),
    path("<int:pk>/export/", views.data_export, name="student_export"),
    path("leaving-certificate/<int:pk>/", views.leaving_certificate, name="leaving_certificate"),
]

from django.urls import path

from . import views

urlpatterns = [
    path("", views.boarding_home, name="boarding_home"),
    path("roll-call/<int:dorm_id>/<str:session>/", views.roll_call, name="roll_call"),
    path("canteen/", views.canteen, name="canteen"),
    path("travel/<int:pk>/", views.travel_list, name="travel_list"),
]

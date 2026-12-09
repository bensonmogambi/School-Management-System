from django.urls import path

from . import views

urlpatterns = [
    path("", views.transport_home, name="transport_home"),
    path("bus/", views.bus_pick, name="bus_pick"),
    path("bus/<int:pk>/", views.bus_trip, name="bus_trip"),
    path("profitability/", views.route_profitability, name="route_profitability"),
    path("school-trip/<int:pk>/", views.school_trip, name="school_trip"),
    path("live/", views.live_map, name="live_map"),
    path("live/positions/", views.positions, name="bus_positions"),
    path("api/gps/", views.gps_ping, name="gps_ping"),
]

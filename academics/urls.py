from django.urls import path

from . import views

urlpatterns = [
    path("marks/", views.marks_pick, name="marks_pick"),
    path("marks/<int:exam_id>/<int:stream_id>/<int:subject_id>/", views.marks_entry, name="marks_entry"),
    path("results/", views.results_pick, name="results_pick"),
    path("results/<int:exam_id>/", views.results, name="results"),
    path("reports/", views.reports_pick, name="reports_pick"),
    path("reports/<int:term_id>/<int:stream_id>/", views.reports, name="report_cards"),
    path("comments/<int:stream_id>/", views.report_comments, name="report_comments"),
    path("timetable/", views.timetable, name="timetable"),
    path("substitutions/", views.substitutions, name="substitutions"),
]

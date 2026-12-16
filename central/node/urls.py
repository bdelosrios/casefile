from django.urls import path

from . import views

urlpatterns = [
    path(".well-known/node.json", views.info),
    path("members", views.members),
    path("case-files/<str:uid>", views.case_file),
    path("case-files/<str:uid>/grants", views.grants),
    path("case-files/<str:uid>/grants/<int:grant_id>", views.grant_detail),
    path("case-files/<str:uid>/requests", views.requests_create),
    path("case-files/<str:uid>/tickets", views.tickets),
    path("case-files/<str:uid>/trace", views.trace_view),
    path("requests/inbox", views.requests_inbox),
    path("requests/outbox", views.requests_outbox),
    path("requests/<int:request_id>/answer", views.request_answer),
    path("", views.desk),
    path("validate", views.validate_view),
    path("me/login", views.resident_login),
    path("me/case-files", views.resident_case_files),
    path("me/accesses", views.resident_accesses),
    path("me/documents/<str:uid>", views.resident_document),
]

from django.http import JsonResponse
from django.urls import path

from . import views

urlpatterns = [
    path("", views.index),
    path("api/session", views.session),
    path("api/inbox", views.inbox),
    path("api/requests/<int:request_id>", views.open_case_file),
    path("api/requests/<int:request_id>/documents/<str:document>", views.read_document),
    path("api/requests/<int:request_id>/answer", views.answer),
    path("healthz", lambda request: JsonResponse({"ok": True})),
]

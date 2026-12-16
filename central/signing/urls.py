from django.urls import path

from . import views

urlpatterns = [
    path(".well-known/signing.json", views.info),
    path("seals", views.seals),
    path("seal", views.seal),
    path("signatures", views.signatures),
    path("uses", views.uses),
]

from django.urls import path

from . import views

urlpatterns = [
    path("plan/", views.plan),
    path("geocode/", views.geocode_view),
    path("health/", views.health),
]

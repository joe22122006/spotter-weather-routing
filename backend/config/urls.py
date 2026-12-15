from django.urls import include, path, re_path

from trip.views import spa_index

urlpatterns = [
    path("api/", include("trip.urls")),
    re_path(r"^(?!api/|static/|assets/).*$", spa_index),
]

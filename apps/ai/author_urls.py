from django.urls import path

from apps.ai.views import IdeasRefreshView

app_name = "author"

urlpatterns = [
    path(
        "ideas/refresh/",
        IdeasRefreshView.as_view(),
        name="ideas_refresh",
    ),
]

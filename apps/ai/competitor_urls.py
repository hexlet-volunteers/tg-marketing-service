from django.urls import path

from apps.ai.competitor_views import (
    CompetitorAddView,
    CompetitorListView,
    CompetitorRemoveView,
    CompetitorSearchView,
)

app_name = "author_competitors"

urlpatterns = [
    path("", CompetitorListView.as_view(), name="list"),
    path("search/", CompetitorSearchView.as_view(), name="search"),
    path("add/", CompetitorAddView.as_view(), name="add"),
    path("remove/", CompetitorRemoveView.as_view(), name="remove"),
]

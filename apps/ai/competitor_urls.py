from django.urls import path

from apps.ai.competitor_views import CompetitorAddView, CompetitorSearchView

app_name = "author_competitors"

urlpatterns = [
    path("search/", CompetitorSearchView.as_view(), name="search"),
    path("add/", CompetitorAddView.as_view(), name="add"),
]

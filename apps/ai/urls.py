from django.urls import path

from apps.ai.views import AICabinetView, InsightReadView

app_name = "ai"

urlpatterns = [
    path("", AICabinetView.as_view(), name="ai_cabinet"),
    path(
        "insights/<int:pk>/read/",
        InsightReadView.as_view(),
        name="insight_read",
    ),
]

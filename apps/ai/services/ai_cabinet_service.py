from __future__ import annotations

from datetime import datetime, timedelta

from django.db.models import Sum
from django.utils import timezone

from apps.ai.dto.ai_cabinet_dto import (
    AICabinetDTO,
    ChannelContextDTO,
    CompetitorDTO,
    InsightDTO,
)
from apps.ai.dto.idea_dto import IdeaCardDTO
from apps.ai.services.idea_service import IDEAS_LIMIT, IdeaService
from apps.parser.models import (
    AIInsight,
    ChannelStats,
    PostIdea,
    TelegramChannel,
)
from apps.users.models import User
from mocks import ai as ai_mocks
from mocks.users import DEMO_USERNAMES

INSIGHTS_LIMIT = 4
INSIGHTS_PERIOD_DAYS = 7


class AICabinetService:
    """Собирает props страницы 'AICabinet'.

    Идеи берём из PostIdea, а если их ещё нет — собираем без AI
    по последним постам. Инсайты фильтруем по пользователю и каналу;
    если готовых за неделю нет, формируем их из статистики канала.
    Конкуренты и тепловая карта пока берутся из моков для демо.
    """

    def __init__(
        self,
        user: User,
        channel: TelegramChannel,
        now: datetime | None = None,
    ) -> None:
        self.user = user
        self.channel = channel
        self.now = now or timezone.now()

    def build(self) -> AICabinetDTO:
        demo_enabled = self._demo_enabled()
        return AICabinetDTO(
            channel=ChannelContextDTO(
                id=self.channel.pk,
                title=self.channel.title,
            ),
            ideas=self._build_ideas(),
            insights=self._build_insights(),
            competitors=(
                [
                    CompetitorDTO.model_validate(item)
                    for item in ai_mocks.MOCK_COMPETITORS
                ]
                if demo_enabled
                else []
            ),
            heatMapData=ai_mocks.MOCK_HEAT_MAP if demo_enabled else {},
        )

    def _build_ideas(self) -> list[IdeaCardDTO]:
        saved = list(
            PostIdea.objects.filter(
                channel=self.channel,
                status=PostIdea.Status.NEW,
            ).order_by("-created_at", "-pk")[:IDEAS_LIMIT]
        )
        if saved:
            return [self._idea_from_model(idea) for idea in saved]

        return IdeaService(channel=self.channel).build(use_ai=False)

    def _idea_from_model(self, idea: PostIdea) -> IdeaCardDTO:
        return IdeaCardDTO.model_validate(
            {
                "id": idea.pk,
                "title": idea.title,
                "description": idea.description,
                "rationale": idea.rationale,
                "format": idea.suggested_format,
                "estReach": idea.est_reach,
                "sourceSignal": idea.source_signal,
                "status": idea.status,
                "createdAt": idea.created_at,
            }
        )

    def _build_insights(self) -> list[InsightDTO]:
        period_start = self.now - timedelta(days=INSIGHTS_PERIOD_DAYS)
        insights = list(
            AIInsight.objects.filter(
                user=self.user,
                channel=self.channel,
                created_at__gte=period_start,
                created_at__lte=self.now,
            ).order_by(
                "is_read",
                "-created_at",
            )[:INSIGHTS_LIMIT]
        )

        if not insights:
            generated = self._generate_insight_from_stats(period_start)
            if generated is not None:
                insights = [generated]

        return [
            InsightDTO.model_validate(
                {
                    "id": insight.pk,
                    "type": insight.insight_type,
                    "text": insight.insight_text,
                    "created_at": insight.created_at,
                    "is_read": insight.is_read,
                }
            )
            for insight in insights
        ]

    def _generate_insight_from_stats(
        self,
        period_start: datetime,
    ) -> AIInsight | None:
        weekly_growth = ChannelStats.objects.filter(
            channel=self.channel,
            parsed_at__gte=period_start,
            parsed_at__lte=self.now,
        ).aggregate(
            total=Sum("daily_growth"),
        )["total"]
        if weekly_growth is None:
            return None

        delta = int(weekly_growth)
        if delta > 0:
            insight_type = "positive"
            text = (
                f"За последние {INSIGHTS_PERIOD_DAYS} дней аудитория канала "
                f"выросла на {delta} подписчиков. Сохраните форматы, которые "
                "поддерживают рост."
            )
        elif delta < 0:
            insight_type = "warning"
            text = (
                f"За последние {INSIGHTS_PERIOD_DAYS} дней аудитория канала "
                f"сократилась на {abs(delta)} подписчиков. Проверьте "
                "контент-план и причины отписок."
            )
        else:
            insight_type = "trend"
            text = (
                f"За последние {INSIGHTS_PERIOD_DAYS} дней аудитория канала "
                "не изменилась. Попробуйте новые форматы и время публикаций."
            )

        insight = AIInsight.objects.create(
            user=self.user,
            channel=self.channel,
            insight_type=insight_type,
            insight_text=text,
        )
        AIInsight.objects.filter(pk=insight.pk).update(created_at=self.now)
        insight.created_at = self.now
        return insight

    def _demo_enabled(self) -> bool:
        return AIInsight.objects.filter(
            user__username__in=DEMO_USERNAMES
        ).exists()

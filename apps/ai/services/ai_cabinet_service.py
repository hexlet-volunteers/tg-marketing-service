from __future__ import annotations

from apps.ai.dto.ai_cabinet_dto import (
    AICabinetDTO,
    ChannelContextDTO,
    CompetitorDTO,
    InsightDTO,
)
from apps.ai.dto.idea_dto import IdeaCardDTO
from apps.ai.services.idea_service import IDEAS_LIMIT, IdeaService
from apps.parser.models import AIInsight, PostIdea, TelegramChannel
from apps.users.models import User
from mocks import ai as ai_mocks
from mocks.users import DEMO_USERNAMES

INSIGHTS_LIMIT = 4


class AICabinetService:
    """Собирает props страницы 'AICabinet'.

    Идеи берём из PostIdea, а если их ещё нет — собираем без AI
    по последним постам. Инсайты фильтруем по пользователю и каналу.
    Конкуренты и тепловая карта пока берутся из моков для демо.
    """

    def __init__(
        self,
        user: User,
        channel: TelegramChannel,
    ) -> None:
        self.user = user
        self.channel = channel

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
        insights = AIInsight.objects.filter(
            user=self.user,
            channel=self.channel,
        )
        return [
            InsightDTO.model_validate(
                {
                    "type": insight.insight_type,
                    "text": insight.insight_text,
                }
            )
            for insight in insights.order_by("-created_at")[:INSIGHTS_LIMIT]
        ]

    def _demo_enabled(self) -> bool:
        return AIInsight.objects.filter(
            user__username__in=DEMO_USERNAMES
        ).exists()

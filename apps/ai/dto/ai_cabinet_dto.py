from datetime import datetime
from typing import Dict, List, Literal

from pydantic import BaseModel, Field

from apps.ai.dto.idea_dto import IdeaCardDTO


class InsightDTO(BaseModel):
    """Еженедельный инсайт выбранного канала."""

    id: int
    type: Literal["recommendation", "trend", "warning", "positive"]
    text: str
    created_at: datetime
    is_read: bool = False


class CompetitorDTO(BaseModel):
    """Конкурент в AI-кабинете."""

    name: str
    er: float
    delta: float


class ChannelContextDTO(BaseModel):
    """Выбранный канал в кабинете автора."""

    id: int
    title: str


class AICabinetDTO(BaseModel):
    """Props страницы 'AICabinet' (/ai-cabinet/).

    Инсайты берутся из AIInsight, идеи — из PostIdea или fallback.
    Конкуренты и тепловая карта пока берутся из мок-реестра.
    """

    channel: ChannelContextDTO
    ideas: List[IdeaCardDTO] = Field(default_factory=list)
    insights: List[InsightDTO] = Field(default_factory=list)
    competitors: List[CompetitorDTO] = Field(default_factory=list)
    heatMapData: Dict[str, Dict[str, int]] = Field(default_factory=dict)

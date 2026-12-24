from datetime import datetime
from typing import Dict, List, Literal

from pydantic import BaseModel, Field


class IdeaDTO(BaseModel):
    """Идея поста в AI-кабинете."""

    title: str
    reason: str
    scope: int = Field(ge=0)
    date: str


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


class CompetitorMetricsDTO(CompetitorDTO):
    """Метрики конкурента для списка и сравнения каналов."""

    competitor_id: int
    subscribers: int
    avgReach: float
    growth30d: float
    reachPerSub: float


class ChannelContextDTO(BaseModel):
    """Выбранный канал в кабинете автора."""

    id: int
    title: str


class AICabinetDTO(BaseModel):
    """Props страницы 'AICabinet' (/ai-cabinet/).

    Инсайты и конкуренты загружаются из БД для выбранного канала.
    В деморежиме идеи и тепловая карта берутся из mocks/ai.py.
    """

    channel: ChannelContextDTO
    ideas: List[IdeaDTO] = Field(default_factory=list)
    insights: List[InsightDTO] = Field(default_factory=list)
    competitors: List[CompetitorMetricsDTO] = Field(default_factory=list)
    heatMapData: Dict[str, Dict[str, int]] = Field(default_factory=dict)

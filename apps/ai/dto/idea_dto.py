from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, computed_field

IdeaSourceSignal = Literal["ai", "trend", "topic"]
"""Источник сигнала, на основе которого собрана идея."""

IdeaStatus = Literal["new", "used", "archived"]
"""Статус карточки идеи."""


class IdeaCardDTO(BaseModel):
    """Карточка идеи для кабинета автора."""

    id: Optional[int] = None
    title: str
    description: str
    rationale: str
    format: str
    estReach: int = Field(default=0, ge=0)
    sourceSignal: IdeaSourceSignal = "ai"
    status: IdeaStatus = "new"
    createdAt: Optional[datetime] = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def reason(self) -> str:
        """Alias для текущего фронтенда."""
        return self.rationale

    @computed_field  # type: ignore[prop-decorator]
    @property
    def scope(self) -> int:
        """Alias для текущего фронтенда."""
        return self.estReach

    @computed_field  # type: ignore[prop-decorator]
    @property
    def date(self) -> str:
        """Alias для текущего фронтенда."""
        if self.createdAt is None:
            return "на этой неделе"
        return self.createdAt.strftime("%d.%m")

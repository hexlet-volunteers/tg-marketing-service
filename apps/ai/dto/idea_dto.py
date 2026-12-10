from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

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

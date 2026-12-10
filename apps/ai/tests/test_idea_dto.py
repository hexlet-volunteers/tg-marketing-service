import pytest
from pydantic import ValidationError

from apps.ai.dto.idea_dto import IdeaCardDTO


def make_card(**overrides) -> IdeaCardDTO:
    data = {
        "title": "Обзор новых функций Telegram",
        "description": "Разобрать свежие обновления мессенджера",
        "rationale": "Тема стабильно собирает просмотры",
        "format": "текстовый пост",
    }
    data.update(overrides)
    return IdeaCardDTO(**data)


def test_defaults_applied() -> None:
    card = make_card()

    assert card.id is None
    assert card.estReach == 0
    assert card.sourceSignal == "ai"
    assert card.status == "new"
    assert card.createdAt is None


def test_serializes_contract_fields() -> None:
    payload = make_card(estReach=48222).model_dump(mode="json")

    assert set(payload) >= {
        "title",
        "description",
        "rationale",
        "format",
        "estReach",
        "sourceSignal",
        "status",
        "createdAt",
    }
    assert payload["estReach"] == 48222


def test_negative_est_reach_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_card(estReach=-1)


def test_unknown_source_signal_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_card(sourceSignal="unknown")


def test_unknown_status_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_card(status="unknown")

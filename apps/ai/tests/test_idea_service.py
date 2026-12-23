import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.ai.dto.idea_dto import IdeaCardDTO
from apps.ai.exceptions import AIUnavailable
from apps.ai.services.idea_service import IDEAS_LIMIT, IdeaService
from apps.parser.models import Post, PostIdea, TelegramChannel

pytestmark = pytest.mark.django_db


def make_channel(
    channel_id: int = 100001,
    title: str = "Канал автора",
    **overrides,
) -> TelegramChannel:
    data = {
        "channel_id": channel_id,
        "title": title,
        "username": "author_channel",
        "category": "Технологии",
        "description": "О технологиях",
        "average_views": 5000,
    }
    data.update(overrides)
    return TelegramChannel.objects.create(**data)


def make_post(
    channel: TelegramChannel,
    message_id: int,
    text: str,
    views: int = 1000,
    hashtags: list[str] | None = None,
    days_ago: int = 0,
) -> Post:
    return Post.objects.create(
        channel=channel,
        telegram_message_id=message_id,
        text=text,
        views=views,
        hashtags=hashtags or [],
        published_at=timezone.now() - timedelta(days=days_ago),
    )


def make_idea(
    channel: TelegramChannel,
    title: str,
    status: str = PostIdea.Status.NEW,
) -> PostIdea:
    return PostIdea.objects.create(
        channel=channel,
        title=title,
        description="Описание",
        rationale="Обоснование",
        suggested_format="текстовый пост",
        status=status,
    )


@override_settings(AI_ENABLED=False)
def test_build_returns_deterministic_heuristic_cards() -> None:
    channel = make_channel()
    make_post(channel, 1, "Пост про AI", views=1200, hashtags=["#ai"])
    make_post(
        channel,
        2,
        "Пост про Python",
        views=5000,
        hashtags=["#python", "#ai"],
    )
    make_post(channel, 3, "Пост без хэштегов", views=300)

    service = IdeaService(channel)

    first = service.build()
    second = service.build()

    assert first == second
    assert len(first) == IDEAS_LIMIT
    assert all(isinstance(card, IdeaCardDTO) for card in first)
    assert first[0].sourceSignal == "trend"
    assert first[0].estReach == 5000
    assert "Пост про Python" in first[0].title
    assert {card.sourceSignal for card in first} == {"trend", "topic"}


@override_settings(AI_ENABLED=False)
def test_build_card_has_contract_fields() -> None:
    channel = make_channel()
    make_post(channel, 1, "Пост про AI", views=900, hashtags=["#ai"])

    card = IdeaService(channel).build()[0]
    payload = card.model_dump(mode="json")

    assert set(payload) >= {
        "title",
        "description",
        "rationale",
        "format",
        "estReach",
        "sourceSignal",
        "status",
    }
    assert card.title
    assert card.description
    assert card.rationale
    assert card.format


@override_settings(AI_ENABLED=False)
def test_build_without_posts_returns_empty() -> None:
    channel = make_channel()

    assert IdeaService(channel).build() == []


@override_settings(AI_ENABLED=True, AI_API_KEY=None)
def test_build_falls_back_without_api_key() -> None:
    channel = make_channel()
    make_post(channel, 1, "Пост про AI", views=900, hashtags=["#ai"])

    cards = IdeaService(channel).build()

    assert cards
    assert cards[0].sourceSignal == "trend"


@override_settings(AI_ENABLED=True, AI_API_KEY="test-key")
@patch("apps.ai.parsing.generate")
def test_build_uses_ai_response_when_available(mock_generate) -> None:
    channel = make_channel(average_views=4200)
    mock_generate.return_value = (
        '{"ideas": [{"title": "AI идея", "description": "Описание", '
        '"rationale": "Обоснование", "format": "опрос"}]}'
    )

    cards = IdeaService(channel).build()

    assert len(cards) == 1
    card = cards[0]
    assert card.title == "AI идея"
    assert card.description == "Описание"
    assert card.rationale == "Обоснование"
    assert card.format == "опрос"
    assert card.sourceSignal == "ai"
    assert card.estReach == 4200
    mock_generate.assert_called_once()


@override_settings(AI_ENABLED=True, AI_API_KEY="test-key")
@patch("apps.ai.parsing.generate")
def test_build_falls_back_when_ai_raises(mock_generate) -> None:
    mock_generate.side_effect = AIUnavailable("нет ключа")
    channel = make_channel()
    make_post(channel, 1, "Пост про AI", views=900, hashtags=["#ai"])

    cards = IdeaService(channel).build()

    assert cards
    assert cards[0].sourceSignal == "trend"


@override_settings(AI_ENABLED=True, AI_API_KEY="test-key")
@patch("apps.ai.parsing.generate")
def test_ai_response_is_limited(mock_generate) -> None:
    channel = make_channel()
    mock_generate.return_value = (
        '{"ideas": ['
        '{"title": "1", "description": "d", "format": "f"}, '
        '{"title": "2", "description": "d", "format": "f"}, '
        '{"title": "3", "description": "d", "format": "f"}, '
        '{"title": "4", "description": "d", "format": "f"}'
        "]}"
    )

    cards = IdeaService(channel).build()

    assert len(cards) == IDEAS_LIMIT


@pytest.mark.parametrize(
    ("field", "limit"),
    [("title", 255), ("description", 255), ("format", 100)],
)
@pytest.mark.parametrize("overflow", [False, True])
@override_settings(AI_ENABLED=True, AI_API_KEY="test-key")
@patch("apps.ai.parsing.generate")
def test_refresh_validates_ai_lengths_before_saving(
    mock_generate, field: str, limit: int, overflow: bool
) -> None:
    channel = make_channel()
    make_post(channel, 1, "Пост про AI", views=900, hashtags=["#ai"])
    old = make_idea(channel, "Старая идея")
    idea = {"title": "AI идея", "description": "Описание", "format": "опрос"}
    idea[field] = "я" * (limit + int(overflow))
    mock_generate.return_value = json.dumps({"ideas": [idea]})

    created = IdeaService(channel).refresh()

    old.refresh_from_db()
    assert old.status == PostIdea.Status.ARCHIVED
    assert created
    assert channel.post_ideas.filter(status=PostIdea.Status.NEW).count() == len(
        created
    )
    if overflow:
        assert all(
            item.source_signal != PostIdea.SourceSignal.AI for item in created
        )
        assert any(
            item.source_signal == PostIdea.SourceSignal.TREND
            for item in created
        )
    else:
        assert len(created) == 1
        assert created[0].source_signal == PostIdea.SourceSignal.AI
        model_field = "suggested_format" if field == "format" else field
        assert getattr(created[0], model_field) == idea[field]
    mock_generate.assert_called_once()


@override_settings(AI_ENABLED=False)
def test_refresh_fallback_topic_title_respects_storage_limit() -> None:
    channel = make_channel()
    make_post(channel, 1, "Пост", hashtags=["#" + "а" * 300])

    created = IdeaService(channel).refresh()
    topic = next(
        item
        for item in created
        if item.source_signal == PostIdea.SourceSignal.TOPIC
    )

    assert len(topic.title) <= 255


@override_settings(AI_ENABLED=False)
def test_topics_extracted_from_post_text() -> None:
    channel = make_channel(category="")
    make_post(channel, 1, "Пост про #python и #ai", views=100)
    make_post(channel, 2, "Ещё один пост про #python", views=50)

    cards = IdeaService(channel).build()

    topic = next(card for card in cards if card.sourceSignal == "topic")
    assert "#python" in topic.title
    assert "2" in topic.rationale


@override_settings(AI_ENABLED=False)
def test_refresh_archives_old_new_and_saves_generated() -> None:
    channel = make_channel()
    make_post(channel, 1, "Пост про AI", views=900, hashtags=["#ai"])

    old_new = make_idea(channel, "Старая новая")
    old_used = make_idea(channel, "Использованная", PostIdea.Status.USED)

    other_channel = make_channel(channel_id=100002, title="Другой канал")
    foreign = make_idea(other_channel, "Чужая идея")

    created = IdeaService(channel).refresh()

    old_new.refresh_from_db()
    old_used.refresh_from_db()
    foreign.refresh_from_db()

    assert old_new.status == PostIdea.Status.ARCHIVED
    assert old_used.status == PostIdea.Status.USED
    assert foreign.status == PostIdea.Status.NEW
    assert created
    assert all(idea.status == PostIdea.Status.NEW for idea in created)
    assert all(idea.channel_id == channel.pk for idea in created)
    assert channel.post_ideas.filter(status=PostIdea.Status.NEW).count() == len(
        created
    )


@override_settings(AI_ENABLED=False)
def test_refresh_regenerates_and_archives_previous_generation() -> None:
    channel = make_channel()
    make_post(channel, 1, "Пост про AI", views=900, hashtags=["#ai"])

    first = IdeaService(channel).refresh()
    first_ids = [idea.pk for idea in first]

    second = IdeaService(channel).refresh()

    assert second
    assert channel.post_ideas.filter(status=PostIdea.Status.NEW).count() == len(
        second
    )
    assert not channel.post_ideas.filter(
        pk__in=first_ids,
        status=PostIdea.Status.NEW,
    ).exists()
    assert channel.post_ideas.filter(
        pk__in=first_ids,
        status=PostIdea.Status.ARCHIVED,
    ).count() == len(first_ids)

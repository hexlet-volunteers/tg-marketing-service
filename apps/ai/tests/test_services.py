from datetime import datetime, timedelta

import pytest
from django.utils import timezone

from apps.ai.dto.ai_cabinet_dto import AICabinetDTO
from apps.ai.services.ai_cabinet_service import AICabinetService
from apps.parser.models import (
    AIInsight,
    ChannelStats,
    Post,
    PostIdea,
    TelegramChannel,
)
from apps.users.models import User
from mocks import ai as ai_mocks
from mocks.users import DEMO_USERNAMES

pytestmark = pytest.mark.django_db

DEMO_USERNAME = DEMO_USERNAMES[1]


def _create_user(username: str, email: str) -> User:
    return User.objects.create_user(
        username=username,
        email=email,
        password="secret123",
    )


def _create_channel(
    channel_id: int,
    title: str,
) -> TelegramChannel:
    return TelegramChannel.objects.create(
        channel_id=channel_id,
        title=title,
    )


def _create_insight(
    *,
    user: User,
    channel: TelegramChannel,
    text: str,
    insight_type: str,
    created_at: datetime,
    is_read: bool = False,
) -> AIInsight:
    insight = AIInsight.objects.create(
        user=user,
        channel=channel,
        insight_text=text,
        insight_type=insight_type,
        is_read=is_read,
    )
    AIInsight.objects.filter(pk=insight.pk).update(
        created_at=created_at,
    )
    insight.refresh_from_db()
    return insight


def _create_channel_stat(
    *,
    channel: TelegramChannel,
    participants_count: int,
    daily_growth: int,
    parsed_at: datetime,
) -> ChannelStats:
    stat = ChannelStats.objects.create(
        channel=channel,
        participants_count=participants_count,
        daily_growth=daily_growth,
    )
    ChannelStats.objects.filter(pk=stat.pk).update(parsed_at=parsed_at)
    stat.refresh_from_db()
    return stat


def test_build_returns_selected_channel_and_empty_sections() -> None:
    user = _create_user("author", "author@example.com")
    channel = _create_channel(100001, "Канал автора")

    dto = AICabinetService(
        user=user,
        channel=channel,
    ).build()

    assert isinstance(dto, AICabinetDTO)
    assert dto.channel.id == channel.pk
    assert dto.channel.title == "Канал автора"
    assert dto.ideas == []
    assert dto.insights == []
    assert dto.competitors == []
    assert dto.heatMapData == {}


def test_build_filters_last_week_and_ranks_unread_first() -> None:
    user = _create_user("author", "author@example.com")
    other_user = _create_user("other", "other@example.com")
    selected_channel = _create_channel(100001, "Выбранный канал")
    other_channel = _create_channel(100002, "Другой канал")
    now = timezone.now()

    unread = _create_insight(
        user=user,
        channel=selected_channel,
        text="Непрочитанная рекомендация",
        insight_type="recommendation",
        created_at=now - timedelta(days=2),
    )
    read = _create_insight(
        user=user,
        channel=selected_channel,
        text="Прочитанный тренд",
        insight_type="trend",
        created_at=now - timedelta(days=1),
        is_read=True,
    )
    _create_insight(
        user=user,
        channel=selected_channel,
        text="Старый инсайт",
        insight_type="warning",
        created_at=now - timedelta(days=8),
    )
    _create_insight(
        user=user,
        channel=selected_channel,
        text="Инсайт из будущего",
        insight_type="positive",
        created_at=now + timedelta(days=1),
    )
    _create_insight(
        user=user,
        channel=other_channel,
        text="Инсайт другого канала",
        insight_type="trend",
        created_at=now - timedelta(days=1),
    )
    _create_insight(
        user=other_user,
        channel=selected_channel,
        text="Инсайт другого пользователя",
        insight_type="warning",
        created_at=now - timedelta(days=1),
    )

    dto = AICabinetService(
        user=user,
        channel=selected_channel,
        now=now,
    ).build()

    assert [item.id for item in dto.insights] == [
        unread.pk,
        read.pk,
    ]
    assert [item.text for item in dto.insights] == [
        "Непрочитанная рекомендация",
        "Прочитанный тренд",
    ]
    assert [item.type for item in dto.insights] == [
        "recommendation",
        "trend",
    ]
    assert [item.is_read for item in dto.insights] == [
        False,
        True,
    ]
    assert dto.insights[0].created_at == unread.created_at
    assert dto.insights[1].created_at == read.created_at


def test_build_generates_insight_from_weekly_channel_stats() -> None:
    user = _create_user("author", "author@example.com")
    channel = _create_channel(100001, "Канал автора")
    now = timezone.now()
    _create_channel_stat(
        channel=channel,
        participants_count=100,
        daily_growth=10,
        parsed_at=now - timedelta(days=6),
    )
    _create_channel_stat(
        channel=channel,
        participants_count=125,
        daily_growth=15,
        parsed_at=now - timedelta(days=1),
    )

    dto = AICabinetService(
        user=user,
        channel=channel,
        now=now,
    ).build()

    assert len(dto.insights) == 1
    item = dto.insights[0]
    assert item.type == "positive"
    assert "выросла на 25 подписчиков" in item.text
    assert item.created_at == now
    assert item.is_read is False

    saved = AIInsight.objects.get(pk=item.id)
    assert saved.user == user
    assert saved.channel == channel
    assert saved.insight_type == "positive"
    assert saved.insight_text == item.text

    repeated = AICabinetService(
        user=user,
        channel=channel,
        now=now,
    ).build()

    assert [insight.id for insight in repeated.insights] == [item.id]
    assert AIInsight.objects.filter(user=user, channel=channel).count() == 1


def test_build_generates_insight_when_only_one_stat_exists() -> None:
    user = _create_user("author", "author@example.com")
    channel = _create_channel(100001, "Канал автора")
    now = timezone.now()
    _create_channel_stat(
        channel=channel,
        participants_count=100,
        daily_growth=-5,
        parsed_at=now - timedelta(days=1),
    )

    dto = AICabinetService(
        user=user,
        channel=channel,
        now=now,
    ).build()

    assert len(dto.insights) == 1
    assert dto.insights[0].type == "warning"
    assert "сократилась на 5 подписчиков" in dto.insights[0].text


def test_build_returns_empty_list_when_week_has_no_statistics() -> None:
    user = _create_user("author", "author@example.com")
    channel = _create_channel(100001, "Канал автора")

    dto = AICabinetService(
        user=user,
        channel=channel,
        now=timezone.now(),
    ).build()

    assert dto.insights == []


def test_demo_data_enables_mock_competitors_and_heatmap() -> None:
    demo_user = _create_user(DEMO_USERNAME, "demo@example.com")
    demo_channel = _create_channel(100001, "Демо-канал")

    AIInsight.objects.create(
        user=demo_user,
        channel=demo_channel,
        insight_type="recommendation",
        insight_text="Демо-инсайт",
    )

    author = _create_user("author", "author@example.com")
    author_channel = _create_channel(100002, "Канал автора")

    dto = AICabinetService(
        user=author,
        channel=author_channel,
    ).build()

    assert dto.ideas == []
    assert [
        item.model_dump() for item in dto.competitors
    ] == ai_mocks.MOCK_COMPETITORS
    assert dto.heatMapData == ai_mocks.MOCK_HEAT_MAP
    assert dto.insights == []


def test_build_returns_saved_post_ideas() -> None:
    user = _create_user("author", "author@example.com")
    channel = _create_channel(100001, "Канал автора")
    other_channel = _create_channel(100002, "Другой канал")

    PostIdea.objects.create(
        channel=channel,
        title="Сохранённая идея",
        description="Описание идеи",
        rationale="Такой пост уже собирал просмотры",
        suggested_format="опрос",
        est_reach=1234,
        source_signal=PostIdea.SourceSignal.TREND,
        status=PostIdea.Status.NEW,
    )
    PostIdea.objects.create(
        channel=channel,
        title="Архивная идея",
        description="Описание",
        rationale="Обоснование",
        suggested_format="текстовый пост",
        status=PostIdea.Status.ARCHIVED,
    )
    PostIdea.objects.create(
        channel=other_channel,
        title="Чужая идея",
        description="Описание",
        rationale="Обоснование",
        suggested_format="текстовый пост",
        status=PostIdea.Status.NEW,
    )

    dto = AICabinetService(
        user=user,
        channel=channel,
    ).build()

    assert len(dto.ideas) == 1
    idea = dto.ideas[0]
    assert idea.title == "Сохранённая идея"
    assert idea.description == "Описание идеи"
    assert idea.rationale == "Такой пост уже собирал просмотры"
    assert idea.format == "опрос"
    assert idea.estReach == 1234
    assert idea.sourceSignal == "trend"
    assert idea.status == "new"
    assert idea.reason == idea.rationale
    assert idea.scope == idea.estReach


def test_build_returns_fallback_ideas_without_saved() -> None:
    user = _create_user("author", "author@example.com")
    channel = _create_channel(100001, "Канал автора")

    Post.objects.create(
        channel=channel,
        telegram_message_id=1,
        text="Пост про AI",
        views=1000,
        hashtags=["#ai"],
        published_at=timezone.now(),
    )

    dto = AICabinetService(
        user=user,
        channel=channel,
    ).build()

    assert dto.ideas
    assert dto.ideas[0].sourceSignal == "trend"
    assert dto.ideas[0].title

import pytest
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.parser.models import (
    AIInsight,
    ChannelModerator,
    Post,
    PostIdea,
    TelegramChannel,
)
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner() -> User:
    return User.objects.create_user(
        username="owner",
        email="owner@example.com",
        password="secret123",
    )


@pytest.fixture
def moderator() -> User:
    return User.objects.create_user(
        username="moderator",
        email="moderator@example.com",
        password="secret123",
    )


@pytest.fixture
def outsider() -> User:
    return User.objects.create_user(
        username="outsider",
        email="outsider@example.com",
        password="secret123",
    )


@pytest.fixture
def channel() -> TelegramChannel:
    return TelegramChannel.objects.create(
        channel_id=1000001,
        title="Канал автора",
        username="author_channel",
    )


@pytest.fixture
def foreign_channel() -> TelegramChannel:
    return TelegramChannel.objects.create(
        channel_id=1000002,
        title="Чужой канал",
        username="foreign_channel",
    )


@pytest.fixture
def owner_assignment(
    owner: User,
    channel: TelegramChannel,
) -> ChannelModerator:
    return ChannelModerator.objects.create(
        user=owner,
        channel=channel,
        is_owner=True,
        can_edit=True,
        can_delete=True,
        can_manage_moderators=True,
    )


@pytest.fixture
def moderator_assignment(
    moderator: User,
    channel: TelegramChannel,
) -> ChannelModerator:
    return ChannelModerator.objects.create(
        user=moderator,
        channel=channel,
        is_owner=False,
        can_edit=True,
    )


@pytest.fixture
def channel_insight(owner_assignment: ChannelModerator) -> AIInsight:
    return AIInsight.objects.create(
        user=owner_assignment.user,
        channel=owner_assignment.channel,
        insight_type="recommendation",
        insight_text="Инсайт канала автора",
    )


def test_anonymous_user_is_redirected_to_login(client) -> None:
    response = client.get(
        reverse("ai:ai_cabinet"),
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 302
    assert response.url == reverse("users:login")


def test_outsider_cannot_open_cabinet(client, outsider: User) -> None:
    client.force_login(outsider)

    response = client.get(
        reverse("ai:ai_cabinet"),
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 403


def test_owner_can_open_cabinet(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
) -> None:
    client.force_login(owner)

    response = client.get(
        reverse("ai:ai_cabinet"),
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 200
    assert response.headers["X-Inertia"] == "true"

    page = response.json()
    assert page["component"] == "AICabinet"
    assert page["url"] == reverse("ai:ai_cabinet")
    assert set(page["props"]) >= {
        "channel",
        "ideas",
        "insights",
        "competitors",
        "heatMapData",
        "csrfToken",
    }


def test_moderator_can_open_cabinet(
    client,
    moderator: User,
    moderator_assignment: ChannelModerator,
) -> None:
    client.force_login(moderator)

    response = client.get(
        reverse("ai:ai_cabinet"),
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 200


def test_owner_receives_empty_state(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
) -> None:
    client.force_login(owner)

    response = client.get(
        reverse("ai:ai_cabinet"),
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 200
    props = response.json()["props"]
    assert props["ideas"] == []
    assert props["insights"] == []
    assert props["competitors"] == []
    assert props["heatMapData"] == {}


def test_owner_receives_selected_channel_insights(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
    channel_insight: AIInsight,
) -> None:
    client.force_login(owner)

    response = client.get(
        reverse("ai:ai_cabinet"),
        {"channel_id": owner_assignment.channel_id},
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 200
    insights = response.json()["props"]["insights"]
    assert len(insights) == 1
    assert set(insights[0]) >= {
        "id",
        "text",
        "type",
        "created_at",
        "is_read",
    }
    assert insights[0]["id"] == channel_insight.pk


def test_user_cannot_select_foreign_channel(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
    foreign_channel: TelegramChannel,
) -> None:
    client.force_login(owner)

    response = client.get(
        reverse("ai:ai_cabinet"),
        {"channel_id": foreign_channel.pk},
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 404


@override_settings(AI_ENABLED=False)
def test_anonymous_user_cannot_refresh_ideas(client) -> None:
    response = client.post(
        reverse("author:ideas_refresh"),
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 302
    assert response.url == reverse("users:login")


@override_settings(AI_ENABLED=False)
def test_outsider_cannot_refresh_ideas(client, outsider: User) -> None:
    client.force_login(outsider)

    response = client.post(
        reverse("author:ideas_refresh"),
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 403


@override_settings(AI_ENABLED=False)
def test_user_cannot_refresh_foreign_channel(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
    foreign_channel: TelegramChannel,
) -> None:
    client.force_login(owner)

    response = client.post(
        reverse("author:ideas_refresh"),
        {"channel_id": foreign_channel.pk},
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 404


@override_settings(AI_ENABLED=False)
def test_owner_refreshes_ideas_and_redirects(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
) -> None:
    client.force_login(owner)
    Post.objects.create(
        channel=owner_assignment.channel,
        telegram_message_id=1,
        text="Пост про AI",
        views=1000,
        hashtags=["#ai"],
        published_at=timezone.now(),
    )

    response = client.post(
        reverse("author:ideas_refresh"),
        {"channel_id": owner_assignment.channel_id},
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 302
    assert response.url == (
        f"{reverse('ai:ai_cabinet')}?channel_id={owner_assignment.channel_id}"
    )
    assert client.session["flash"] == {"success": "Идеи обновлены"}
    assert PostIdea.objects.filter(
        channel=owner_assignment.channel,
        status=PostIdea.Status.NEW,
    ).exists()


@override_settings(AI_ENABLED=False)
def test_moderator_refreshes_ideas(
    client,
    moderator: User,
    moderator_assignment: ChannelModerator,
) -> None:
    client.force_login(moderator)
    Post.objects.create(
        channel=moderator_assignment.channel,
        telegram_message_id=1,
        text="Пост про AI",
        views=500,
        hashtags=["#ai"],
        published_at=timezone.now(),
    )

    response = client.post(
        reverse("author:ideas_refresh"),
        {"channel_id": moderator_assignment.channel_id},
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 302
    assert PostIdea.objects.filter(
        channel=moderator_assignment.channel,
        status=PostIdea.Status.NEW,
    ).exists()


@pytest.fixture
def two_assigned_channels(
    owner_assignment: ChannelModerator,
    foreign_channel: TelegramChannel,
) -> tuple[PostIdea, PostIdea]:
    ChannelModerator.objects.create(
        user=owner_assignment.user, channel=foreign_channel
    )
    old_ideas = []
    for channel in (owner_assignment.channel, foreign_channel):
        Post.objects.create(
            channel=channel,
            telegram_message_id=1,
            text=f"Пост {channel.title}",
            views=1000,
            published_at=timezone.now(),
        )
        old_ideas.append(
            PostIdea.objects.create(
                channel=channel,
                title=f"Старая идея {channel.title}",
                description="Описание",
                rationale="Обоснование",
                suggested_format="опрос",
            )
        )
    return old_ideas[0], old_ideas[1]


@pytest.mark.parametrize("transport", ["form", "query", "query_json"])
@override_settings(AI_ENABLED=False)
def test_refresh_targets_second_assigned_channel(
    client, owner: User, two_assigned_channels, transport: str
) -> None:
    client.force_login(owner)
    first, second = two_assigned_channels
    url = reverse("author:ideas_refresh")
    if transport == "query":
        response = client.post(
            f"{url}?channel_id={second.channel_id}", HTTP_X_INERTIA="true"
        )
    elif transport == "query_json":
        response = client.post(
            f"{url}?channel_id={second.channel_id}",
            {},
            content_type="application/json",
            HTTP_X_INERTIA="true",
        )
    else:
        response = client.post(
            url, {"channel_id": second.channel_id}, HTTP_X_INERTIA="true"
        )

    assert response.status_code == 302
    assert (
        response.url
        == f"{reverse('ai:ai_cabinet')}?channel_id={second.channel_id}"
    )
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == PostIdea.Status.NEW
    assert second.status == PostIdea.Status.ARCHIVED
    assert PostIdea.objects.filter(channel_id=first.channel_id).count() == 1
    new_ideas = PostIdea.objects.filter(
        channel_id=second.channel_id, status=PostIdea.Status.NEW
    )
    assert new_ideas.exists()

    page = client.get(response.url, HTTP_X_INERTIA="true")
    assert page.status_code == 200
    props = page.json()["props"]
    assert props["channel"]["id"] == second.channel_id
    assert {idea["id"] for idea in props["ideas"]} == set(
        new_ideas.values_list("pk", flat=True)
    )


@pytest.mark.parametrize(
    "transport", ["missing", "json", "empty", "conflict", "duplicate"]
)
@override_settings(AI_ENABLED=False)
def test_refresh_rejects_missing_or_ambiguous_channel(
    client, owner: User, two_assigned_channels, transport: str
) -> None:
    client.force_login(owner)
    first, second = two_assigned_channels
    url = reverse("author:ideas_refresh")
    if transport == "json":
        response = client.post(
            url,
            {"channel_id": second.channel_id},
            content_type="application/json",
        )
    elif transport == "empty":
        response = client.post(url, {"channel_id": ""})
    elif transport == "conflict":
        response = client.post(
            f"{url}?channel_id={first.channel_id}",
            {"channel_id": second.channel_id},
        )
    elif transport == "duplicate":
        response = client.post(
            f"{url}?channel_id={first.channel_id}&channel_id={second.channel_id}"
        )
    else:
        response = client.post(url)

    assert response.status_code == 400
    assert (
        PostIdea.objects.filter(
            pk__in=[first.pk, second.pk], status=PostIdea.Status.NEW
        ).count()
        == 2
    )
    assert PostIdea.objects.count() == 2


def test_owner_receives_saved_post_ideas(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
) -> None:
    client.force_login(owner)
    PostIdea.objects.create(
        channel=owner_assignment.channel,
        title="Идея из БД",
        description="Описание",
        rationale="Обоснование",
        suggested_format="опрос",
        est_reach=1234,
        source_signal=PostIdea.SourceSignal.TREND,
        status=PostIdea.Status.NEW,
    )

    response = client.get(
        reverse("ai:ai_cabinet"),
        {"channel_id": owner_assignment.channel_id},
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 200
    ideas = response.json()["props"]["ideas"]
    assert len(ideas) == 1
    assert ideas[0]["title"] == "Идея из БД"
    assert ideas[0]["description"] == "Описание"
    assert ideas[0]["rationale"] == "Обоснование"
    assert ideas[0]["format"] == "опрос"
    assert ideas[0]["estReach"] == 1234
    assert ideas[0]["reason"] == "Обоснование"
    assert ideas[0]["scope"] == 1234
    assert ideas[0]["date"]


def test_owner_receives_fallback_ideas(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
) -> None:
    client.force_login(owner)
    Post.objects.create(
        channel=owner_assignment.channel,
        telegram_message_id=1,
        text="Пост про AI",
        views=1000,
        hashtags=["#ai"],
        published_at=timezone.now(),
    )

    response = client.get(
        reverse("ai:ai_cabinet"),
        {"channel_id": owner_assignment.channel_id},
        HTTP_X_INERTIA="true",
    )

    assert response.status_code == 200
    ideas = response.json()["props"]["ideas"]
    assert ideas
    assert ideas[0]["sourceSignal"] == "trend"

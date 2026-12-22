import pytest
from django.test import Client
from django.urls import reverse

from apps.parser.models import (
    AIInsight,
    ChannelModerator,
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
        channel_id=200001,
        title="Канал автора",
    )


@pytest.fixture
def foreign_channel() -> TelegramChannel:
    return TelegramChannel.objects.create(
        channel_id=200002,
        title="Недоступный канал",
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
    )


@pytest.fixture
def owner_insight(owner_assignment: ChannelModerator) -> AIInsight:
    return AIInsight.objects.create(
        user=owner_assignment.user,
        channel=owner_assignment.channel,
        insight_type="recommendation",
        insight_text="Инсайт владельца",
    )


@pytest.fixture
def moderator_insight(
    moderator_assignment: ChannelModerator,
) -> AIInsight:
    return AIInsight.objects.create(
        user=moderator_assignment.user,
        channel=moderator_assignment.channel,
        insight_type="trend",
        insight_text="Инсайт модератора",
    )


def insight_read_url(insight: AIInsight) -> str:
    return reverse(
        "ai:insight_read",
        kwargs={"pk": insight.pk},
    )


def test_owner_can_mark_own_insight_as_read(
    client,
    owner: User,
    owner_insight: AIInsight,
) -> None:
    client.force_login(owner)

    response = client.post(insight_read_url(owner_insight))

    assert response.status_code == 200
    assert response.json() == {
        "id": owner_insight.pk,
        "is_read": True,
    }

    owner_insight.refresh_from_db()
    assert owner_insight.is_read is True


def test_moderator_can_mark_own_insight_as_read(
    client,
    moderator: User,
    moderator_insight: AIInsight,
) -> None:
    client.force_login(moderator)

    response = client.post(insight_read_url(moderator_insight))

    assert response.status_code == 200
    moderator_insight.refresh_from_db()
    assert moderator_insight.is_read is True


def test_mark_as_read_is_idempotent(
    client,
    owner: User,
    owner_insight: AIInsight,
) -> None:
    owner_insight.is_read = True
    owner_insight.save(update_fields=["is_read"])
    client.force_login(owner)

    response = client.post(insight_read_url(owner_insight))

    assert response.status_code == 200
    assert response.json()["is_read"] is True
    owner_insight.refresh_from_db()
    assert owner_insight.is_read is True


def test_anonymous_user_is_redirected_to_login(
    client,
    owner_insight: AIInsight,
) -> None:
    response = client.post(insight_read_url(owner_insight))

    assert response.status_code == 302
    assert response.url == reverse("users:login")
    owner_insight.refresh_from_db()
    assert owner_insight.is_read is False


def test_owner_cannot_mark_another_users_insight(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
    outsider: User,
    channel: TelegramChannel,
) -> None:
    ChannelModerator.objects.create(
        user=outsider,
        channel=channel,
        is_owner=False,
    )
    foreign_insight = AIInsight.objects.create(
        user=outsider,
        channel=channel,
        insight_type="warning",
        insight_text="Чужой инсайт",
    )
    client.force_login(owner)

    response = client.post(insight_read_url(foreign_insight))

    assert response.status_code == 404
    assert response.json() == {"error": "Инсайт не найден"}
    foreign_insight.refresh_from_db()
    assert foreign_insight.is_read is False


def test_owner_cannot_mark_insight_for_unassigned_channel(
    client,
    owner: User,
    owner_assignment: ChannelModerator,
    foreign_channel: TelegramChannel,
) -> None:
    inaccessible_insight = AIInsight.objects.create(
        user=owner,
        channel=foreign_channel,
        insight_type="warning",
        insight_text="Инсайт недоступного канала",
    )
    client.force_login(owner)

    response = client.post(insight_read_url(inaccessible_insight))

    assert response.status_code == 404
    assert response.json() == {"error": "Инсайт не найден"}
    inaccessible_insight.refresh_from_db()
    assert inaccessible_insight.is_read is False


def test_read_endpoint_rejects_get(
    client,
    owner: User,
    owner_insight: AIInsight,
) -> None:
    client.force_login(owner)

    response = client.get(insight_read_url(owner_insight))

    assert response.status_code == 405
    owner_insight.refresh_from_db()
    assert owner_insight.is_read is False


def test_read_endpoint_requires_csrf_token(
    owner: User,
    owner_insight: AIInsight,
) -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(owner)

    response = csrf_client.post(insight_read_url(owner_insight))

    assert response.status_code == 403
    owner_insight.refresh_from_db()
    assert owner_insight.is_read is False

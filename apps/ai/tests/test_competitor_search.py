import pytest
from django.urls import reverse

from apps.parser.models import ChannelModerator, TelegramChannel
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def author() -> User:
    return User.objects.create_user(
        username="author",
        email="author@example.com",
        password="secret123",
    )


@pytest.fixture
def author_channel(author: User) -> TelegramChannel:
    channel = TelegramChannel.objects.create(
        channel_id=310001,
        title="Author channel",
    )
    ChannelModerator.objects.create(user=author, channel=channel, is_owner=True)
    return channel


@pytest.mark.parametrize("query", ["news", "  NEWS  ", "tech_news"])
def test_search_matches_title_or_username(
    client, author: User, author_channel: TelegramChannel, query: str
) -> None:
    channel = TelegramChannel.objects.create(
        channel_id=310002,
        title="Tech News",
        username="tech_news",
        participants_count=5000,
        category="Technology",
    )
    TelegramChannel.objects.create(
        channel_id=310003,
        title="Sports",
        username="sports",
    )
    client.force_login(author)

    response = client.get(reverse("author_competitors:search"), {"q": query})

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": channel.pk,
            "title": "Tech News",
            "username": "tech_news",
            "participants_count": 5000,
            "category": "Technology",
        }
    ]


def test_search_matches_username_independently_of_title(
    client, author: User, author_channel: TelegramChannel
) -> None:
    channel = TelegramChannel.objects.create(
        channel_id=310002,
        title="Technology",
        username="daily_digest",
    )
    client.force_login(author)

    response = client.get(reverse("author_competitors:search"), {"q": "DIGEST"})

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [channel.pk]


def test_search_excludes_unpublished_channels(
    client, author: User, author_channel: TelegramChannel
) -> None:
    TelegramChannel.objects.create(
        channel_id=310002,
        title="Hidden News",
        username="hidden_news",
        is_public=False,
    )
    client.force_login(author)

    response = client.get(reverse("author_competitors:search"), {"q": "news"})

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("params", [{}, {"q": ""}, {"q": "   "}, {"q": "none"}])
def test_search_returns_empty_list(
    client, author: User, author_channel: TelegramChannel, params: dict
) -> None:
    client.force_login(author)

    response = client.get(reverse("author_competitors:search"), params)

    assert response.status_code == 200
    assert response.json() == []


def test_search_limits_results(
    client, author: User, author_channel: TelegramChannel
) -> None:
    TelegramChannel.objects.bulk_create(
        [
            TelegramChannel(channel_id=310010 + i, title=f"News {i}")
            for i in range(12)
        ]
    )
    client.force_login(author)

    response = client.get(reverse("author_competitors:search"), {"q": "news"})

    assert response.status_code == 200
    assert len(response.json()) == 10


def test_search_is_available_to_assigned_moderator(
    client, author: User, author_channel: TelegramChannel
) -> None:
    ChannelModerator.objects.filter(user=author, channel=author_channel).update(
        is_owner=False
    )
    client.force_login(author)

    response = client.get(reverse("author_competitors:search"), {"q": "author"})

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [author_channel.pk]


def test_search_denies_user_without_channel(client, author: User) -> None:
    client.force_login(author)

    response = client.get(reverse("author_competitors:search"))

    assert response.status_code == 403


def test_search_redirects_anonymous_user(client) -> None:
    response = client.get(reverse("author_competitors:search"))

    assert response.status_code == 302
    assert response.url == reverse("users:login")


def test_search_rejects_post(
    client, author: User, author_channel: TelegramChannel
) -> None:
    client.force_login(author)

    response = client.post(reverse("author_competitors:search"), {"q": "news"})

    assert response.status_code == 405

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ai.services.competitor_metrics import get_competitor_metrics
from apps.parser.models import (
    ChannelModerator,
    ChannelStats,
    CompetitorSet,
    Post,
    PostReaction,
    TelegramChannel,
)
from apps.parser.services.competitors import add_existing_competitor
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def author():
    return User.objects.create_user(username="owner", email="owner@example.com")


@pytest.fixture
def source(author):
    channel = TelegramChannel.objects.create(channel_id=340001, title="Author")
    ChannelModerator.objects.create(user=author, channel=channel, is_owner=True)
    return channel


@pytest.fixture
def competitor(author, source):
    channel = TelegramChannel.objects.create(
        channel_id=340002,
        title="Tech News",
        username="tech_news",
        participants_count=999,
        average_views=45,
    )
    add_existing_competitor(author, source, channel)
    return channel


def list_url(source):
    return reverse("author_competitors:list", query={"channel_id": source.pk})


def test_list_returns_metrics_relative_to_source(
    client, author, source, competitor
):
    now = timezone.now()
    for days, count in [(50, 80), (31, 100), (5, 110)]:
        stat = ChannelStats.objects.create(
            channel=competitor, participants_count=count
        )
        ChannelStats.objects.filter(pk=stat.pk).update(
            parsed_at=now - timedelta(days=days)
        )

    Post.objects.create(
        channel=source,
        telegram_message_id=1,
        text="Author",
        published_at=now,
        views=100,
        comments_count=5,
    )
    post = Post.objects.create(
        channel=competitor,
        telegram_message_id=1,
        text="First",
        published_at=now,
        views=100,
        comments_count=4,
        forwards=2,
    )
    PostReaction.objects.create(post=post, emoji="👍", count=10)
    PostReaction.objects.create(post=post, emoji="🔥", count=8)
    Post.objects.create(
        channel=competitor,
        telegram_message_id=2,
        text="Second",
        published_at=now,
        views=200,
    )
    for message_id, days in [(3, 31), (4, -1)]:
        Post.objects.create(
            channel=competitor,
            telegram_message_id=message_id,
            text="Outside",
            published_at=now - timedelta(days=days),
            views=1000,
        )

    client.force_login(author)
    response = client.get(list_url(source))

    assert response.status_code == 200
    assert response.json() == {
        "channel_id": source.pk,
        "competitors": [
            {
                "competitor_id": competitor.pk,
                "name": "@tech_news",
                "subscribers": 110,
                "avgReach": 150.0,
                "growth30d": 10.0,
                "reachPerSub": 136.36,
                "er": 8.0,
                "delta": 3.0,
            }
        ],
    }


def test_empty_list_does_not_create_set(client, author, source):
    client.force_login(author)
    response = client.get(list_url(source))

    assert response.status_code == 200
    assert response.json() == {"channel_id": source.pk, "competitors": []}
    assert not CompetitorSet.objects.exists()


def test_list_falls_back_to_channel_data(author, source, competitor):
    competitor.username = "-"
    competitor.save(update_fields=["username"])
    (item,) = get_competitor_metrics(author, source)

    assert item.name == "Tech News"
    assert item.subscribers == 999
    assert item.avgReach == 45
    assert item.er == item.delta == item.growth30d == 0


def test_zero_views_and_subscribers_are_not_missing(author, source, competitor):
    ChannelStats.objects.create(channel=competitor, participants_count=0)
    Post.objects.create(
        channel=competitor,
        telegram_message_id=1,
        text="No views",
        published_at=timezone.now(),
        views=0,
        forwards=2,
    )
    (item,) = get_competitor_metrics(author, source)

    assert item.subscribers == 0
    assert item.avgReach == item.reachPerSub == item.er == 0


def test_list_excludes_hidden_and_other_source_channels(
    client, author, source, competitor
):
    competitor.is_public = False
    competitor.save(update_fields=["is_public"])
    other = TelegramChannel.objects.create(channel_id=340003, title="Other")
    ChannelModerator.objects.create(user=author, channel=other)
    public = TelegramChannel.objects.create(channel_id=340004, title="Public")
    add_existing_competitor(author, other, public)
    client.force_login(author)

    assert client.get(list_url(source)).json()["competitors"] == []
    items = client.get(list_url(other)).json()["competitors"]
    assert [item["competitor_id"] for item in items] == [public.pk]


def test_list_is_private_even_for_another_moderator(client, source, competitor):
    other = User.objects.create_user(
        username="other", email="other@example.com"
    )
    client.force_login(other)
    assert client.get(list_url(source)).status_code == 404

    ChannelModerator.objects.create(user=other, channel=source)
    assert client.get(list_url(source)).json()["competitors"] == []


def test_list_requires_login(client, source):
    response = client.get(list_url(source))

    assert response.status_code == 302
    assert response.url == reverse("users:login")


def test_list_requires_valid_channel_id(client, author):
    client.force_login(author)
    url = reverse("author_competitors:list")

    assert client.get(url).status_code == 400
    assert client.get(url, {"channel_id": "bad"}).status_code == 400
    assert client.post(url).status_code == 405


def test_list_query_count_is_constant(
    author, source, competitor, django_assert_num_queries
):
    with django_assert_num_queries(6):
        assert len(get_competitor_metrics(author, source)) == 1

    extra = TelegramChannel.objects.create(channel_id=340003, title="Another")
    add_existing_competitor(author, source, extra)
    with django_assert_num_queries(6):
        items = get_competitor_metrics(author, source)
        assert [item.competitor_id for item in items] == [
            competitor.pk,
            extra.pk,
        ]

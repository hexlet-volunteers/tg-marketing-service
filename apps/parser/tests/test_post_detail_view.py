"""Тесты детального разбора поста (Inertia: Post) — #214."""

import json
from typing import Any
from unittest.mock import patch

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.parser.models import (
    Post,
    PostAnalysis,
    PostReaction,
    TelegramChannel,
)
from apps.parser.services.analysis import PostAnalysisService

pytestmark = pytest.mark.django_db


@pytest.fixture
def client() -> Client:
    return Client(HTTP_X_INERTIA="true")


@pytest.fixture
def channel() -> TelegramChannel:
    return TelegramChannel.objects.create(
        channel_id=100500,
        title="Test Channel",
        username="testchannel",
        participants_count=1000,
    )


@pytest.fixture
def post(channel: TelegramChannel) -> Post:
    return Post.objects.create(
        channel=channel,
        telegram_message_id=42,
        text="Текст поста",
        hashtags=["#ai", "#tech"],
        published_at=timezone.now(),
        views=100,
        forwards=10,
        comments_count=5,
        is_pinned=True,
        media_type="photo",
        permalink="https://t.me/testchannel/42",
    )


def make_detail_url(channel: TelegramChannel, message_id: int) -> str:
    return reverse(
        "parser:post_detail",
        kwargs={
            "channel_id": channel.id,
            "telegram_message_id": message_id,
        },
    )


def get_page(response: Any) -> dict[str, Any]:
    assert response.status_code == 200
    page: dict[str, Any] = json.loads(response.content)
    return page


def test_post_detail_view_renders_post_component_with_metrics_and_analysis(
    client: Client,
    channel: TelegramChannel,
    post: Post,
) -> None:
    PostReaction.objects.create(post=post, emoji="👍", count=20)
    PostReaction.objects.create(post=post, emoji="🔥", count=5)

    similar_post = Post.objects.create(
        channel=channel,
        telegram_message_id=43,
        text="Похожий пост",
        published_at=timezone.now(),
        views=500,
        forwards=7,
        comments_count=3,
        permalink="https://t.me/testchannel/43",
    )
    PostReaction.objects.create(post=similar_post, emoji="❤️", count=4)

    analysis = PostAnalysis.objects.create(
        post=post,
        why_worked="Причина первая\nПричина вторая",
        how_to_improve="Улучшение первое\nУлучшение второе",
        model_version="test-model",
    )
    analysis.similar_posts.add(similar_post)

    url = make_detail_url(channel, post.telegram_message_id)
    with patch.object(
        PostAnalysisService, "trigger_analysis_if_needed"
    ) as trigger_analysis:
        page = get_page(client.get(url))
    trigger_analysis.assert_not_called()

    assert page["component"] == "Post"
    assert page["url"] == url
    props = page["props"]
    assert set(props) >= {
        "post",
        "channel",
        "auth",
        "role",
        "is_admin",
        "csrfToken",
        "flash",
    }
    assert props["csrfToken"]

    post_props = props["post"]
    assert post_props["id"] == post.id
    assert post_props["telegram_message_id"] == post.telegram_message_id
    assert post_props["channel_id"] == channel.id
    assert post_props["text"] == post.text
    assert post_props["hashtags"] == ["#ai", "#tech"]
    assert post_props["published_at"] == post.published_at.isoformat()
    assert post_props["views"] == 100
    assert post_props["forwards"] == 10
    assert post_props["comments_count"] == 5
    assert post_props["is_pinned"] is True
    assert post_props["media_type"] == "photo"
    assert post_props["permalink"] == "https://t.me/testchannel/42"

    # ER = (25 реакций + 5 комментариев + 10 пересылок) / 100 просмотров
    assert post_props["er"] == 0.4
    assert post_props["reactions"] == {
        "total": 25,
        "details": [
            {"emoji": "👍", "count": 20, "percent": 80.0},
            {"emoji": "🔥", "count": 5, "percent": 20.0},
        ],
    }

    assert post_props["post_analysis"] == {
        "status": "completed",
        "why_worked": ["Причина первая", "Причина вторая"],
        "how_to_improve": ["Улучшение первое", "Улучшение второе"],
        "similar_posts": [
            {
                "id": similar_post.id,
                "telegram_message_id": 43,
                "text": "Похожий пост",
                "published_at": similar_post.published_at.isoformat(),
                "permalink": "https://t.me/testchannel/43",
                "views": 500,
                "forwards": 7,
                "comments_count": 3,
                "total_reactions": 4,
            }
        ],
        "model_version": "test-model",
    }

    assert props["channel"]["id"] == channel.channel_id
    assert props["channel"]["title"] == channel.title


def test_post_detail_view_uses_processing_stub_without_analysis(
    client: Client,
    channel: TelegramChannel,
    post: Post,
) -> None:
    url = make_detail_url(channel, post.telegram_message_id)
    with patch.object(
        PostAnalysisService, "trigger_analysis_if_needed"
    ) as trigger_analysis:
        page = get_page(client.get(url))

    assert page["component"] == "Post"
    assert page["url"] == url
    assert page["props"]["post"]["post_analysis"] == {
        "status": "processing",
        "why_worked": [],
        "how_to_improve": [],
        "similar_posts": [],
        "model_version": None,
    }
    trigger_analysis.assert_called_once_with(post)


def test_post_detail_view_handles_zero_views_and_empty_reactions(
    client: Client,
    channel: TelegramChannel,
) -> None:
    post = Post.objects.create(
        channel=channel,
        telegram_message_id=101,
        text="Пост без просмотров и реакций",
        published_at=timezone.now(),
        views=0,
        forwards=3,
        comments_count=2,
    )

    with patch.object(PostAnalysisService, "trigger_analysis_if_needed"):
        page = get_page(
            client.get(make_detail_url(channel, post.telegram_message_id))
        )

    post_props = page["props"]["post"]
    assert post_props["views"] == 0
    assert post_props["er"] == 0.0
    assert post_props["reactions"] == {"total": 0, "details": []}


def test_post_detail_view_returns_404_for_missing_post(
    client: Client,
    channel: TelegramChannel,
) -> None:
    response = client.get(make_detail_url(channel, 999999))

    assert response.status_code == 404

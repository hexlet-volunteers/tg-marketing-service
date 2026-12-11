from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from apps.ai.services.ask_service import ask_about_channel
from apps.parser.models import (
    ChannelStats,
    CompetitorEntry,
    CompetitorSet,
    Post,
    TelegramChannel,
)
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def author(django_user_model):
    return django_user_model.objects.create_user(
        username="author", email="author@example.com", password="pass12345"
    )


@pytest.fixture
def channel():
    ch = TelegramChannel.objects.create(
        channel_id=1001,
        username="testchan",
        title="Тестовый канал",
        description="О тестах",
        participants_count=12345,
        average_views=800,
    )
    ChannelStats.objects.create(
        channel=ch, participants_count=12345, daily_growth=42
    )
    return ch


def test_fallback_when_no_api_key(settings, channel, author):
    settings.AI_ENABLED = True
    settings.AI_API_KEY = None

    result = ask_about_channel(channel, "Когда постить?", user=author)

    assert result.is_fallback is True
    assert "Тестовый канал" in result.answer


def test_fallback_is_deterministic(settings, channel, author):
    settings.AI_API_KEY = None

    first = ask_about_channel(channel, "Когда постить?", user=author)
    second = ask_about_channel(channel, "Когда постить?", user=author)

    assert first.answer == second.answer


def test_channel_context_goes_into_prompt(settings, channel, author):
    settings.AI_ENABLED = True
    settings.AI_API_KEY = "test-key"

    with patch("apps.ai.parsing.generate") as mock_generate:
        mock_generate.return_value = '{"answer": "ok"}'
        result = ask_about_channel(channel, "Как дела?", user=author)

    assert result.is_fallback is False
    assert result.answer == "ok"
    prompt = mock_generate.call_args.kwargs["prompt"]
    assert "Тестовый канал" in prompt
    assert "12345" in prompt
    assert "Как дела?" in prompt


def _ask_and_get_prompt(channel, settings, user=None) -> str:
    if user is None:
        user = User.objects.create_user(
            username="prompt-user", email="p@example.com", password="x"
        )
    settings.AI_ENABLED = True
    settings.AI_API_KEY = "test-key"
    with patch("apps.ai.parsing.generate") as mock_generate:
        mock_generate.return_value = '{"answer": "ok"}'
        ask_about_channel(channel, "Как дела?", user=user)
    return mock_generate.call_args.kwargs["prompt"]


def test_last_messages_go_into_prompt_newest_first(settings, channel):
    channel.last_messages = [
        {"post_id": 1, "post_text": "Старый пост", "post_views": 100},
        {
            "post_id": 2,
            "post_text": "Свежий пост про Django",
            "post_views": 250,
        },
    ]
    channel.save()

    prompt = _ask_and_get_prompt(channel, settings)

    assert "Свежий пост про Django" in prompt
    assert "250" in prompt
    assert prompt.index("Свежий пост") < prompt.index("Старый пост")


def test_dirty_last_messages_do_not_break_context(settings, channel):
    channel.last_messages = [
        "мусор",
        {"post_id": "x", "post_text": "не число"},
        {"post_id": 3, "post_text": None, "post_views": "много"},
        {"post_id": 4, "post_text": "Нормальный пост", "post_views": 10},
    ]
    channel.save()

    prompt = _ask_and_get_prompt(channel, settings)

    assert "Нормальный пост" in prompt
    assert "мусор" not in prompt


def test_long_message_text_is_truncated(settings, channel):
    channel.last_messages = [
        {"post_id": 1, "post_text": "я" * 1000, "post_views": 5},
    ]
    channel.save()

    prompt = _ask_and_get_prompt(channel, settings)

    assert "я" * 300 in prompt
    assert "я" * 301 not in prompt


def test_prompt_marks_missing_competitors_and_best_time(settings, channel):
    prompt = _ask_and_get_prompt(channel, settings)

    assert "<competitors>\nнет данных\n</competitors>" in prompt
    assert "<best_time>\nЧасовой пояс: UTC\nнет данных\n</best_time>" in prompt


@pytest.fixture
def channel_without_stats():
    """Канал без ChannelStats и без категории: парсер ещё не отработал."""
    return TelegramChannel.objects.create(
        channel_id=2002,
        username="newchan",
        title="Новый канал",
        participants_count=100,
        average_views=10,
    )


def test_missing_stats_prompt_says_no_data(settings, channel_without_stats):
    prompt = _ask_and_get_prompt(channel_without_stats, settings)

    assert "Среднесуточный прирост подписчиков: нет данных" in prompt


def test_missing_stats_fallback_does_not_claim_zero_growth(
    settings, channel_without_stats, author
):
    settings.AI_API_KEY = None

    result = ask_about_channel(channel_without_stats, "Как дела?", user=author)

    assert result.is_fallback is True
    assert "прирост за день 0" not in result.answer
    assert "данных о приросте за день пока нет" in result.answer


def test_real_zero_growth_is_kept(settings, channel, author):
    """Страж: настоящий 0 из ChannelStats не должен стать «нет данных»."""
    ChannelStats.objects.create(
        channel=channel, participants_count=12345, daily_growth=0
    )
    settings.AI_API_KEY = None

    result = ask_about_channel(channel, "Как дела?", user=author)
    prompt = _ask_and_get_prompt(channel, settings)

    assert "прирост за день 0" in result.answer
    assert "Среднесуточный прирост подписчиков: 0" in prompt


def test_missing_category_is_not_rendered_as_none(
    settings, channel_without_stats
):
    prompt = _ask_and_get_prompt(channel_without_stats, settings)

    assert "Категория: None" not in prompt
    assert "Категория: нет данных" in prompt


# --- конкуренты ---


def _competitor(channel_id, title, growth=None):
    ch = TelegramChannel.objects.create(
        channel_id=channel_id,
        username=f"comp{channel_id}",
        title=title,
        participants_count=5000,
        average_views=300,
    )
    if growth is not None:
        ChannelStats.objects.create(
            channel=ch, participants_count=5000, daily_growth=growth
        )
    return ch


def _competitor_set(owner, primary, competitors):
    competitor_set = CompetitorSet.objects.create(owner=owner, name="Набор")
    CompetitorEntry.objects.create(
        set=competitor_set, channel=primary, is_primary=True
    )
    for competitor in competitors:
        CompetitorEntry.objects.create(set=competitor_set, channel=competitor)
    return competitor_set


def _block(prompt, tag):
    return prompt.split(f"<{tag}>\n")[1].split(f"\n</{tag}>")[0]


def test_competitors_go_into_prompt(settings, channel, author):
    competitors = [
        _competitor(3001, "Конкурент А", growth=7),
        _competitor(3002, "Конкурент Б"),
    ]
    _competitor_set(author, channel, competitors)

    prompt = _ask_and_get_prompt(channel, settings, author)
    block = _block(prompt, "competitors")

    assert "Конкурент А" in block
    assert "прирост за день 7" in block
    # у второго конкурента статистики нет: не 0, а «нет данных»
    assert "Конкурент Б" in block
    assert "прирост за день нет данных" in block
    # сам канал автора в список конкурентов не попадает
    assert "Тестовый канал" not in block


def test_foreign_competitor_set_is_ignored(
    settings, channel, author, django_user_model
):
    stranger = django_user_model.objects.create_user(
        username="stranger", email="s@example.com", password="pass12345"
    )
    _competitor_set(stranger, channel, [_competitor(3003, "Чужой")])

    prompt = _ask_and_get_prompt(channel, settings, author)

    assert _block(prompt, "competitors") == "нет данных"


def test_set_where_channel_is_not_primary_is_ignored(settings, channel, author):
    other_primary = _competitor(3004, "Другой основной")
    _competitor_set(author, other_primary, [channel])

    prompt = _ask_and_get_prompt(channel, settings, author)

    assert _block(prompt, "competitors") == "нет данных"


# --- лучшее время публикаций ---

# 2026-12-02 это среда
WEDNESDAY_14_UTC = datetime(2026, 12, 2, 14, 0, tzinfo=UTC)


def _posts(channel, published_at, views_list, start_id=1):
    for offset, views in enumerate(views_list):
        Post.objects.create(
            channel=channel,
            telegram_message_id=start_id + offset,
            text="пост",
            published_at=published_at - timedelta(weeks=offset),
            views=views,
        )


def test_best_time_uses_settings_timezone(settings, channel):
    settings.TIME_ZONE = "Asia/Almaty"  # UTC+5
    _posts(channel, WEDNESDAY_14_UTC, [1000, 1200, 1100, 900, 1300])

    block = _block(_ask_and_get_prompt(channel, settings), "best_time")

    assert block.startswith("Часовой пояс: Asia/Almaty\n")
    # 14:00 UTC в среду это 19:00 в Алматы
    assert "Ср 19:00" in block
    assert "в среднем 1100 просмотров (постов: 5)" in block


def test_best_time_ranks_slots_by_average_views(settings, channel):
    _posts(channel, WEDNESDAY_14_UTC, [100, 100, 100])
    friday_9 = WEDNESDAY_14_UTC + timedelta(days=2, hours=-5)
    _posts(channel, friday_9, [900, 700, 800], start_id=100)

    block = _block(_ask_and_get_prompt(channel, settings), "best_time")

    assert block.index("Пт 09:00") < block.index("Ср 14:00")


def test_best_time_needs_enough_posts(settings, channel):
    _posts(channel, WEDNESDAY_14_UTC, [1000, 1200])

    block = _block(_ask_and_get_prompt(channel, settings), "best_time")

    assert block == "Часовой пояс: UTC\nнет данных"

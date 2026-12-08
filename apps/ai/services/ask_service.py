from collections import defaultdict
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings

from apps.ai.parsing import with_ai_fallback
from apps.parser.models import (
    ChannelStats,
    CompetitorSet,
    Post,
    TelegramChannel,
)
from apps.parser.services.competitors import get_competitor_channels
from apps.users.models import User

MAX_QUESTION_LENGTH = 500
LAST_MESSAGES_LIMIT = 5
MESSAGE_TEXT_LIMIT = 300
NO_DATA = "нет данных"

COMPETITORS_LIMIT = 5
BEST_TIME_POSTS_LIMIT = 200
BEST_TIME_MIN_POSTS = 5
BEST_TIME_TOP_SLOTS = 3
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


@dataclass(frozen=True)
class AskResult:
    answer: str
    is_fallback: bool


def build_last_messages_block(channel: TelegramChannel) -> str:
    """Последние посты канала: одна строка на пост, свежие сверху.

    last_messages это свободный JSONField, поэтому типы проверяются:
    грязные записи не должны ронять ответ.
    """
    entries = [
        message
        for message in (channel.last_messages or [])
        if isinstance(message, dict)
        and isinstance(message.get("post_id"), int)
        and not isinstance(message.get("post_id"), bool)
    ]
    entries.sort(key=lambda message: message["post_id"], reverse=True)

    lines: list[str] = []
    for message in entries[:LAST_MESSAGES_LIMIT]:
        raw_text = message.get("post_text")
        text = raw_text if isinstance(raw_text, str) else ""
        # split/join схлопывает переводы строк: пост не сможет
        # притвориться отдельной строкой или тегом промпта
        text = " ".join(text.split())[:MESSAGE_TEXT_LIMIT]
        raw_views = message.get("post_views")
        views = raw_views if isinstance(raw_views, int) else 0
        lines.append(f"- {text or '(без текста)'} (просмотров: {views})")
    return "\n".join(lines) or NO_DATA


def _one_line(text: str | None) -> str:
    """Схлопнуть переводы строк: данные не смогут притвориться тегом."""
    return " ".join((text or "").split())


def build_competitors_block(channel: TelegramChannel, user: User) -> str:
    """Конкуренты из набора пользователя, где этот канал основной.

    Наборы личные (CompetitorSet.owner), поэтому чужие не учитываются.
    Если наборов несколько, берётся самый новый.
    """
    competitor_set = (
        CompetitorSet.objects.filter(
            owner=user,
            entries__channel=channel,
            entries__is_primary=True,
        )
        .order_by("-created_at", "-pk")
        .first()
    )
    if competitor_set is None:
        return NO_DATA

    lines: list[str] = []
    for item in get_competitor_channels(competitor_set):
        if item.channel.pk == channel.pk:
            continue
        growth = (
            item.latest_stats.daily_growth
            if item.latest_stats is not None
            else NO_DATA
        )
        username = item.channel.username
        handle = f" (@{username})" if username else ""
        lines.append(
            f"- {_one_line(item.channel.title)}{handle}: "
            f"подписчиков {item.channel.participants_count}, "
            f"прирост за день {growth}, "
            f"в среднем {item.channel.average_views} просмотров на пост"
        )
        if len(lines) == COMPETITORS_LIMIT:
            break
    return "\n".join(lines) or NO_DATA


def build_best_time_block(channel: TelegramChannel) -> str:
    """Лучшие слоты «день недели + час» по средним просмотрам постов.

    Время публикаций приводится к settings.TIME_ZONE, а сама зона
    передаётся AI отдельной строкой в шаблоне, чтобы «19:00» было понятно.
    """
    tz = ZoneInfo(settings.TIME_ZONE)
    posts = list(
        Post.objects.filter(channel=channel)
        .order_by("-published_at")
        .values_list("published_at", "views")[:BEST_TIME_POSTS_LIMIT]
    )
    if len(posts) < BEST_TIME_MIN_POSTS:
        return NO_DATA

    slots: dict[tuple[int, int], list[int]] = defaultdict(list)
    for published_at, views in posts:
        local = published_at.astimezone(tz)
        slots[(local.weekday(), local.hour)].append(views)

    # Сортировка детерминированная: при равных просмотрах выше слот
    # с большим числом постов, затем по дню недели и часу.
    ranked = sorted(
        slots.items(),
        key=lambda item: (
            -sum(item[1]) / len(item[1]),
            -len(item[1]),
            item[0],
        ),
    )
    lines = [
        f"По последним {len(posts)} постам, лучшие слоты по средним просмотрам:"
    ]
    for (weekday, hour), views_list in ranked[:BEST_TIME_TOP_SLOTS]:
        average = round(sum(views_list) / len(views_list))
        lines.append(
            f"- {WEEKDAYS[weekday]} {hour:02d}:00: в среднем {average} "
            f"просмотров (постов: {len(views_list)})"
        )
    return "\n".join(lines)


def build_channel_context(
    channel: TelegramChannel, user: User
) -> dict[str, Any]:
    """Собрать данные канала под переменные шаблона ask.

    Отсутствие данных передаётся как «нет данных», а не как 0 или None:
    иначе AI и fallback примут пустоту за реальное значение.
    """
    last_stat = (
        ChannelStats.objects.filter(channel=channel)
        .order_by("-parsed_at")
        .first()
    )
    # None, а не 0: нулевой прирост и «статистики ещё нет» это разное
    daily_growth = last_stat.daily_growth if last_stat is not None else None
    return {
        "channel_title": channel.title,
        "category": channel.category or NO_DATA,
        "channel_description": channel.description or "нет описания",
        "participants_count": channel.participants_count,
        "daily_growth": NO_DATA if daily_growth is None else daily_growth,
        "average_views": channel.average_views,
        "last_messages_block": build_last_messages_block(channel),
        # TODO: подставить реальные данные, когда они появятся в БД
        "competitors_block": build_competitors_block(channel, user),
        "timezone": settings.TIME_ZONE,
        "best_time_block": build_best_time_block(channel),
    }


def build_fallback_answer(ctx: dict[str, Any]) -> str:
    """Детерминированный ответ без AI: только данные канала, без random."""
    growth = ctx["daily_growth"]
    growth_text = (
        f"прирост за день {growth}"
        if isinstance(growth, int)
        else "данных о приросте за день пока нет"
    )
    return (
        f"Канал «{ctx['channel_title']}»: "
        f"{ctx['participants_count']} подписчиков, "
        f"{growth_text}, "
        f"в среднем {ctx['average_views']} просмотров на пост. "
        "Это автоматический ответ без AI-анализа."
    )


def ask_about_channel(
    channel: TelegramChannel, question: str, *, user: User
) -> AskResult:
    ctx = build_channel_context(channel, user)
    used_fallback = False

    def fallback() -> dict[str, str]:
        nonlocal used_fallback
        used_fallback = True
        return {"answer": build_fallback_answer(ctx)}

    response = with_ai_fallback("ask", fallback, question=question, **ctx)
    return AskResult(answer=response.answer, is_fallback=used_fallback)

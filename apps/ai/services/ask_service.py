from dataclasses import dataclass
from typing import Any

from apps.ai.parsing import with_ai_fallback
from apps.parser.models import ChannelStats, TelegramChannel

MAX_QUESTION_LENGTH = 500
LAST_MESSAGES_LIMIT = 5
MESSAGE_TEXT_LIMIT = 300
NO_DATA = "нет данных"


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


def build_channel_context(channel: TelegramChannel) -> dict[str, Any]:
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
        "competitors_block": NO_DATA,
        "best_time_block": NO_DATA,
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


def ask_about_channel(channel: TelegramChannel, question: str) -> AskResult:
    ctx = build_channel_context(channel)
    used_fallback = False

    def fallback() -> dict[str, str]:
        nonlocal used_fallback
        used_fallback = True
        return {"answer": build_fallback_answer(ctx)}

    response = with_ai_fallback("ask", fallback, question=question, **ctx)
    return AskResult(answer=response.answer, is_fallback=used_fallback)

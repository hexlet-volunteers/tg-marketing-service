from dataclasses import dataclass

from django.db import transaction
from django.db.models import Prefetch

from apps.parser.models import (
    ChannelStats,
    CompetitorEntry,
    CompetitorSet,
    TelegramChannel,
)
from apps.users.models import User


@dataclass
class CompetitorChannel:
    channel: TelegramChannel
    latest_stats: ChannelStats | None
    is_primary: bool


def get_competitor_channels(
    competitor_set: CompetitorSet,
) -> list[CompetitorChannel]:
    """Возвращает каналы набора с последней статистикой."""

    entries = (
        CompetitorEntry.objects.filter(set=competitor_set)
        .select_related("channel")
        .prefetch_related(
            Prefetch(
                "channel__channelstats_set",
                queryset=ChannelStats.objects.order_by("-parsed_at", "-pk")[:1],
                to_attr="competitor_latest_stats",
            )
        )
        .order_by("-is_primary", "added_at", "pk")
    )

    result = []

    for entry in entries:
        stats: list[ChannelStats] = getattr(
            entry.channel, "competitor_latest_stats"
        )

        result.append(
            CompetitorChannel(
                channel=entry.channel,
                latest_stats=stats[0] if stats else None,
                is_primary=entry.is_primary,
            )
        )

    return result


@transaction.atomic
def get_or_create_author_set(
    user: User, source_channel: TelegramChannel
) -> CompetitorSet:
    """Создаёт набор для конкретного пользователя и канала автора."""
    competitor_set, _ = CompetitorSet.objects.get_or_create(
        owner=user,
        source_channel=source_channel,
        defaults={"name": f"Конкуренты: {source_channel.title}"[:255]},
    )
    CompetitorEntry.objects.get_or_create(
        set=competitor_set,
        channel=source_channel,
        defaults={"is_primary": True},
    )
    return competitor_set


@transaction.atomic
def add_existing_competitor(
    user: User,
    source_channel: TelegramChannel,
    competitor: TelegramChannel,
) -> tuple[CompetitorEntry, bool]:
    """Добавляет публичный канал в набор без дублирования записей."""
    if competitor.pk == source_channel.pk or not competitor.is_public:
        raise ValueError("Канал нельзя добавить в конкуренты")

    competitor_set = get_or_create_author_set(user, source_channel)
    return CompetitorEntry.objects.get_or_create(
        set=competitor_set,
        channel=competitor,
        defaults={"is_primary": False},
    )


def remove_competitor(user: User, channel_id: int, competitor_id: int) -> bool:
    """Отвязывает конкурента только из доступного автору личного набора."""
    if channel_id == competitor_id:
        return False

    deleted, _ = CompetitorEntry.objects.filter(
        set__owner=user,
        set__source_channel_id=channel_id,
        set__source_channel__moderators__user=user,
        channel_id=competitor_id,
        is_primary=False,
    ).delete()
    return deleted > 0

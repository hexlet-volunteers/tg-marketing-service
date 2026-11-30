from dataclasses import dataclass

from django.db.models import Prefetch

from apps.parser.models import (
    ChannelStats,
    CompetitorEntry,
    CompetitorSet,
    TelegramChannel,
)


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

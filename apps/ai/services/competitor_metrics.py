from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db.models import Avg, OuterRef, Subquery, Sum
from django.utils import timezone

from apps.ai.dto.ai_cabinet_dto import CompetitorMetricsDTO
from apps.parser.models import (
    ChannelStats,
    CompetitorSet,
    Post,
    PostReaction,
    TelegramChannel,
)
from apps.parser.services.competitors import get_competitor_channels
from apps.parser.services.metrics import engagement_rate, growth_30d
from apps.users.models import User


@dataclass(frozen=True)
class _PostMetrics:
    er: float = 0.0
    reach: float | None = None


def _post_metrics(
    channel_ids: list[int], start: datetime, end: datetime
) -> dict[int, _PostMetrics]:
    posts = Post.objects.filter(
        channel_id__in=channel_ids,
        published_at__gte=start,
        published_at__lte=end,
    )
    # Считаем реакции отдельно, иначе JOIN повторит просмотры и пересылки
    # для каждого вида реакции под одним постом.
    reactions = {
        row["post__channel_id"]: row["total"]
        for row in PostReaction.objects.filter(post__in=posts)
        .values("post__channel_id")
        .annotate(total=Sum("count"))
    }
    totals = posts.values("channel_id").annotate(
        total_views=Sum("views"),
        reach=Avg("views"),
        comments=Sum("comments_count"),
        shares=Sum("forwards"),
    )
    result = {}
    for row in totals:
        pk = row["channel_id"]
        interactions = row["comments"] + row["shares"] + reactions.get(pk, 0)
        rate = engagement_rate(interactions, row["total_views"])
        result[pk] = _PostMetrics(
            er=round(rate * 100, 2),
            reach=round(row["reach"], 2),
        )
    return result


def _previous_counts(
    channel_ids: list[int], start: datetime
) -> dict[int, int | None]:
    latest = (
        ChannelStats.objects.filter(
            channel_id=OuterRef("pk"), parsed_at__lte=start
        )
        .order_by("-parsed_at", "-pk")
        .values("participants_count")[:1]
    )
    return dict(
        TelegramChannel.objects.filter(pk__in=channel_ids)
        .annotate(previous_count=Subquery(latest))
        .values_list("pk", "previous_count")
    )


def get_competitor_metrics(
    user: User, source: TelegramChannel, now: datetime | None = None
) -> list[CompetitorMetricsDTO]:
    """Данные личного набора для выбранного канала автора."""
    competitor_set = CompetitorSet.objects.filter(
        owner=user, source_channel=source, source_channel__moderators__user=user
    ).first()
    if competitor_set is None:
        return []

    competitors = [
        item
        for item in get_competitor_channels(competitor_set)
        if not item.is_primary
        and item.channel.pk != source.pk
        and item.channel.is_public
    ]
    if not competitors:
        return []

    end = now or timezone.now()
    start = end - timedelta(days=30)
    ids = [item.channel.pk for item in competitors]
    previous = _previous_counts(ids, start)
    metrics = _post_metrics([source.pk, *ids], start, end)
    source_er = metrics.get(source.pk, _PostMetrics()).er

    result = []
    for item in competitors:
        channel = item.channel
        username = (channel.username or "").strip().lstrip("@")
        subscribers = (
            item.latest_stats.participants_count
            if item.latest_stats is not None
            else channel.participants_count
        )
        _, growth = growth_30d(subscribers, previous.get(channel.pk))
        post = metrics.get(channel.pk, _PostMetrics())
        reach = post.reach if post.reach is not None else channel.average_views
        result.append(
            CompetitorMetricsDTO(
                competitor_id=channel.pk,
                name=(
                    f"@{username}"
                    if username and username != "-"
                    else channel.title
                ),
                er=post.er,
                delta=round(post.er - source_er, 2),
                subscribers=subscribers,
                avgReach=reach,
                growth30d=growth,
                reachPerSub=(
                    round(reach / subscribers * 100, 2) if subscribers else 0.0
                ),
            )
        )
    return result

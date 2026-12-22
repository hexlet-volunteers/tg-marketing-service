import asyncio
import logging

from asgiref.sync import sync_to_async
from celery import chord, group, shared_task
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone
from telethon import TelegramClient
from telethon.sessions import StringSession

from apps.admin.moderation.models import ModerationRequest
from apps.parser.models import ChannelStats, Post, TelegramChannel
from apps.parser.parser import tg_parser
from apps.parser.services.analysis import PostAnalysisService
from apps.parser.services.metrics import (
    update_channels_citation_indices,
)
from apps.parser.types import (
    ParsedChannelData,
    normalize_channel_data,
)
from apps.parser.utils import get_telegram_credentials

log = logging.getLogger(__name__)


@shared_task(rate_limit="5/m")
def parse_channel(channel_id: int) -> None:
    """Celery task for channel parse"""
    try:
        channel = TelegramChannel.objects.get(channel_id=channel_id)
    except TelegramChannel.DoesNotExist:
        log.error(f"Channel with ID {channel_id} does not exist in database")
        return
    except DatabaseError as e:
        log.error(f"Database error while fetching channel -;{channel_id} - {e}")
        return

    async def run_parser(channel_obj: TelegramChannel) -> None:
        """Secondary func for async parsing"""
        api_id, api_hash, session_string = get_telegram_credentials(
            require_session=True
        )
        async with TelegramClient(
            StringSession(session_string),
            api_id,
            api_hash,
        ) as client:
            try:
                # make connection with Telegram
                await client.connect()
                identifier = str(channel_obj.username or channel_obj.channel_id)
                data = await tg_parser(identifier, client)
                if data is None:
                    log.warning(
                        "No data parsed for channel %s", channel_obj.channel_id
                    )
                    return
                channel_data = normalize_channel_data(data)
                # using sync_to_async to avoid Django ORM errors
                # (cause ORM is sync)
                # using sync_to_async to avoid Django ORM errors
                # (cause ORM is sync)
                await sync_to_async(save_channel_data)(
                    channel_obj,
                    channel_data,
                )
                await sync_to_async(save_channel_stats)(
                    channel_obj,
                    channel_data,
                )
            except (DatabaseError, IntegrityError) as e:
                log.error(
                    f"Database safe error for {channel_obj.username} - {e}"
                )
            except Exception as e:
                log.error(f"Unexpected error: - {e}", exc_info=True)

    try:
        asyncio.run(run_parser(channel))
    except ConnectionError as e:
        log.error(f"Connection failed for {channel_id}: {e}")


def save_channel_data(
    channel: TelegramChannel,
    data: ParsedChannelData,
) -> None:
    """Save channels data"""
    channel.username = data.get("username")
    channel.title = data["title"]
    channel.description = data.get("description", "Нет описания")
    channel.participants_count = data.get("participants_count", 0)
    channel.pinned_messages = data.get("pinned_messages", [])
    channel.last_messages = data.get("last_messages", [])
    channel.average_views = data.get("average_views", 0)
    channel.parsed_at = timezone.now()
    channel.save()
    log.info(f"Data from channel {channel.title} successfully saved")


def save_channel_stats(
    channel: TelegramChannel, data: ParsedChannelData
) -> None:
    """Save channel stats"""
    last_stats = (
        ChannelStats.objects.filter(channel=channel)
        .order_by("-parsed_at")
        .first()
    )
    current_date = timezone.now()
    current_count = data.get("participants_count", 0)

    # daily growth for participants
    if last_stats and last_stats.parsed_at.date() != current_date.date():
        daily_growth = current_count - last_stats.participants_count
    else:
        daily_growth = last_stats.daily_growth if last_stats else 0

    ChannelStats.objects.create(
        channel=channel,
        participants_count=current_count,
        daily_growth=daily_growth,
        parsed_at=current_date,
    )
    log.info(
        f"Stats for channel {channel.title} saved: "
        f"participants={current_count}, growth={daily_growth}"
        f"Stats for channel {channel.title} saved: "
        f"participants={current_count}, growth={daily_growth}"
    )


async def _fetch_competitor(username: str) -> ParsedChannelData:
    api_id, api_hash, session = get_telegram_credentials(require_session=True)
    client = TelegramClient(StringSession(session), api_id, api_hash)
    try:
        await client.connect()
        return normalize_channel_data(await tg_parser(username, client))
    finally:
        await client.disconnect()


def fail_competitor_request(request_id: int, reason: str) -> None:
    ModerationRequest.objects.filter(
        pk=request_id, status="pending", channel_by__isnull=True
    ).update(
        status="rejected", reject_reason=reason, resolved_at=timezone.now()
    )


def _pending_competitor_request(
    request_id: int, *, lock: bool = False
) -> ModerationRequest | None:
    pending = ModerationRequest.objects.filter(
        pk=request_id, status="pending", channel_by__isnull=True
    )
    if lock:
        pending = pending.select_for_update()
    submission = pending.first()
    if submission is not None and submission.competitor_source_id is None:
        fail_competitor_request(request_id, "Канал автора удалён")
        return None
    return submission


@shared_task(rate_limit="5/m")
def parse_competitor(request_id: int) -> None:
    """Заполняет заявку после парсинга, оставляя публикацию модератору."""
    submission = _pending_competitor_request(request_id)
    if submission is None:
        return

    try:
        data = asyncio.run(_fetch_competitor(submission.channel_identifier))
        with transaction.atomic():
            current = _pending_competitor_request(request_id, lock=True)
            if current is None:
                return

            # BaseParser уже создал непубличную запись при парсинге.
            channel = TelegramChannel.objects.select_for_update().get(
                channel_id=data["channel_id"]
            )
            save_channel_data(channel, data)
            save_channel_stats(channel, data)
            current.channel_by = channel
            current.save(update_fields=["channel_by"])
    except Exception:
        log.exception("Ошибка парсинга конкурента по заявке %s", request_id)
        fail_competitor_request(request_id, "Не удалось получить данные канала")
        raise


@shared_task
def parse_all_channels() -> None:
    channels = list(TelegramChannel.objects.all())
    if not channels:
        return

    # Создаем  группу задач
    job = group(parse_channel.si(channel.channel_id) for channel in channels)  # type: ignore

    chord(job)(update_citation_indices_task.si())  # type: ignore

    log.info(f"Workflow started: {len(channels)}")


@shared_task
def run_post_analysis_task(post_id: int):
    try:
        post = Post.objects.get(id=post_id)
        # Создаем экземпляр сервиса и запускаем тяжелый метод
        service = PostAnalysisService()
        service.get_analysis(post)
        log.info(f"Analysis completed for post {post_id}")
    except Post.DoesNotExist:
        log.error(f"Post {post_id} not found for analysis")
    except Exception as e:
        log.error(
            f"Error during analysis for post {post_id}: {e}", exc_info=True
        )


@shared_task
def update_citation_indices_task() -> None:
    """
    Задача для пересчета индексов цитируемости всех каналов.
    Выполняется в фоне, чтобы не нагружать процесс парсинга.
    """
    log.info("Starting global citation index recalculation...")
    try:
        update_channels_citation_indices()
        log.info("Citation index recalculation completed successfully.")
    except Exception as e:
        log.error(
            f"Error during citation index recalculation: {e}", exc_info=True
        )

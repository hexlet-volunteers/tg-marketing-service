import logging
from functools import partial
from typing import cast

from celery import Task
from django.conf import settings
from django.db import transaction
from django.http import HttpRequest
from django_ratelimit.core import get_usage  # type: ignore[import-untyped]

from apps.admin.moderation.models import ModerationRequest
from apps.parser.models import TelegramChannel
from apps.parser.tasks import fail_competitor_request, parse_competitor
from apps.users.models import User

log = logging.getLogger(__name__)


class CompetitorLimitError(Exception):
    pass


class ParserUnavailableError(Exception):
    pass


def _enqueue(request_id: int) -> None:
    try:
        task = cast("Task[[int], None]", parse_competitor)
        task.delay(request_id)
    except Exception as exc:
        log.exception("Не удалось поставить заявку %s в очередь", request_id)
        fail_competitor_request(request_id, "Очередь парсера недоступна")
        raise ParserUnavailableError from exc


@transaction.atomic
def submit_competitor(
    request: HttpRequest,
    user: User,
    source: TelegramChannel,
    username: str,
    cached_channel: TelegramChannel | None,
) -> ModerationRequest:
    # Сериализуем проверку лимита и создание заявок одного автора.
    User.objects.select_for_update().get(pk=user.pk)
    pending = ModerationRequest.objects.filter(
        submitted_by=user, status="pending"
    )
    existing = pending.filter(
        competitor_source=source, channel_identifier=username
    ).first()
    if existing is not None:
        return existing

    if pending.count() >= settings.PARSER_MAX_PENDING_REQUESTS:
        raise CompetitorLimitError("Слишком много заявок на модерации")

    usage = get_usage(
        request,
        group="parser_channel_submission",
        key="user",
        rate=settings.PARSER_RATE_LIMIT,
        method="POST",
        increment=True,
    )
    if usage and usage["should_limit"]:
        raise CompetitorLimitError("Слишком много запросов. Попробуйте позже")

    submission = ModerationRequest.objects.create(
        submitted_by=user,
        competitor_source=source,
        channel_identifier=username,
        channel_by=cached_channel,
        status="pending",
        category="Другое",
        country="",
        language="",
    )
    if cached_channel is None:
        transaction.on_commit(partial(_enqueue, submission.pk))
    return submission

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.admin.moderation.models import ModerationRequest
from apps.parser.models import TelegramChannel
from apps.parser.services.competitors import add_existing_competitor
from apps.users.models import User


class ModerationError(ValueError):
    """Ошибка бизнес-правил обработки заявки."""


class ModerationService:
    """Изменяет заявки и связанные каналы в одной транзакции."""

    @classmethod
    @transaction.atomic
    def approve(
        cls,
        request_id: int,
        moderator: User,
        *,
        category: str,
        is_verified: bool,
    ) -> ModerationRequest:
        category = category.strip()
        if not category:
            raise ModerationError("Категория обязательна")
        if len(category) > 255:
            raise ModerationError("Категория слишком длинная")

        try:
            with transaction.atomic():
                moderation_request = cls._get_pending(request_id)
                channel_id = moderation_request.channel_by_id
                channel = (
                    TelegramChannel.objects.select_for_update()
                    .filter(pk=channel_id)
                    .first()
                    if channel_id is not None
                    else None
                )
                if channel is None:
                    raise ModerationError(
                        "Нельзя одобрить заявку без связанного канала"
                    )
                moderation_request.channel_by = channel

                username = channel.username
                duplicate = cls._find_duplicate(channel, username)
                resolved_at = timezone.now()

                if duplicate is not None:
                    return cls._mark_duplicate(moderation_request, moderator)

                channel.category = category
                channel.is_verified = is_verified
                channel.verified_at = resolved_at if is_verified else None
                channel.is_public = True
                channel.save(
                    update_fields=[
                        "category",
                        "is_verified",
                        "verified_at",
                        "is_public",
                    ]
                )

                moderation_request.status = "approved"
                moderation_request.category = category
                moderation_request.moderator = moderator
                moderation_request.resolved_at = resolved_at
                moderation_request.reject_reason = None
                moderation_request.save(
                    update_fields=[
                        "status",
                        "category",
                        "moderator",
                        "resolved_at",
                        "reject_reason",
                    ]
                )
        except IntegrityError:
            # Вторая параллельная транзакция уже опубликовала такой username.
            with transaction.atomic():
                moderation_request = cls._get_pending(request_id)
                return cls._mark_duplicate(
                    moderation_request,
                    moderator,
                )

        source_id = moderation_request.competitor_source_id
        if source_id is not None and source_id != channel.pk:
            author = moderation_request.submitted_by
            source = TelegramChannel.objects.filter(
                pk=source_id, moderators__user=author
            ).first()
            if source is not None:
                add_existing_competitor(author, source, channel)

        return moderation_request

    @staticmethod
    def reject(
        request_id: int,
        moderator: User,
        *,
        reason: str,
    ) -> ModerationRequest:
        reason = reason.strip()
        if not reason:
            raise ModerationError("Причина отклонения обязательна")

        with transaction.atomic():
            moderation_request = ModerationService._get_pending(request_id)
            moderation_request.status = "rejected"
            moderation_request.reject_reason = reason
            moderation_request.moderator = moderator
            moderation_request.resolved_at = timezone.now()
            moderation_request.save(
                update_fields=[
                    "status",
                    "reject_reason",
                    "moderator",
                    "resolved_at",
                ]
            )
            return moderation_request

    @staticmethod
    def _get_pending(request_id: int) -> ModerationRequest:
        moderation_request = (
            ModerationRequest.objects.select_for_update()
            .filter(pk=request_id)
            .first()
        )
        if moderation_request is None:
            raise ModerationError("Заявка не найдена")
        if moderation_request.status != "pending":
            raise ModerationError("Заявка уже обработана")
        return moderation_request

    @classmethod
    def _find_duplicate(
        cls,
        channel: TelegramChannel | None,
        username: str | None,
    ) -> TelegramChannel | None:
        if not username:
            return None

        normalized_username = username.strip().lstrip("@")
        if not normalized_username or normalized_username == "-":
            return None

        channels = TelegramChannel.objects.filter(
            username__iexact=normalized_username
        )

        if channel is not None and channel.pk is not None:
            channels = channels.exclude(pk=channel.pk)

        return channels.first()

    @staticmethod
    def _mark_duplicate(
        moderation_request: ModerationRequest,
        moderator: User,
    ) -> ModerationRequest:
        moderation_request.status = "duplicate"
        moderation_request.moderator = moderator
        moderation_request.resolved_at = timezone.now()
        moderation_request.save(
            update_fields=[
                "status",
                "moderator",
                "resolved_at",
            ],
        )
        return moderation_request

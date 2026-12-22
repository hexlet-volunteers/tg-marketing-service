import json
from typing import Any, cast

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.generic.base import View
from django_ratelimit.core import get_usage  # type: ignore[import-untyped]

from apps.ai.services.ai_cabinet_service import AICabinetService
from apps.ai.services.ask_service import MAX_QUESTION_LENGTH, ask_about_channel
from apps.parser.models import TelegramChannel
from apps.users.models import User
from config.mixins import UserAuthenticationCheckMixin
from config.renderers import render_inertia_from_dto


class AICabinetView(UserAuthenticationCheckMixin, View):
    """AI-кабинет автора (Inertia: AICabinet).

    Данные собираются из AIInsight, Post, TelegramChannel и ChannelStats.
    """

    def get(
        self,
        request: HttpRequest,
        *args: Any,
        **kwargs: Any,
    ) -> HttpResponse:
        user = cast(User, request.user)

        assignments = user.moderated_channels.select_related(
            "channel"
        ).order_by("channel_id")

        requested_channel_id = request.GET.get("channel_id")

        if requested_channel_id is None:
            assignment = assignments.first()

            if assignment is None:
                raise PermissionDenied(
                    "Кабинет доступен только владельцам и модераторам каналов"
                )
        else:
            if not requested_channel_id.isdecimal():
                raise Http404("Канал не найден")

            assignment = get_object_or_404(
                assignments,
                channel_id=int(requested_channel_id),
            )

        dto = AICabinetService(
            user=user,
            channel=assignment.channel,
        ).build()

        return render_inertia_from_dto(
            request,
            "AICabinet",
            props=dto,
        )


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


class AskAIView(View):
    """POST: вопрос AI о канале автора.

    Тело запроса: {"channel": <pk канала>, "question": str}, где pk тот же,
    что приходит в props кабинета channel.id.
    """

    def post(self, request: HttpRequest) -> JsonResponse:
        if not request.user.is_authenticated:
            return _error("Требуется авторизация.", 401)

        usage = get_usage(
            request,
            group="ask_ai",
            key="user",
            rate=settings.ASK_AI_RATE_LIMIT,
            method="POST",
            increment=True,
        )
        if usage and usage["should_limit"]:
            return _error("Слишком много запросов. Попробуйте позже.", 429)

        try:
            payload = json.loads(request.body)
        except json.JSONDecodeError:
            return _error("Некорректный JSON.", 400)
        if not isinstance(payload, dict):
            return _error("Ожидается JSON-объект.", 400)

        channel_pk = payload.get("channel")
        question = payload.get("question")
        if not isinstance(channel_pk, int) or isinstance(channel_pk, bool):
            return _error("Поле channel должно быть числом.", 400)
        if not isinstance(question, str) or not question.strip():
            return _error("Поле question не должно быть пустым.", 400)
        question = question.strip()
        if len(question) > MAX_QUESTION_LENGTH:
            return _error(
                f"Вопрос длиннее {MAX_QUESTION_LENGTH} символов.", 400
            )

        # Один запрос: канал существует И пользователь его модератор.
        # Для чужого и несуществующего канала ответ одинаковый,
        # чтобы не раскрывать, какие каналы есть в базе.
        channel = TelegramChannel.objects.filter(
            pk=channel_pk, moderators__user=request.user
        ).first()

        if channel is None:
            return _error("Нет доступа к каналу.", 403)

        result = ask_about_channel(channel, question, user=request.user)
        return JsonResponse(
            {"answer": result.answer, "fallback": result.is_fallback}
        )

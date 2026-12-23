from typing import Any, cast

from django.core.exceptions import PermissionDenied
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic.base import View

from apps.ai.services.ai_cabinet_service import AICabinetService
from apps.ai.services.idea_service import IdeaService
from apps.parser.models import AIInsight, ChannelModerator
from apps.users.models import User
from config.mixins import UserAuthenticationCheckMixin
from config.renderers import render_inertia_from_dto


def _resolve_assignment(
    user: User,
    channel_id: str | None,
) -> ChannelModerator:
    """Находит канал пользователя по ``channel_id`` или первый доступный."""
    assignments = user.moderated_channels.select_related("channel").order_by(
        "channel_id"
    )

    if channel_id is None:
        assignment = assignments.first()
        if assignment is None:
            raise PermissionDenied(
                "Кабинет доступен только владельцам и модераторам каналов"
            )
        return assignment

    if not channel_id.isdecimal():
        raise Http404("Канал не найден")

    return get_object_or_404(assignments, channel_id=int(channel_id))


class AICabinetView(UserAuthenticationCheckMixin, View):
    """AI-кабинет автора (Inertia: AICabinet)."""

    def get(
        self,
        request: HttpRequest,
        *args: Any,
        **kwargs: Any,
    ) -> HttpResponse:
        user = cast(User, request.user)
        assignment = _resolve_assignment(user, request.GET.get("channel_id"))

        dto = AICabinetService(
            user=user,
            channel=assignment.channel,
        ).build()

        return render_inertia_from_dto(
            request,
            "AICabinet",
            props=dto,
        )


class IdeasRefreshView(UserAuthenticationCheckMixin, View):
    """Перегенерация идей кабинета автора."""

    def post(
        self,
        request: HttpRequest,
        *args: Any,
        **kwargs: Any,
    ) -> HttpResponse:
        user = cast(User, request.user)
        # Refresh mutates data: unlike the cabinet GET, it must never
        # silently choose the first assigned channel.
        channel_ids = set(
            request.GET.getlist("channel_id")
            + request.POST.getlist("channel_id")
        )
        if len(channel_ids) != 1 or "" in channel_ids:
            if not user.moderated_channels.exists():
                raise PermissionDenied(
                    "Кабинет доступен только владельцам и модераторам каналов"
                )
            return HttpResponseBadRequest("Укажите один channel_id")

        assignment = _resolve_assignment(user, channel_ids.pop())

        IdeaService(channel=assignment.channel).refresh()

        request.session["flash"] = {"success": "Идеи обновлены"}
        cabinet_url = reverse("ai:ai_cabinet")
        return redirect(f"{cabinet_url}?channel_id={assignment.channel.pk}")


class InsightReadView(UserAuthenticationCheckMixin, View):
    """Помечает инсайт доступного пользователю канала как прочитанный."""

    def post(
        self,
        request: HttpRequest,
        pk: int,
        *args: Any,
        **kwargs: Any,
    ) -> JsonResponse:
        user = cast(User, request.user)
        insight = AIInsight.objects.filter(
            pk=pk,
            user=user,
            channel__moderators__user=user,
        ).first()

        if insight is None:
            return JsonResponse(
                {"error": "Инсайт не найден"},
                status=404,
            )

        insight.is_read = True
        insight.save(update_fields=["is_read"])

        return JsonResponse(
            {
                "id": insight.pk,
                "is_read": insight.is_read,
            }
        )

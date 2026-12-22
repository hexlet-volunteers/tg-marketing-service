import json
from typing import Any, cast

from django.http import HttpRequest, JsonResponse
from django.views import View

from apps.ai.competitor_forms import (
    CompetitorAddForm,
    CompetitorChannelForm,
    CompetitorRemoveForm,
)
from apps.ai.services.competitor_metrics import get_competitor_metrics
from apps.ai.services.competitor_requests import (
    CompetitorLimitError,
    ParserUnavailableError,
    submit_competitor,
)
from apps.parser.models import TelegramChannel
from apps.parser.services.competitors import (
    add_existing_competitor,
    remove_competitor,
)
from apps.parser.views import ChannelLookupView, is_channel_in_cooldown
from apps.users.models import User
from config.mixins import UserAuthenticationCheckMixin


class CompetitorSearchView(UserAuthenticationCheckMixin, ChannelLookupView):
    """Поиск публичных каналов для добавления в конкуренты."""

    def get(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> JsonResponse:
        user = cast(User, request.user)
        if not user.moderated_channels.exists():
            return JsonResponse(
                {"error": "Доступно только владельцам и модераторам каналов"},
                status=403,
            )

        return super().get(request, *args, **kwargs)


def _post_data(request: HttpRequest) -> dict[str, Any] | None:
    if request.content_type == "application/json":
        try:
            data = json.loads(request.body)
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    return request.POST.dict()


def _get_source_channel(user: User, channel_id: int) -> TelegramChannel | None:
    assignment = (
        user.moderated_channels.select_related("channel")
        .filter(channel_id=channel_id)
        .first()
    )
    return assignment.channel if assignment is not None else None


class CompetitorListView(UserAuthenticationCheckMixin, View):
    """Сравнительные метрики конкурентов выбранного канала автора."""

    def get(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> JsonResponse:
        form = CompetitorChannelForm(request.GET)
        if not form.is_valid():
            return JsonResponse(
                {"errors": form.errors.get_json_data()},
                status=400,
            )

        user = cast(User, request.user)
        source = _get_source_channel(user, form.cleaned_data["channel_id"])
        if source is None:
            return JsonResponse({"error": "Канал не найден"}, status=404)

        competitors = get_competitor_metrics(user, source)
        return JsonResponse(
            {
                "channel_id": source.pk,
                "competitors": [
                    item.model_dump(mode="json") for item in competitors
                ],
            }
        )


class CompetitorAddView(UserAuthenticationCheckMixin, View):
    """Добавление канала в набор конкурентов автора."""

    def post(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> JsonResponse:
        data = _post_data(request)
        if data is None:
            return JsonResponse({"error": "Некорректный JSON"}, status=400)

        form = CompetitorAddForm(data)
        if not form.is_valid():
            return JsonResponse(
                {"errors": form.errors.get_json_data()},
                status=400,
            )

        user = cast(User, request.user)
        source_channel = _get_source_channel(
            user, form.cleaned_data["channel_id"]
        )
        if source_channel is None:
            return JsonResponse({"error": "Канал не найден"}, status=404)

        username = form.cleaned_data["channel_identifier"]
        if username:
            competitor = (
                TelegramChannel.objects.filter(username__iexact=username)
                .order_by("-is_public", "pk")
                .first()
            )
        else:
            competitor = TelegramChannel.objects.filter(
                pk=form.cleaned_data["competitor_id"], is_public=True
            ).first()
            if competitor is None:
                return JsonResponse({"error": "Канал не найден"}, status=404)

        if source_channel == competitor:
            return JsonResponse(
                {"error": "Нельзя добавить свой канал в конкуренты"},
                status=400,
            )

        if competitor is None or not competitor.is_public:
            cached = (
                competitor
                if competitor is not None and is_channel_in_cooldown(competitor)
                else None
            )
            try:
                submission = submit_competitor(
                    request, user, source_channel, username, cached
                )
            except CompetitorLimitError as exc:
                return JsonResponse({"error": str(exc)}, status=429)
            except ParserUnavailableError:
                return JsonResponse(
                    {"error": "Очередь парсера недоступна"}, status=503
                )
            return JsonResponse(
                {"status": "pending", "request_id": submission.pk}, status=202
            )

        entry, created = add_existing_competitor(
            user, source_channel, competitor
        )
        return JsonResponse(
            {
                "status": "added",
                "entry_id": entry.pk,
                "set_id": entry.set_id,
                "competitor_id": entry.channel_id,
            },
            status=201 if created else 200,
        )


class CompetitorRemoveView(UserAuthenticationCheckMixin, View):
    """Отвязка конкурента от выбранного канала автора."""

    def post(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> JsonResponse:
        data = _post_data(request)
        if data is None:
            return JsonResponse({"error": "Некорректный JSON"}, status=400)

        form = CompetitorRemoveForm(data)
        if not form.is_valid():
            return JsonResponse(
                {"errors": form.errors.get_json_data()},
                status=400,
            )

        competitor_id = form.cleaned_data["competitor_id"]
        if not remove_competitor(
            cast(User, request.user),
            form.cleaned_data["channel_id"],
            competitor_id,
        ):
            return JsonResponse({"error": "Конкурент не найден"}, status=404)

        return JsonResponse(
            {"status": "removed", "competitor_id": competitor_id}
        )

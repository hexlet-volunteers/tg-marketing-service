from typing import Any, cast

from django.http import HttpRequest, JsonResponse

from apps.parser.views import ChannelLookupView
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

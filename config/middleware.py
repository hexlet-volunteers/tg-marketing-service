from typing import Any, Callable

from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import get_token
from inertia.share import share

from apps.billing.models import Plan, Subscription
from apps.users.constants import UserRole


class SharedInertiaPropsMiddleware:
    """Канонический слой общих Inertia-props.

    См. docs/inertia-shared-props.md
    """

    VALID_ROLES = {
        UserRole.GUEST,
        UserRole.USER,
        UserRole.PARTNER,
        UserRole.STAFF,
        UserRole.ADMIN,
        UserRole.CHANNEL_MODERATOR,
    }

    def __init__(
        self, get_response: Callable[[HttpRequest], HttpResponse]
    ) -> None:
        self.get_response = get_response

    def _get_role(self, request: HttpRequest) -> str:
        if not request.user.is_authenticated:
            return UserRole.GUEST

        # Канонический источник — request.role (устанавливается RoleMiddleware).
        role = getattr(request, "role", None)
        if role is None:
            role = getattr(request.user, "role", None)

        normalized_role = str(role).strip().lower() if role else UserRole.USER
        if normalized_role in self.VALID_ROLES:
            return normalized_role

        return UserRole.USER

    def _is_admin(self, request: HttpRequest) -> bool:
        if not request.user.is_authenticated:
            return False

        return self._get_role(request) == UserRole.ADMIN

    def _get_auth_payload(self, request: HttpRequest) -> dict[str, Any] | None:
        if not request.user.is_authenticated:
            return None

        user = request.user
        role = self._get_role(request)

        return {
            "id": user.id,
            "name": user.get_full_name() or user.username,
            "email": user.email,
            "avatar_url": user.avatar_image or "",
            "role": role,
        }

    def _get_upgrade_banner(
        self, request: HttpRequest
    ) -> tuple[bool, str | None]:
        """Флаг баннера «Перейти на Pro» и рекомендуемый тариф.

        Баннер показываем авторизованному пользователю на тарифе Free
        (или без подписки). Для Pro, Agency и гостей он выключен, а
        рекомендуемый тариф равен None. Статус подписки не учитывается.

        Триггер «близость к лимитам» не реализован: каналы и AI-запросы
        считаются отдельными запросами к БД, а middleware работает на
        каждый запрос. См. docs/inertia-shared-props.md.

        Для авторизованного пользователя делается один лёгкий запрос:
        берётся только код тарифа.
        """
        if not request.user.is_authenticated:
            return False, None

        current_code = (
            Subscription.objects.filter(user_id=request.user.pk)
            .values_list("plan__code", flat=True)
            .first()
        )
        if current_code is None or current_code == Plan.Code.FREE:
            return True, Plan.Code.PRO.value

        return False, None

    def __call__(self, request: HttpRequest) -> HttpResponse:
        flash = request.session.pop("flash", None)
        if not isinstance(flash, dict) or not flash:
            flash = None

        show_upgrade_banner, plan_code = self._get_upgrade_banner(request)

        share(
            request,
            auth=self._get_auth_payload(request),
            role=self._get_role(request),
            is_admin=self._is_admin(request),
            csrfToken=get_token(request),
            flash=flash,
            show_upgrade_banner=show_upgrade_banner,
            plan_code=plan_code,
        )
        response = self.get_response(request)

        # Flash не должен теряться на промежуточных редиректах:
        # если ответ — redirect, возвращаем flash в сессию,
        # чтобы следующий запрос мог его извлечь.
        if (
            flash is not None
            and 300 <= response.status_code < 400
            and "flash" not in request.session
        ):
            request.session["flash"] = flash

        return response

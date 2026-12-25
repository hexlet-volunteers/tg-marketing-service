from typing import Any, cast

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.generic.base import View

from apps.billing.checkout_request import (
    CheckoutRequestError,
    parse_checkout_command,
)
from apps.billing.services.checkout_service import (
    IdempotencyConflictError,
    IdempotencyInProgressError,
    InvalidPlanError,
    PaymentDeclinedError,
    checkout,
)
from apps.billing.services.payment_gateway import PaymentGatewayError
from apps.users.models import User
from config.mixins import UserAuthenticationCheckMixin


class CheckoutView(UserAuthenticationCheckMixin, View):
    """POST /billing/checkout/ — оплата тарифа и активация подписки."""

    def post(
        self, request: HttpRequest, *args: Any, **kwargs: Any
    ) -> HttpResponse:
        try:
            command = parse_checkout_command(request)
            result = checkout(
                cast(User, request.user),
                command,
            )
        except CheckoutRequestError as error:
            return JsonResponse(
                error.response_body,
                status=error.status_code,
            )
        except InvalidPlanError as error:
            return JsonResponse(
                {"errors": {"plan_code": [error.public_message]}},
                status=400,
            )
        except IdempotencyConflictError:
            return JsonResponse(
                {"error": "idempotency_key_conflict"},
                status=409,
            )
        except IdempotencyInProgressError:
            return JsonResponse(
                {"error": "idempotency_in_progress"},
                status=409,
            )
        except PaymentDeclinedError as error:
            return JsonResponse(
                {
                    "error": "payment_declined",
                    "errors": {"card": [error.public_message]},
                },
                status=402,
            )
        except PaymentGatewayError:
            return JsonResponse(
                {"error": "payment_gateway_unavailable"},
                status=503,
            )

        return JsonResponse(result.response, status=200)

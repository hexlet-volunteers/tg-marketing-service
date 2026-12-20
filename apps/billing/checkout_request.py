import json
from typing import Any

from django.http import HttpRequest
from pydantic import ValidationError

from apps.billing.dto.checkout_dto import (
    CheckoutCommand,
    CheckoutRequestDTO,
)
from config.utils import pydantic_field_errors

IDEMPOTENCY_KEY_MAX_LENGTH = 255


class CheckoutRequestError(Exception):
    """Ошибка разбора HTTP-запроса на оплату."""

    def __init__(
        self,
        status_code: int,
        response_body: dict[str, Any],
    ) -> None:
        self.status_code = status_code
        self.response_body = response_body
        super().__init__("Invalid checkout request")


def _normalize_idempotency_key(raw_key: str | None) -> str | None:
    if raw_key is None:
        return None

    key = raw_key.strip()
    if not key or len(key) > IDEMPOTENCY_KEY_MAX_LENGTH:
        raise CheckoutRequestError(
            400,
            {
                "errors": {
                    "Idempotency-Key": [
                        "Ключ идемпотентности должен быть непустой "
                        "строкой длиной до "
                        f"{IDEMPOTENCY_KEY_MAX_LENGTH} символов."
                    ]
                }
            },
        )
    return key


def parse_checkout_command(request: HttpRequest) -> CheckoutCommand:
    """Разбирает тело и заголовок запроса в проверенную команду."""
    if request.content_type != "application/json":
        raise CheckoutRequestError(
            415,
            {"error": "unsupported_media_type"},
        )

    try:
        raw_payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError as error:
        raise CheckoutRequestError(
            400,
            {"error": "invalid_json"},
        ) from error

    if not isinstance(raw_payload, dict):
        raise CheckoutRequestError(
            400,
            {"error": "invalid_json"},
        )

    try:
        payload = CheckoutRequestDTO.model_validate(raw_payload)
    except ValidationError as error:
        raise CheckoutRequestError(
            400,
            {"errors": pydantic_field_errors(error)},
        ) from error

    idempotency_key = _normalize_idempotency_key(
        request.headers.get("Idempotency-Key")
    )
    return CheckoutCommand(
        payload=payload,
        idempotency_key=idempotency_key,
    )

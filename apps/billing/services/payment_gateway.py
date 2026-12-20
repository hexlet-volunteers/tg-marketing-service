import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


class PaymentGatewayError(Exception):
    """Платёжный шлюз недоступен или вернул ошибку."""


class DeclineReason(StrEnum):
    """Безопасная причина отклонения платежа для клиента."""

    CARD_DECLINED = "card_declined"
    INSUFFICIENT_FUNDS = "insufficient_funds"
    EXPIRED_CARD = "expired_card"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class PaymentRequest:
    amount: Decimal
    currency: str
    card_number: str
    card_expiry: str
    card_cvc: str
    email: str


@dataclass(frozen=True)
class PaymentResult:
    succeeded: bool
    transaction_id: str
    decline_reason: DeclineReason | None = None


class PaymentGateway(ABC):
    """Сменяемый интерфейс платёжного шлюза."""

    provider: str = "unknown"

    @abstractmethod
    def charge(self, request: PaymentRequest) -> PaymentResult:
        """Проводит списание и возвращает результат."""


class MockPaymentGateway(PaymentGateway):
    """Демо-шлюз: проводит оплату без реального списания."""

    provider = "mock"

    def charge(self, request: PaymentRequest) -> PaymentResult:
        if request.card_number.endswith("0002"):
            return PaymentResult(
                succeeded=False,
                transaction_id="",
                decline_reason=DeclineReason.CARD_DECLINED,
            )
        return PaymentResult(
            succeeded=True,
            transaction_id=f"mock-{uuid.uuid4().hex}",
        )


def get_payment_gateway() -> PaymentGateway:
    """Возвращает настроенный шлюз (по умолчанию Mock)."""
    path = getattr(
        settings,
        "BILLING_PAYMENT_GATEWAY",
        "apps.billing.services.payment_gateway.MockPaymentGateway",
    )
    try:
        gateway_class = import_string(path)
        return gateway_class()
    except (ImportError, AttributeError, TypeError) as error:
        logger.exception("Не удалось инициализировать платёжный шлюз: %s", path)
        raise PaymentGatewayError("Платёжный шлюз недоступен.") from error

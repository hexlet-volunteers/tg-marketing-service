import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any, cast

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.billing.dto.checkout_dto import (
    CheckoutCommand,
    CheckoutRequestDTO,
)
from apps.billing.dto.payment_dto import PaymentResponseDTO
from apps.billing.models import (
    CheckoutIdempotency,
    Payment,
    Plan,
    Subscription,
)
from apps.billing.services.payment_gateway import (
    DeclineReason,
    PaymentGateway,
    PaymentGatewayError,
    PaymentRequest,
    get_payment_gateway,
)
from apps.billing.services.subscription_service import (
    get_subscription,
    serialize_subscription,
)
from apps.users.models import User

logger = logging.getLogger(__name__)

PERIOD_DURATIONS = {
    Subscription.BillingPeriod.MONTHLY: timedelta(days=30),
    Subscription.BillingPeriod.ANNUAL: timedelta(days=365),
}

DEFAULT_DECLINE_MESSAGE = "Платёж отклонён."
DECLINE_MESSAGES = {
    DeclineReason.CARD_DECLINED: "Карта отклонена банком.",
    DeclineReason.INSUFFICIENT_FUNDS: "Недостаточно средств на карте.",
    DeclineReason.EXPIRED_CARD: "Срок действия карты истёк.",
    DeclineReason.UNKNOWN: DEFAULT_DECLINE_MESSAGE,
}
PUBLIC_DECLINE_MESSAGES = frozenset(DECLINE_MESSAGES.values())


class InvalidPlanError(Exception):
    """Выбранный тариф нельзя оплатить."""

    def __init__(self, public_message: str) -> None:
        self.public_message = public_message
        super().__init__(public_message)


class PaymentDeclinedError(Exception):
    """Платёжный шлюз отклонил оплату."""

    def __init__(
        self,
        public_message: str = DEFAULT_DECLINE_MESSAGE,
    ) -> None:
        self.public_message = public_message
        super().__init__(public_message)


class IdempotencyConflictError(Exception):
    """Ключ идемпотентности уже использован с другим запросом."""


class IdempotencyInProgressError(Exception):
    """Запрос с этим ключом идемпотентности ещё обрабатывается."""


@dataclass(frozen=True)
class CheckoutResult:
    subscription: Subscription | None
    payment: Payment | None
    response: dict[str, Any]


def _resolve_plan(plan_code: str) -> Plan:
    plan = Plan.objects.filter(code__iexact=plan_code.strip()).first()
    if plan is None:
        raise InvalidPlanError("Неизвестный тариф.")
    if plan.code == Plan.Code.FREE:
        raise InvalidPlanError("Тариф Free не требует оплаты.")
    return plan


def _period_price(plan: Plan, billing_period: str) -> Decimal:
    if billing_period == Subscription.BillingPeriod.ANNUAL:
        return plan.annual_price
    return plan.monthly_price


def _request_hash(
    plan: Plan,
    billing_period: str,
    payload: CheckoutRequestDTO,
) -> str:
    canonical = {
        "plan_code": plan.code,
        "billing_period": billing_period,
        "card_number": payload.card.number,
        "card_expiry": payload.card.expiry,
        "card_cvc": payload.card.cvc,
        "email": payload.email,
    }
    encoded = json.dumps(
        canonical,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _claim_idempotency_key(
    user: User,
    key: str,
    request_hash: str,
) -> tuple[CheckoutIdempotency, bool]:
    try:
        with transaction.atomic():
            record = CheckoutIdempotency.objects.create(
                user=user,
                key=key,
                request_hash=request_hash,
            )
        return record, True
    except IntegrityError:
        record = CheckoutIdempotency.objects.get(user=user, key=key)
        return record, False


def _store_failure(
    record: CheckoutIdempotency | None,
    response_status: int,
    message: str,
) -> None:
    if record is None:
        return

    record.status = CheckoutIdempotency.Status.FAILED
    record.response_status = response_status
    record.error_message = message
    record.save(
        update_fields=(
            "status",
            "response_status",
            "error_message",
            "updated_at",
        )
    )


def _public_decline_message(message: str | None) -> str:
    """Не даёт вернуть клиенту сохранённый сырой текст провайдера."""
    if message is not None and message in PUBLIC_DECLINE_MESSAGES:
        return message
    return DEFAULT_DECLINE_MESSAGE


def _replay_checkout(
    record: CheckoutIdempotency,
    request_hash: str,
) -> CheckoutResult:
    if record.request_hash != request_hash:
        raise IdempotencyConflictError(
            "Ключ идемпотентности уже использован с другим запросом."
        )

    if record.status == CheckoutIdempotency.Status.PROCESSING:
        raise IdempotencyInProgressError(
            "Запрос с этим ключом идемпотентности ещё обрабатывается."
        )

    if record.status == CheckoutIdempotency.Status.FAILED:
        if record.response_status == 402:
            raise PaymentDeclinedError(
                _public_decline_message(record.error_message)
            )
        raise PaymentGatewayError(
            record.error_message or "Платёжный шлюз недоступен."
        )

    payment = record.payment
    if payment is None or not isinstance(record.response, dict):
        raise IdempotencyConflictError(
            "Некорректное состояние ключа идемпотентности."
        )

    return CheckoutResult(
        subscription=payment.subscription,
        payment=payment,
        response=cast(dict[str, Any], record.response),
    )


def checkout(
    user: User,
    command: CheckoutCommand,
    gateway: PaymentGateway | None = None,
) -> CheckoutResult:
    """Проводит оплату и активирует подписку пользователя."""
    payload = command.payload
    idempotency_key = command.idempotency_key
    plan = _resolve_plan(payload.plan_code)
    billing_period = Subscription.BillingPeriod(payload.billing_period)
    amount = _period_price(plan, billing_period)
    request_hash = _request_hash(plan, billing_period, payload)

    record: CheckoutIdempotency | None = None
    if idempotency_key is not None:
        record, created = _claim_idempotency_key(
            user,
            idempotency_key,
            request_hash,
        )
        if not created:
            return _replay_checkout(record, request_hash)

    try:
        gateway = gateway or get_payment_gateway()
        result = gateway.charge(
            PaymentRequest(
                amount=amount,
                currency=plan.currency,
                card_number=payload.card.number,
                card_expiry=payload.card.expiry,
                card_cvc=payload.card.cvc,
                email=payload.email,
            )
        )
    except Exception as error:
        logger.exception("Ошибка платёжного шлюза при списании")
        message = "Платёжный шлюз недоступен."
        _store_failure(record, 503, message)
        raise PaymentGatewayError(message) from error

    if not result.succeeded:
        reason = result.decline_reason or DeclineReason.UNKNOWN
        message = DECLINE_MESSAGES[reason]
        logger.warning(
            "Платёж отклонён: provider=%s reason=%s",
            gateway.provider,
            reason.value,
        )
        _store_failure(record, 402, message)
        raise PaymentDeclinedError(message)

    now = timezone.now()
    with transaction.atomic():
        base_subscription = get_subscription(user)
        subscription = (
            Subscription.objects.select_for_update()
            .select_related("plan")
            .get(pk=base_subscription.pk)
        )
        subscription.plan = plan
        subscription.status = Subscription.Status.ACTIVE
        subscription.billing_period = billing_period
        subscription.started_at = now
        subscription.current_period_end = now + PERIOD_DURATIONS[billing_period]
        subscription.is_auto_renew = True
        subscription.save()

        payment = Payment.objects.create(
            user=user,
            subscription=subscription,
            plan=plan,
            billing_period=billing_period,
            amount=amount,
            currency=plan.currency,
            status=Payment.Status.SUCCEEDED,
            provider=gateway.provider,
            transaction_id=result.transaction_id,
            card_last4=payload.card.number[-4:],
            email=payload.email,
            paid_at=now,
        )

        response = {
            "subscription": serialize_subscription(subscription),
            "payment": serialize_payment(payment),
            "message": f"Тариф {subscription.plan.name} активирован",
        }

        if record is not None:
            record.status = CheckoutIdempotency.Status.SUCCEEDED
            record.payment = payment
            record.response = response
            record.response_status = 200
            record.error_message = ""
            record.save(
                update_fields=(
                    "status",
                    "payment",
                    "response",
                    "response_status",
                    "error_message",
                    "updated_at",
                )
            )

    return CheckoutResult(
        subscription=subscription,
        payment=payment,
        response=response,
    )


def serialize_payment(payment: Payment) -> dict[str, Any]:
    """Сериализует платёж в frontend-контракт.

    Полный номер карты и CVC в ответ не попадают.
    """
    dto = PaymentResponseDTO(
        id=payment.pk,
        status=payment.status,
        amount=payment.amount,
        currency=payment.currency,
        provider=payment.provider,
        transaction_id=payment.transaction_id,
        card_last4=payment.card_last4,
        email=payment.email,
        billing_period=payment.billing_period,
        created_at=payment.created_at,
        paid_at=payment.paid_at,
    )
    return dto.model_dump(mode="json")

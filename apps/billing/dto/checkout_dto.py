import re
from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from pydantic import BaseModel, field_validator

EXPIRY_RE = re.compile(r"^(\d{2})\s*/\s*(\d{2}|\d{4})$")

BILLING_PERIODS = {"monthly", "annual"}
BILLING_PERIOD_ALIASES = {"yearly": "annual"}


def _luhn_is_valid(number: str) -> bool:
    total = 0
    for index, digit in enumerate(reversed(number)):
        value = int(digit)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


class CardDTO(BaseModel):
    """Платёжные реквизиты карты из шага 2 модалки апгрейда."""

    number: str
    expiry: str
    cvc: str

    @field_validator("number", mode="before")
    @classmethod
    def normalize_number(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Номер карты обязателен.")
        number = re.sub(r"[\s-]", "", value)
        if not number.isdigit() or not 13 <= len(number) <= 19:
            raise ValueError("Некорректный номер карты.")
        if not _luhn_is_valid(number):
            raise ValueError("Некорректный номер карты.")
        return number

    @field_validator("expiry", mode="before")
    @classmethod
    def validate_expiry(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Срок действия карты обязателен.")
        match = EXPIRY_RE.match(value.strip())
        if match is None:
            raise ValueError("Срок действия в формате ММ/ГГ.")
        month = int(match.group(1))
        year_text = match.group(2)
        year = int(year_text) if len(year_text) == 4 else 2000 + int(year_text)
        if not 1 <= month <= 12:
            raise ValueError("Некорректный месяц срока действия.")
        today = date.today()
        if (year, month) < (today.year, today.month):
            raise ValueError("Срок действия карты истёк.")
        return f"{month:02d}/{year_text}"

    @field_validator("cvc", mode="before")
    @classmethod
    def validate_cvc(cls, value: object) -> str:
        if not isinstance(value, str) or not value.isdigit():
            raise ValueError("CVC должен содержать 3 или 4 цифры.")
        if not 3 <= len(value) <= 4:
            raise ValueError("CVC должен содержать 3 или 4 цифры.")
        return value


class CheckoutRequestDTO(BaseModel):
    """Тело POST /billing/checkout/."""

    plan_code: str
    billing_period: str
    card: CardDTO
    email: str

    @field_validator("plan_code")
    @classmethod
    def validate_plan_code(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Тариф обязателен.")
        return value

    @field_validator("billing_period", mode="before")
    @classmethod
    def validate_billing_period(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Период оплаты обязателен.")
        normalized = value.strip().lower()
        normalized = BILLING_PERIOD_ALIASES.get(normalized, normalized)
        if normalized not in BILLING_PERIODS:
            raise ValueError("Допустимые периоды: monthly, annual.")
        return normalized

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip()
        try:
            validate_email(value)
        except DjangoValidationError as error:
            raise ValueError("Некорректный email.") from error
        return value


@dataclass(frozen=True)
class CheckoutCommand:
    """Проверенные входные данные запроса на оплату."""

    payload: CheckoutRequestDTO
    idempotency_key: str | None

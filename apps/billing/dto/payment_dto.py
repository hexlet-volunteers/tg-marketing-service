from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class PaymentResponseDTO(BaseModel):
    """Платёж в ответе ``POST /billing/checkout/``.

    Содержит только безопасные реквизиты карты (последние четыре цифры).
    """

    id: int
    status: str
    amount: Decimal
    currency: str
    provider: str
    transaction_id: str
    card_last4: str
    email: str
    billing_period: str
    created_at: datetime
    paid_at: datetime | None

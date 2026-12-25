import pytest
from pydantic import BaseModel, ValidationError
from pydantic_core import InitErrorDetails, PydanticCustomError

from config.utils import pydantic_field_errors


class Card(BaseModel):
    number: int


class CheckoutPayload(BaseModel):
    card: Card


def test_pydantic_field_errors_joins_nested_location() -> None:
    with pytest.raises(ValidationError) as raised:
        CheckoutPayload.model_validate({"card": {"number": "not-a-number"}})

    errors = pydantic_field_errors(raised.value)

    assert list(errors) == ["card.number"]
    assert len(errors["card.number"]) == 1


def test_pydantic_field_errors_uses_body_for_empty_location() -> None:
    with pytest.raises(ValidationError) as raised:
        CheckoutPayload.model_validate(None)

    errors = pydantic_field_errors(raised.value)

    assert list(errors) == ["body"]
    assert len(errors["body"]) == 1


def test_pydantic_field_errors_collects_multiple_messages() -> None:
    error = ValidationError.from_exception_data(
        "CheckoutPayload",
        [
            InitErrorDetails(
                type=PydanticCustomError("value_error", "first"),
                loc=("card", "number"),
                input="1234",
            ),
            InitErrorDetails(
                type=PydanticCustomError("value_error", "second"),
                loc=("card", "number"),
                input="1234",
            ),
        ],
    )

    errors = pydantic_field_errors(error)

    assert errors == {"card.number": ["first", "second"]}

from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic import ValidationError


def env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "y", "on"}


def env_list(name: str) -> list[str]:
    """Read a comma-separated env variable, dropping empty items."""
    value = os.getenv(name, "")
    return [item.strip() for item in value.split(",") if item.strip()]


def pydantic_field_errors(
    error: ValidationError,
) -> dict[str, list[str]]:
    """Convert Pydantic validation errors to ``{field: [messages]}``."""
    errors: dict[str, list[str]] = {}
    for item in error.errors():
        field = ".".join(str(part) for part in item["loc"]) or "body"
        errors.setdefault(field, []).append(str(item["msg"]))
    return errors

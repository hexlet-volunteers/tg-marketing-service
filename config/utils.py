import os


def env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "y", "on"}


def env_list(name: str) -> list[str]:
    """Read a comma-separated env variable, dropping empty items."""
    value = os.getenv(name, "")
    return [item.strip() for item in value.split(",") if item.strip()]

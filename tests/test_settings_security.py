"""Production hardening settings (issue #405).

The settings module is reloaded with a patched ``dotenv`` loader so each
test controls the environment deterministically. This mirrors the approach
already used in ``tests/test_settings_celery_broker_env.py``.
"""

import importlib
import os

import pytest
from django.core.exceptions import ImproperlyConfigured

SETTINGS_ENV_KEYS = ("PROD", "DEBUG", "SECRET_KEY", "ALLOWED_HOSTS")
PROD_DOMAIN = "hexlet-price-tracker-8znh.onrender.com"
TEST_SECRET_KEY = "test-secret-key-" + "x" * 52


@pytest.fixture
def reload_settings(monkeypatch: pytest.MonkeyPatch):
    import dotenv

    import config.settings as settings_module

    original_env = {key: os.environ.get(key) for key in SETTINGS_ENV_KEYS}
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: None)

    def _reload(**env: str):
        for key in SETTINGS_ENV_KEYS:
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        return importlib.reload(settings_module)

    yield _reload

    for key, value in original_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    importlib.reload(settings_module)


def test_missing_secret_key_fails_at_startup(reload_settings):
    with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
        reload_settings(PROD="t", SECRET_KEY="")


def test_blank_secret_key_fails_at_startup(reload_settings):
    with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
        reload_settings(PROD="t", SECRET_KEY="   ")


def test_prod_security_settings(reload_settings):
    settings = reload_settings(
        PROD="t",
        SECRET_KEY=TEST_SECRET_KEY,
        ALLOWED_HOSTS=f" {PROD_DOMAIN}, example.com ,, ",
    )

    assert settings.ALLOWED_HOSTS == [PROD_DOMAIN, "example.com"]
    assert settings.CSRF_TRUSTED_ORIGINS == [
        f"https://{PROD_DOMAIN}",
        "https://example.com",
    ]

    assert settings.SESSION_COOKIE_SECURE is True
    assert settings.CSRF_COOKIE_SECURE is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.CSRF_COOKIE_SAMESITE == "Lax"
    # Inertia/axios reads XSRF-TOKEN from JavaScript.
    assert settings.CSRF_COOKIE_HTTPONLY is False

    assert settings.SECURE_SSL_REDIRECT is True
    assert settings.SECURE_PROXY_SSL_HEADER == (
        "HTTP_X_FORWARDED_PROTO",
        "https",
    )
    assert settings.SECURE_HSTS_SECONDS == 3600
    assert settings.SECURE_HSTS_INCLUDE_SUBDOMAINS is True
    assert settings.SECURE_HSTS_PRELOAD is True


def test_prod_allowed_hosts_falls_back_when_env_is_empty(reload_settings):
    settings = reload_settings(
        PROD="t",
        SECRET_KEY=TEST_SECRET_KEY,
        ALLOWED_HOSTS="",
    )

    assert settings.ALLOWED_HOSTS == [PROD_DOMAIN]
    assert settings.CSRF_TRUSTED_ORIGINS == [f"https://{PROD_DOMAIN}"]


def test_dev_keeps_plain_http_and_insecure_cookies(reload_settings):
    settings = reload_settings(
        PROD="f",
        SECRET_KEY=TEST_SECRET_KEY,
        ALLOWED_HOSTS="prod.example.com",
    )

    assert settings.ALLOWED_HOSTS == ["127.0.0.1", "localhost"]
    assert settings.CSRF_TRUSTED_ORIGINS == []
    assert settings.SESSION_COOKIE_SECURE is False
    assert settings.CSRF_COOKIE_SECURE is False
    assert settings.SECURE_SSL_REDIRECT is False
    assert settings.SECURE_HSTS_SECONDS == 0
    assert settings.SECURE_HSTS_INCLUDE_SUBDOMAINS is False
    assert settings.SECURE_HSTS_PRELOAD is False
    assert settings.SECURE_PROXY_SSL_HEADER is None

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from apps.parser.models import TelegramChannel

SHARED_PROPS = ("auth", "role", "is_admin", "csrfToken", "flash")


@pytest.mark.django_db
def test_landing_inertia_contract():
    # гость запрашивает главную как Inertia-клиент
    response = Client().get("/", HTTP_X_INERTIA="true")

    assert response.status_code == 200  # страница доступна гостю
    assert response["X-Inertia"] == "true"  # ответ именно Inertia-JSON

    # конверт {component, props, url}
    page = response.json()
    assert page["component"] == "Landing"  # имя из config/views.py:84
    assert page["url"] == "/"

    props = page["props"]
    for key in SHARED_PROPS:
        assert key in props  # общие props на месте
    assert props["auth"] is None  # гость не авторизован
    # экранные ключи props (критерий приёмки: >=4 экранов)
    for key in ("components", "stats", "tariffs"):
        assert key in props


@pytest.mark.django_db
def test_dashboard_guest_redirects_to_home():
    response = Client().get("/dashboard/", HTTP_X_INERTIA="true")
    assert response.status_code == 302  # гостя не пускают
    assert response["Location"] == "/"  # редирект на главную


@pytest.mark.django_db
def test_dashboard_authenticated_contract():
    user = get_user_model().objects.create_user(
        username="tester", email="tester@example.com", password="Str0ngPass!23"
    )
    client = Client()
    client.force_login(user)  # логин без пароля/формы
    response = client.get("/dashboard/", HTTP_X_INERTIA="true")

    assert response.status_code == 200
    page = response.json()
    assert page["component"] == "Dashboard"
    props = page["props"]
    for key in SHARED_PROPS:
        assert key in props
    assert props["auth"] is not None  # авторизованный отличается от гостя
    # экранные ключи props: DTO + FE-структура
    for key in (
        "stats",
        "channels",
        "ai_insights",
        "collections",
        "quick_actions",
        "channel",
        "kpis",
        "growthData",
        "posts",
    ):
        assert key in props


@pytest.mark.django_db
def test_channel_analytics_contract():
    # изоляция: не зависим от данных, оставленных другими тестами
    TelegramChannel.objects.all().delete()

    response = Client().get("/parser/list", HTTP_X_INERTIA="true")
    assert response.status_code == 200
    page = response.json()
    assert page["component"] == "ChannelAnalytics"
    assert isinstance(page["props"]["channels"], list)
    assert page["props"]["channels"] == []  # пустое состояние после очистки
    for key in SHARED_PROPS:
        assert key in page["props"]


@pytest.mark.django_db
def test_not_found_contract():
    response = Client().get("/no-such-page/", HTTP_X_INERTIA="true")
    assert response.status_code == 404
    page = response.json()
    assert page["component"] == "NotFound"
    for key in SHARED_PROPS:
        assert key in page["props"]
    assert set(page["props"]) == set(SHARED_PROPS)  # у 404 только общие props

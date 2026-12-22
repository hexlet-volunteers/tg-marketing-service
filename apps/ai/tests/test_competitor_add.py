import pytest
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse

from apps.parser.models import (
    ChannelModerator,
    CompetitorEntry,
    CompetitorSet,
    TelegramChannel,
)
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def author() -> User:
    return User.objects.create_user(
        username="author",
        email="author@example.com",
    )


@pytest.fixture
def outsider() -> User:
    return User.objects.create_user(
        username="outsider",
        email="outsider@example.com",
    )


@pytest.fixture
def source_channel(author: User) -> TelegramChannel:
    channel = TelegramChannel.objects.create(
        channel_id=320001,
        title="Author channel",
    )
    ChannelModerator.objects.create(user=author, channel=channel, is_owner=True)
    return channel


@pytest.fixture
def competitor() -> TelegramChannel:
    return TelegramChannel.objects.create(
        channel_id=320002,
        title="Competitor channel",
        username="competitor",
    )


def add_url() -> str:
    return reverse("author_competitors:add")


def payload(source: TelegramChannel, target: TelegramChannel) -> dict[str, int]:
    return {"channel_id": source.pk, "competitor_id": target.pk}


def test_add_existing_channel(
    client, author, source_channel, competitor
) -> None:
    client.force_login(author)

    response = client.post(add_url(), payload(source_channel, competitor))

    assert response.status_code == 201
    competitor_set = CompetitorSet.objects.get(
        owner=author, source_channel=source_channel
    )
    entry = competitor_set.entries.get(channel=competitor)
    assert response.json() == {
        "status": "added",
        "entry_id": entry.pk,
        "set_id": competitor_set.pk,
        "competitor_id": competitor.pk,
    }
    assert entry.is_primary is False
    assert competitor_set.entries.get(channel=source_channel).is_primary
    assert competitor_set.entries.count() == 2


def test_add_accepts_json(client, author, source_channel, competitor) -> None:
    client.force_login(author)

    response = client.post(
        add_url(),
        payload(source_channel, competitor),
        content_type="application/json",
    )

    assert response.status_code == 201


def test_add_same_channel_is_idempotent(
    client, author, source_channel, competitor
) -> None:
    client.force_login(author)
    data = payload(source_channel, competitor)

    first = client.post(add_url(), data)
    second = client.post(add_url(), data)

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json() == second.json()
    assert CompetitorSet.objects.filter(owner=author).count() == 1
    assert CompetitorEntry.objects.filter(channel=competitor).count() == 1


def test_add_multiple_competitors_reuses_set(
    client, author, source_channel, competitor
) -> None:
    another = TelegramChannel.objects.create(
        channel_id=320003, title="Another competitor"
    )
    client.force_login(author)

    first = client.post(add_url(), payload(source_channel, competitor))
    second = client.post(add_url(), payload(source_channel, another))

    assert first.status_code == second.status_code == 201
    assert first.json()["set_id"] == second.json()["set_id"]
    assert CompetitorSet.objects.get(owner=author).entries.count() == 3


def test_sets_are_isolated_by_source_channel(
    client, author, source_channel, competitor
) -> None:
    second_source = TelegramChannel.objects.create(
        channel_id=320003, title="Another author channel"
    )
    ChannelModerator.objects.create(user=author, channel=second_source)
    client.force_login(author)

    first = client.post(add_url(), payload(source_channel, competitor))
    second = client.post(add_url(), payload(second_source, competitor))

    assert first.status_code == second.status_code == 201
    assert first.json()["set_id"] != second.json()["set_id"]
    assert CompetitorSet.objects.filter(owner=author).count() == 2


def test_sets_are_isolated_by_user(
    client, author, outsider, source_channel, competitor
) -> None:
    ChannelModerator.objects.create(
        user=outsider, channel=source_channel, is_owner=False
    )
    client.force_login(author)
    first = client.post(add_url(), payload(source_channel, competitor))

    client.force_login(outsider)
    second = client.post(add_url(), payload(source_channel, competitor))

    assert first.status_code == second.status_code == 201
    assert first.json()["set_id"] != second.json()["set_id"]
    assert CompetitorSet.objects.get(pk=first.json()["set_id"]).owner == author
    second_set = CompetitorSet.objects.get(pk=second.json()["set_id"])
    assert second_set.owner == outsider


def test_add_cannot_modify_unassigned_source_channel(
    client, outsider, source_channel, competitor
) -> None:
    other_source = TelegramChannel.objects.create(
        channel_id=320003, title="Outsider channel"
    )
    ChannelModerator.objects.create(user=outsider, channel=other_source)
    client.force_login(outsider)

    response = client.post(add_url(), payload(source_channel, competitor))

    assert response.status_code == 404
    assert not CompetitorSet.objects.exists()


def test_add_denies_user_without_channel(
    client, outsider, source_channel, competitor
) -> None:
    client.force_login(outsider)

    response = client.post(add_url(), payload(source_channel, competitor))

    assert response.status_code == 404
    assert not CompetitorSet.objects.exists()


def test_add_rejects_unpublished_channel(
    client, author, source_channel, competitor
) -> None:
    competitor.is_public = False
    competitor.save(update_fields=["is_public"])
    client.force_login(author)

    response = client.post(add_url(), payload(source_channel, competitor))

    assert response.status_code == 404
    assert not CompetitorSet.objects.exists()


def test_add_rejects_unknown_channel_id(
    client, author, source_channel, competitor
) -> None:
    client.force_login(author)

    response = client.post(
        add_url(), {"channel_id": source_channel.pk, "competitor_id": 999999}
    )

    assert response.status_code == 404
    assert not CompetitorSet.objects.exists()


def test_add_rejects_source_as_competitor(
    client, author, source_channel
) -> None:
    client.force_login(author)

    response = client.post(add_url(), payload(source_channel, source_channel))

    assert response.status_code == 400
    assert not CompetitorSet.objects.exists()


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"channel_id": "no", "competitor_id": 1},
        {"channel_id": 1, "competitor_id": -1},
        {"channel_id": 1, "competitor_id": 2**63},
    ],
)
def test_add_rejects_invalid_fields(client, author, data) -> None:
    client.force_login(author)

    response = client.post(add_url(), data)

    assert response.status_code == 400
    assert "errors" in response.json()
    assert not CompetitorSet.objects.exists()


@pytest.mark.parametrize("body", ["{", "[]"])
def test_add_rejects_invalid_json(client, author, body) -> None:
    client.force_login(author)

    response = client.post(add_url(), body, content_type="application/json")

    assert response.status_code == 400
    assert not CompetitorSet.objects.exists()


def test_add_requires_authentication(
    client, source_channel, competitor
) -> None:
    response = client.post(add_url(), payload(source_channel, competitor))

    assert response.status_code == 302
    assert response.url == reverse("users:login")
    assert not CompetitorSet.objects.exists()


def test_add_requires_csrf(author, source_channel, competitor) -> None:
    client = Client(enforce_csrf_checks=True)
    client.force_login(author)

    response = client.post(add_url(), payload(source_channel, competitor))

    assert response.status_code == 403
    assert not CompetitorSet.objects.exists()


def test_add_rejects_get(client, author) -> None:
    client.force_login(author)

    response = client.get(add_url())

    assert response.status_code == 405
    assert not CompetitorSet.objects.exists()


def test_unique_set_per_user_and_source(author, source_channel) -> None:
    CompetitorSet.objects.create(
        owner=author, source_channel=source_channel, name="First"
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        CompetitorSet.objects.create(
            owner=author, source_channel=source_channel, name="Second"
        )


def test_standalone_sets_remain_unchanged(
    client, author, source_channel, competitor
) -> None:
    standalone = CompetitorSet.objects.create(owner=author, name="Standalone")
    client.force_login(author)

    response = client.post(add_url(), payload(source_channel, competitor))

    assert response.status_code == 201
    assert response.json()["set_id"] != standalone.pk
    assert not standalone.entries.exists()
    assert CompetitorSet.objects.filter(owner=author).count() == 2


def test_deleting_source_channel_removes_its_set(
    client, author, source_channel, competitor
) -> None:
    client.force_login(author)
    response = client.post(add_url(), payload(source_channel, competitor))
    set_id = response.json()["set_id"]

    source_channel.delete()

    assert not CompetitorSet.objects.filter(pk=set_id).exists()
    assert not CompetitorEntry.objects.filter(set_id=set_id).exists()
    assert TelegramChannel.objects.filter(pk=competitor.pk).exists()

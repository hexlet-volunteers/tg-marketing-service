import pytest
from django.test import Client
from django.urls import reverse

from apps.parser.models import (
    ChannelModerator,
    ChannelStats,
    CompetitorEntry,
    TelegramChannel,
)
from apps.parser.services.competitors import add_existing_competitor
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def entry() -> CompetitorEntry:
    author = User.objects.create_user(
        username="owner", email="owner@example.com"
    )
    source = TelegramChannel.objects.create(channel_id=330001, title="Author")
    ChannelModerator.objects.create(user=author, channel=source, is_owner=True)
    target = TelegramChannel.objects.create(channel_id=330002, title="News")
    result, _ = add_existing_competitor(author, source, target)
    return result


@pytest.fixture
def payload(entry):
    return {
        "channel_id": entry.set.source_channel_id,
        "competitor_id": entry.channel_id,
    }


@pytest.fixture
def url():
    return reverse("author_competitors:remove")


def test_remove_only_detaches_from_selected_set(client, entry, payload, url):
    author = entry.set.owner
    client.force_login(author)
    stats = ChannelStats.objects.create(
        channel=entry.channel, participants_count=42
    )
    other = TelegramChannel.objects.create(channel_id=330003, title="Other")
    ChannelModerator.objects.create(user=author, channel=other)
    other_entry, _ = add_existing_competitor(author, other, entry.channel)

    response = client.post(url, payload, content_type="application/json")

    assert response.status_code == 200
    assert response.json() == {
        "status": "removed",
        "competitor_id": entry.channel_id,
    }
    assert not CompetitorEntry.objects.filter(pk=entry.pk).exists()
    assert entry.set.entries.get().is_primary
    assert CompetitorEntry.objects.filter(pk=other_entry.pk).exists()
    assert TelegramChannel.objects.filter(pk=entry.channel_id).exists()
    assert ChannelStats.objects.filter(pk=stats.pk).exists()
    assert client.post(url, payload).status_code == 404


def test_moderator_can_only_remove_from_own_set(client, entry, payload, url):
    moderator = User.objects.create_user(
        username="moderator", email="moderator@example.com"
    )
    source = entry.set.source_channel
    ChannelModerator.objects.create(user=moderator, channel=source)
    client.force_login(moderator)

    assert client.post(url, payload).status_code == 404
    own, _ = add_existing_competitor(moderator, source, entry.channel)
    assert client.post(url, payload).status_code == 200
    assert not CompetitorEntry.objects.filter(pk=own.pk).exists()
    assert CompetitorEntry.objects.filter(pk=entry.pk).exists()


def test_remove_after_access_revoked(client, entry, payload, url):
    author = entry.set.owner
    client.force_login(author)
    author.moderated_channels.all().delete()

    assert client.post(url, payload).status_code == 404
    assert CompetitorEntry.objects.filter(pk=entry.pk).exists()


def test_remove_protects_primary_channel(client, entry, payload, url):
    client.force_login(entry.set.owner)
    payload["competitor_id"] = payload["channel_id"]

    assert client.post(url, payload).status_code == 404
    assert entry.set.entries.filter(is_primary=True).exists()


def test_remove_requires_both_ids(client, entry, url):
    client.force_login(entry.set.owner)

    response = client.post(url, {"competitor_id": entry.channel_id})

    assert response.status_code == 400
    assert "channel_id" in response.json()["errors"]
    assert CompetitorEntry.objects.filter(pk=entry.pk).exists()


def test_remove_requires_login(client, entry, payload, url):
    response = client.post(url, payload)

    assert response.status_code == 302
    assert response.url == reverse("users:login")
    assert CompetitorEntry.objects.filter(pk=entry.pk).exists()


def test_remove_requires_post_and_csrf(entry, payload, url):
    client = Client(enforce_csrf_checks=True)
    client.force_login(entry.set.owner)

    assert client.get(url, payload).status_code == 405
    assert client.post(url, payload).status_code == 403
    assert CompetitorEntry.objects.filter(pk=entry.pk).exists()

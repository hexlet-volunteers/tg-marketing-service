from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse

from apps.admin.moderation.models import ModerationRequest
from apps.admin.moderation.services.moderation import (
    ModerationError,
    ModerationService,
)
from apps.ai.services.competitor_requests import submit_competitor
from apps.parser.models import (
    ChannelModerator,
    ChannelStats,
    CompetitorEntry,
    CompetitorSet,
    TelegramChannel,
)
from apps.parser.tasks import parse_competitor
from apps.parser.types import normalize_channel_data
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


@pytest.fixture
def parser_queue(settings):
    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "competitor-tests",
        }
    }
    settings.PARSER_COOLDOWN_HOURS = 24
    settings.PARSER_RATE_LIMIT = "5/hour"
    settings.PARSER_MAX_PENDING_REQUESTS = 10
    cache.clear()
    with patch.object(parse_competitor, "delay") as delay:
        yield delay
    cache.clear()


def submit_username(client, source, username="@New_Channel"):
    return client.post(
        add_url(),
        {"channel_id": source.pk, "channel_identifier": username},
        content_type="application/json",
    )


def test_new_competitor_requires_parse_and_approval(
    client,
    author,
    source_channel,
    outsider,
    parser_queue,
    django_capture_on_commit_callbacks,
) -> None:
    client.force_login(author)
    with django_capture_on_commit_callbacks(execute=True):
        response = submit_username(client, source_channel)
        parser_queue.assert_not_called()

    submission = ModerationRequest.objects.get(submitted_by=author)
    assert response.status_code == 202
    assert response.json() == {"status": "pending", "request_id": submission.pk}
    assert submission.channel_identifier == "new_channel"
    assert submission.competitor_source == source_channel
    assert submission.channel_by is None
    parser_queue.assert_called_once_with(submission.pk)
    assert not CompetitorEntry.objects.exists()
    with pytest.raises(ModerationError):
        ModerationService.approve(
            submission.pk, outsider, category="Новости", is_verified=False
        )

    # BaseParser сохраняет канал при загрузке метаданных из Telegram.
    parsed = TelegramChannel.objects.create(
        channel_id=320004, title="News", username="new_channel", is_public=False
    )
    data = normalize_channel_data(
        {
            "channel_id": parsed.channel_id,
            "title": parsed.title,
            "username": parsed.username,
            "participants_count": 123,
        }
    )
    with patch(
        "apps.parser.tasks._fetch_competitor", return_value=data
    ) as fetch:
        parse_competitor.run(submission.pk)
        parse_competitor.run(submission.pk)
        fetch.assert_awaited_once_with("new_channel")

    submission.refresh_from_db()
    assert submission.status == "pending"
    assert submission.channel_by == parsed
    assert not submission.channel_by.is_public
    assert parsed.channelstats_set.get().participants_count == 123
    assert not CompetitorEntry.objects.exists()

    ModerationService.approve(
        submission.pk, outsider, category="Новости", is_verified=False
    )
    parsed.refresh_from_db()
    assert parsed.is_public
    entry = CompetitorEntry.objects.get(channel=parsed)
    assert not entry.is_primary
    assert entry.set.owner == author
    assert entry.set.source_channel == source_channel


def test_repeated_submission_reuses_pending_request(
    client,
    author,
    source_channel,
    parser_queue,
    django_capture_on_commit_callbacks,
) -> None:
    client.force_login(author)
    with django_capture_on_commit_callbacks(execute=True):
        first = submit_username(client, source_channel)
        second = submit_username(
            client, source_channel, "https://t.me/new_channel"
        )

    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert ModerationRequest.objects.count() == 1
    parser_queue.assert_called_once_with(first.json()["request_id"])


def test_public_username_attaches_without_parsing(
    client, author, source_channel, competitor, parser_queue
) -> None:
    client.force_login(author)
    response = submit_username(client, source_channel, "@COMPETITOR")

    assert response.status_code == 201
    assert response.json()["competitor_id"] == competitor.pk
    assert not ModerationRequest.objects.exists()
    parser_queue.assert_not_called()


@pytest.mark.parametrize("outcome", ["reject", "revoke"])
def test_cached_private_channel_still_requires_approval_and_access(
    client,
    author,
    source_channel,
    competitor,
    outsider,
    parser_queue,
    django_capture_on_commit_callbacks,
    outcome,
) -> None:
    competitor.is_public = False
    competitor.save(update_fields=["is_public"])
    ChannelStats.objects.create(channel=competitor, participants_count=10)
    client.force_login(author)
    with django_capture_on_commit_callbacks(execute=True):
        response = submit_username(client, source_channel, "t.me/competitor")

    assert response.status_code == 202
    submission = ModerationRequest.objects.get(channel_by=competitor)
    assert submission.status == "pending"
    parser_queue.assert_not_called()
    assert not CompetitorEntry.objects.exists()

    if outcome == "reject":
        ModerationService.reject(submission.pk, outsider, reason="Отказ")
    else:
        author.moderated_channels.all().delete()
        ModerationService.approve(
            submission.pk, outsider, category="Новости", is_verified=False
        )
    assert not CompetitorEntry.objects.exists()


def test_unknown_competitor_for_foreign_source_is_denied(
    client, outsider, source_channel, parser_queue
) -> None:
    client.force_login(outsider)
    response = submit_username(client, source_channel)

    assert response.status_code == 404
    assert not ModerationRequest.objects.exists()
    parser_queue.assert_not_called()


@pytest.mark.parametrize(
    "extra",
    [
        {"channel_identifier": "https://example.com/news"},
        {"channel_identifier": "@example", "competitor_id": 1},
    ],
)
def test_invalid_competitor_identifier(client, author, source_channel, extra):
    client.force_login(author)
    response = client.post(
        add_url(), {"channel_id": source_channel.pk, **extra}
    )

    assert response.status_code == 400
    assert not ModerationRequest.objects.exists()


@pytest.mark.parametrize("limit", ["rate", "pending"])
def test_pending_competitor_respects_parser_limits(
    client, author, source_channel, parser_queue, settings, limit
) -> None:
    client.force_login(author)
    if limit == "rate":
        settings.PARSER_RATE_LIMIT = "1/hour"
    else:
        settings.PARSER_MAX_PENDING_REQUESTS = 1

    first = submit_username(client, source_channel)
    second = submit_username(client, source_channel, "@another_channel")

    assert first.status_code == 202
    assert second.status_code == 429
    assert ModerationRequest.objects.count() == 1


def test_deleted_source_closes_queued_request(
    client, author, source_channel, parser_queue
) -> None:
    client.force_login(author)
    response = submit_username(client, source_channel)
    request_id = response.json()["request_id"]
    source_channel.delete()

    with patch("apps.parser.tasks._fetch_competitor") as fetch:
        parse_competitor.run(request_id)
        fetch.assert_not_called()

    submission = ModerationRequest.objects.get(pk=request_id)
    assert submission.status == "rejected"
    assert submission.resolved_at is not None
    assert not CompetitorEntry.objects.exists()


def test_failed_parse_does_not_leave_pending_request(
    client, author, source_channel, parser_queue
) -> None:
    client.force_login(author)
    response = submit_username(client, source_channel)
    request_id = response.json()["request_id"]
    with patch("apps.parser.tasks._fetch_competitor", side_effect=ValueError):
        with pytest.raises(ValueError):
            parse_competitor.run(request_id)

    assert ModerationRequest.objects.get(pk=request_id).status == "rejected"
    assert not CompetitorEntry.objects.exists()


def test_broker_failure_allows_resubmission(
    client,
    author,
    source_channel,
    parser_queue,
    django_capture_on_commit_callbacks,
) -> None:
    # Выполняем on_commit после выхода из atomic, пока view ещё может
    # перехватить ошибку очереди и вернуть 503.
    def submit_with_commit(*args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return submit_competitor(*args, **kwargs)

    client.force_login(author)
    parser_queue.side_effect = ConnectionError
    with patch(
        "apps.ai.competitor_views.submit_competitor", submit_with_commit
    ):
        response = submit_username(client, source_channel)

    assert response.status_code == 503
    failed = ModerationRequest.objects.get(submitted_by=author)
    assert failed.status == "rejected"
    assert not CompetitorEntry.objects.exists()
    parser_queue.assert_called_once_with(failed.pk)

    parser_queue.reset_mock()
    parser_queue.side_effect = None
    with django_capture_on_commit_callbacks(execute=True):
        retry = submit_username(client, source_channel)

    assert retry.status_code == 202
    pending = ModerationRequest.objects.get(status="pending")
    assert pending.pk != failed.pk
    parser_queue.assert_called_once_with(pending.pk)

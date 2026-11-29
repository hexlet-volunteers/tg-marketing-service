import pytest
from django.db import IntegrityError, transaction

from apps.parser.models import (
    ChannelStats,
    CompetitorEntry,
    CompetitorSet,
    TelegramChannel,
)
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner():
    return User.objects.create_user(
        username="competitor_owner",
        email="competitor_owner@example.com",
        role="user",
    )


@pytest.fixture
def channel():
    return TelegramChannel.objects.create(
        channel_id=1001,
        username="competitor_channel",
        title="Канал конкурента",
    )


def test_create_competitor_set(owner):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )

    competitor_set.refresh_from_db()

    assert competitor_set.owner == owner
    assert competitor_set.name == "Конкуренты"
    assert competitor_set.created_at is not None


def test_create_competitor_entry(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
    )
    other_channel = TelegramChannel.objects.create(
        channel_id=1002,
        title="Другой канал",
    )
    other_entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=other_channel,
    )

    entry.refresh_from_db()

    assert entry.set == competitor_set
    assert entry.channel == channel
    assert entry.added_at is not None
    assert set(competitor_set.entries.all()) == {entry, other_entry}


def test_duplicate_channel_in_set(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        CompetitorEntry.objects.create(
            set=competitor_set,
            channel=channel,
        )

    assert competitor_set.entries.count() == 1


def test_same_channel_in_different_sets(owner, channel):
    first_set = CompetitorSet.objects.create(
        owner=owner,
        name="Первый набор",
    )
    second_set = CompetitorSet.objects.create(
        owner=owner,
        name="Второй набор",
    )

    CompetitorEntry.objects.create(set=first_set, channel=channel)
    CompetitorEntry.objects.create(set=second_set, channel=channel)

    assert CompetitorEntry.objects.filter(channel=channel).count() == 2


def test_delete_set_cascades_entries(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
    )
    stats = ChannelStats.objects.create(
        channel=channel,
        participants_count=100,
    )
    entry_pk = entry.pk

    competitor_set.delete()

    assert not CompetitorEntry.objects.filter(pk=entry_pk).exists()
    assert TelegramChannel.objects.filter(pk=channel.pk).exists()
    assert ChannelStats.objects.filter(pk=stats.pk).exists()
    assert User.objects.filter(pk=owner.pk).exists()


def test_delete_channel_cascades_entries(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
    )
    entry_pk = entry.pk

    channel.delete()

    assert not CompetitorEntry.objects.filter(pk=entry_pk).exists()
    assert CompetitorSet.objects.filter(pk=competitor_set.pk).exists()


def test_is_primary_defaults_to_false(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
    )

    entry.refresh_from_db()

    assert entry.is_primary is False


def test_create_primary_entry(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
        is_primary=True,
    )

    entry.refresh_from_db()

    assert entry.is_primary is True


def test_update_is_primary(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
    )

    entry.is_primary = True
    entry.save(update_fields=["is_primary"])
    entry.refresh_from_db()

    assert entry.is_primary is True


def test_user_competitor_sets(owner):
    first_set = CompetitorSet.objects.create(
        owner=owner,
        name="Первый набор",
    )
    second_set = CompetitorSet.objects.create(
        owner=owner,
        name="Второй набор",
    )

    assert set(owner.competitor_sets.all()) == {
        first_set,
        second_set,
    }


def test_user_competitor_sets_are_isolated(owner):
    other_user = User.objects.create_user(
        username="other_owner",
        email="other_owner@example.com",
        role="user",
    )
    own_set = CompetitorSet.objects.create(
        owner=owner,
        name="Мой набор",
    )
    other_set = CompetitorSet.objects.create(
        owner=other_user,
        name="Чужой набор",
    )

    assert list(owner.competitor_sets.all()) == [own_set]
    assert list(other_user.competitor_sets.all()) == [other_set]


def test_user_without_competitor_sets(owner):
    assert not owner.competitor_sets.exists()


def test_delete_owner_cascades_competitor_sets(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
    )

    set_pk = competitor_set.pk
    entry_pk = entry.pk

    owner.delete()

    assert not CompetitorSet.objects.filter(pk=set_pk).exists()
    assert not CompetitorEntry.objects.filter(pk=entry_pk).exists()
    assert TelegramChannel.objects.filter(pk=channel.pk).exists()

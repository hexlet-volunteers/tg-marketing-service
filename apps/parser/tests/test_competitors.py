from datetime import timedelta

import pytest
from django.contrib import admin
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.parser.models import (
    ChannelStats,
    CompetitorEntry,
    CompetitorSet,
    TelegramChannel,
)
from apps.parser.services.competitors import get_competitor_channels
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


def test_get_competitor_channels(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    other_channel = TelegramChannel.objects.create(
        channel_id=1002,
        title="Другой канал",
    )
    CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
        is_primary=True,
    )
    CompetitorEntry.objects.create(
        set=competitor_set,
        channel=other_channel,
    )

    result = get_competitor_channels(competitor_set)

    assert len(result) == 2
    assert {item.channel: item.is_primary for item in result} == {
        channel: True,
        other_channel: False,
    }


def test_get_latest_channel_stats(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    other_channel = TelegramChannel.objects.create(
        channel_id=1002,
        title="Другой канал",
    )
    for item in (channel, other_channel):
        CompetitorEntry.objects.create(set=competitor_set, channel=item)

    now = timezone.now()
    expected = {}
    for item in (channel, other_channel):
        first = ChannelStats.objects.create(
            channel=item,
            participants_count=100,
        )
        latest = ChannelStats.objects.create(
            channel=item,
            participants_count=200,
            daily_growth=10,
        )
        older = ChannelStats.objects.create(
            channel=item,
            participants_count=50,
        )
        ChannelStats.objects.filter(pk__in=[first.pk, latest.pk]).update(
            parsed_at=now,
        )
        ChannelStats.objects.filter(pk=older.pk).update(
            parsed_at=now - timedelta(days=1),
        )
        latest.refresh_from_db()
        expected[item] = latest

    result = get_competitor_channels(competitor_set)

    assert {item.channel: item.latest_stats for item in result} == expected
    for item in result:
        assert item.latest_stats.participants_count == 200
        assert item.latest_stats.daily_growth == 10
        assert item.latest_stats.parsed_at == now


def test_channel_without_stats(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    CompetitorEntry.objects.create(set=competitor_set, channel=channel)

    result = get_competitor_channels(competitor_set)

    assert len(result) == 1
    assert result[0].channel == channel
    assert result[0].latest_stats is None


def test_empty_competitor_set(owner):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Пустой набор",
    )

    assert get_competitor_channels(competitor_set) == []


def test_helper_set_isolation(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Мой набор",
    )
    other_set = CompetitorSet.objects.create(
        owner=owner,
        name="Другой набор",
    )
    other_channel = TelegramChannel.objects.create(
        channel_id=1002,
        title="Другой канал",
    )
    CompetitorEntry.objects.create(set=competitor_set, channel=channel)
    CompetitorEntry.objects.create(set=other_set, channel=other_channel)
    ChannelStats.objects.create(channel=other_channel, participants_count=300)

    result = get_competitor_channels(competitor_set)

    assert len(result) == 1
    assert result[0].channel == channel
    assert result[0].latest_stats is None


def test_primary_channel_first(owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    primary_channel = TelegramChannel.objects.create(
        channel_id=1002,
        title="Основной канал",
    )
    CompetitorEntry.objects.create(set=competitor_set, channel=channel)
    CompetitorEntry.objects.create(
        set=competitor_set,
        channel=primary_channel,
        is_primary=True,
    )

    result = get_competitor_channels(competitor_set)

    assert [item.channel for item in result] == [primary_channel, channel]
    assert [item.is_primary for item in result] == [True, False]


def test_helper_query_count(owner, channel, django_assert_num_queries):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    CompetitorEntry.objects.create(set=competitor_set, channel=channel)
    ChannelStats.objects.create(channel=channel, participants_count=100)

    with django_assert_num_queries(2):
        result = get_competitor_channels(competitor_set)
        assert len(result) == 1
        assert result[0].channel.title == channel.title
        assert result[0].latest_stats.participants_count == 100

    for channel_id in range(1002, 1006):
        other_channel = TelegramChannel.objects.create(
            channel_id=channel_id,
            title=f"Канал {channel_id}",
        )
        CompetitorEntry.objects.create(
            set=competitor_set,
            channel=other_channel,
        )
        ChannelStats.objects.create(
            channel=other_channel,
            participants_count=100,
        )

    with django_assert_num_queries(2):
        result = get_competitor_channels(competitor_set)
        assert len(result) == 5
        for item in result:
            assert item.channel.title
            assert item.latest_stats.participants_count == 100


def test_competitor_set_admin_registered():
    assert admin.site.is_registered(CompetitorSet)


def test_competitor_entry_admin_registered():
    assert admin.site.is_registered(CompetitorEntry)


def test_competitor_set_admin_page(admin_client, owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
    )

    response = admin_client.get(
        reverse("admin:parser_competitorset_changelist"),
    )
    assert response.status_code == 200
    assert competitor_set in response.context["cl"].result_list

    response = admin_client.get(
        reverse("admin:parser_competitorset_change", args=[competitor_set.pk]),
    )
    assert response.status_code == 200
    inline = response.context["inline_admin_formsets"][0]
    assert entry in inline.formset.queryset


def test_competitor_entry_admin_page(admin_client, owner, channel):
    competitor_set = CompetitorSet.objects.create(
        owner=owner,
        name="Конкуренты",
    )
    entry = CompetitorEntry.objects.create(
        set=competitor_set,
        channel=channel,
        is_primary=True,
    )

    response = admin_client.get(
        reverse("admin:parser_competitorentry_changelist"),
    )
    assert response.status_code == 200
    assert entry in response.context["cl"].result_list

    response = admin_client.get(
        reverse("admin:parser_competitorentry_change", args=[entry.pk]),
    )
    assert response.status_code == 200
    assert response.context["adminform"].form.instance == entry

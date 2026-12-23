"""Генерация карточек идей для кабинета автора."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, cast

from django.db import transaction

from apps.ai.dto.idea_dto import IdeaCardDTO
from apps.ai.exceptions import AIUnavailable
from apps.ai.parsing import IdeaItem, IdeasResponse, get_ai_response
from apps.parser.models import Post, PostIdea, TelegramChannel

IDEAS_LIMIT = 3
TOP_TRENDS = 2
RECENT_POSTS_LIMIT = 10
SNIPPET_LIMIT = 80

HASHTAG_RE = re.compile(r"#\w+")


class IdeaService:
    def __init__(self, channel: TelegramChannel) -> None:
        self.channel = channel

    def build(self, use_ai: bool = True) -> list[IdeaCardDTO]:
        """Генерирует идеи для канала."""
        if not use_ai:
            return self._fallback_cards()

        try:
            response = cast(
                IdeasResponse,
                get_ai_response("ideas", **self._prompt_vars()),
            )
        except AIUnavailable:
            return self._fallback_cards()

        return [self._card_from_ai(item) for item in response.ideas][
            :IDEAS_LIMIT
        ]

    def refresh(self) -> list[PostIdea]:
        """Перегенерирует идеи и сохраняет их для канала."""
        cards = self.build()

        with transaction.atomic():
            self.channel.post_ideas.filter(status=PostIdea.Status.NEW).update(
                status=PostIdea.Status.ARCHIVED
            )

            saved = []
            for card in cards:
                saved.append(
                    PostIdea.objects.create(
                        channel=self.channel,
                        title=card.title,
                        description=card.description,
                        rationale=card.rationale,
                        suggested_format=card.format,
                        est_reach=card.estReach,
                        source_signal=card.sourceSignal,
                        status=PostIdea.Status.NEW,
                    )
                )
            return saved

    def _fallback_cards(self) -> list[IdeaCardDTO]:
        posts = self._recent_posts()
        trend_cards = self._trend_cards(posts)

        cards = trend_cards[:TOP_TRENDS] + self._topic_cards(posts)
        if len(cards) < IDEAS_LIMIT:
            cards += trend_cards[TOP_TRENDS:]
        return cards[:IDEAS_LIMIT]

    def _recent_posts(self) -> list[Post]:
        return list(
            self.channel.posts.order_by("-published_at", "-pk")[
                :RECENT_POSTS_LIMIT
            ]
        )

    def _trend_cards(self, posts: list[Post]) -> list[IdeaCardDTO]:
        cards = []
        for post in sorted(posts, key=lambda post: post.views, reverse=True):
            if post.views <= 0:
                continue

            cards.append(
                IdeaCardDTO(
                    title=f"Разобрать пост «{self._snippet(post)}»",
                    description="Повторить успешный формат публикации",
                    rationale=(
                        f"Пост собрал {post.views} просмотров — один из "
                        "лучших за последнее время"
                    ),
                    format="текстовый пост",
                    estReach=post.views,
                    sourceSignal="trend",
                )
            )
        return cards

    def _topic_cards(self, posts: list[Post]) -> list[IdeaCardDTO]:
        counter: Counter[str] = Counter()
        for post in posts:
            for tag in set(self._hashtags(post)):
                counter[tag] += 1

        reach = self._channel_reach(posts)

        if not counter:
            category = (self.channel.category or "").strip()
            if posts and category:
                return [self._topic_card(category, 0, reach)]
            return []

        tags = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
        return [self._topic_card(tag, count, reach) for tag, count in tags]

    def _topic_card(self, tag: str, count: int, reach: int) -> IdeaCardDTO:
        if tag.startswith("#"):
            description = "Собрать материалы по теме"
            rationale = f"Хэштег встречается в {count} недавних постах"
        else:
            description = "Раскрыть основную тему канала"
            rationale = f"Основная тема канала — {tag}"

        return IdeaCardDTO(
            title=f"Подборка по теме {tag}"[:255],
            description=description,
            rationale=rationale,
            format="подборка",
            estReach=reach,
            sourceSignal="topic",
        )

    def _channel_reach(self, posts: list[Post] | None = None) -> int:
        if self.channel.average_views:
            return self.channel.average_views

        if posts is None:
            posts = self._recent_posts()
        if not posts:
            return 0

        return sum(post.views for post in posts) // len(posts)

    def _card_from_ai(self, item: IdeaItem) -> IdeaCardDTO:
        return IdeaCardDTO(
            title=item.title,
            description=item.description or item.title,
            rationale=item.rationale or item.description,
            format=item.format or "текстовый пост",
            estReach=self._channel_reach(),
            sourceSignal="ai",
        )

    def _prompt_vars(self) -> dict[str, Any]:
        return {
            "channel_title": self.channel.title,
            "category": self.channel.category or "не указана",
            "channel_description": self.channel.description or "не указано",
            "last_messages_block": self._last_messages_block(),
            "idea_count": IDEAS_LIMIT,
        }

    def _last_messages_block(self) -> str:
        posts = self._recent_posts()
        if not posts:
            return "Постов пока нет."

        return "\n".join(
            f"{index}) {self._snippet(post)} ({post.views} просмотров)"
            for index, post in enumerate(posts, start=1)
        )

    def _snippet(self, post: Post) -> str:
        text = " ".join((post.text or "").split())
        if not text:
            return f"пост #{post.telegram_message_id}"
        return text[:SNIPPET_LIMIT].rstrip()

    def _hashtags(self, post: Post) -> list[str]:
        tags = post.hashtags if isinstance(post.hashtags, list) else []
        tags = [
            tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()
        ]
        if tags:
            return tags
        return HASHTAG_RE.findall(post.text or "")

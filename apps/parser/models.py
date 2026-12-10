from typing import Any, Optional

from django.db import models

from apps.users.models import User


class TelegramChannel(models.Model):
    channel_id = models.BigIntegerField(unique=True, verbose_name="ID канала")
    # invite_link = models.URLField(
    #     max_length=255, blank=True, null=True, verbose_name='Инвайт ссылка',
    # )
    username = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="Username",
    )
    title = models.CharField(
        max_length=255,
        verbose_name="Название канала",
    )
    description = models.TextField(
        blank=True,
        null=True,
        verbose_name="Описание канала",
    )
    # linked_chat_id = models.BigIntegerField(
    #     blank=True, null=True, verbose_name='ID чата канала',
    # )
    participants_count = models.IntegerField(
        default=0,
        verbose_name="Количество подписчиков",
    )
    # photo_url = models.URLField(
    #     max_length=512, blank=True, null=True, verbose_name='Ссылка на фото',
    # )
    parsed_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата парсинга",
    )
    pinned_messages = models.JSONField(
        blank=True,
        null=True,
        default=list,
        verbose_name="Закрепленное сообщение",
    )
    creation_date = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Дата создания",
    )
    last_messages = models.JSONField(
        blank=True,
        null=True,
        default=list,
        verbose_name="Последние сообщения",
    )
    average_views = models.IntegerField(
        default=0,
        verbose_name="Среднее количество просмотров",
    )
    category = models.CharField(
        blank=True,
        null=True,
        db_index=True,
        verbose_name="Категория канала",
    )
    country = models.CharField(
        blank=True,
        null=True,
        verbose_name="Страна канала",
    )
    language = models.CharField(
        blank=True,
        null=True,
        verbose_name="Язык канала",
    )
    citation_index = models.FloatField(
        default=0.0, db_index=True, verbose_name="Индекс цитируемости"
    )
    is_verified = models.BooleanField(
        default=False, db_index=True, verbose_name="Прошел верификацию"
    )
    is_public = models.BooleanField(
        default=True,
        db_index=True,
        verbose_name="Доступен в каталоге",
    )
    verified_at = models.DateTimeField(
        null=True, blank=True, verbose_name="Дата верификации"
    )

    class Meta:
        verbose_name = "Telegram канал"
        verbose_name_plural = "Telegram каналы"

    def last_stat(self) -> Optional["ChannelStats"]:
        """Получение последней статистики канала"""
        return self.channelstats_set.order_by("-parsed_at").first()

    def get_growth30d(self) -> float:
        last_stat = self.last_stat()
        if (
            not last_stat
            or not last_stat.daily_growth
            or not self.participants_count
        ):
            return 0.0
        return float(last_stat.daily_growth) / self.participants_count * 100

    def __str__(self) -> str:
        return f"{self.channel_id} канал {self.title}"

    def get_data(self) -> dict[str, Any]:
        """
        Метод возвращает представление данных канала в виде словаря,
        пригодного для передачи на фронтенд (Inertia.js).
        """
        return {
            "id": self.channel_id,
            "username": self.username,
            "title": self.title,
            "description": self.description,
            "participants_count": self.participants_count,
            "parsed_at": self.parsed_at,
            "pinned_messages": self.pinned_messages,
            "creation_date": self.creation_date,
            "last_messages": self.last_messages,
            "average_views": self.average_views,
            "category": self.category,
            "country": self.country,
            "language": self.language,
            "citation_index": self.citation_index,
            "is_verified": self.is_verified,
            "verified_at": self.verified_at,
        }


class ChannelModerator(models.Model):
    """Модель для связи пользователей с каналами в качестве модераторов"""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="moderated_channels",
        verbose_name="Модератор",
    )
    channel = models.ForeignKey(
        TelegramChannel,
        on_delete=models.CASCADE,
        related_name="moderators",
        verbose_name="Канал",
    )
    is_owner = models.BooleanField(
        default=False, verbose_name="Владелец канала"
    )
    can_edit = models.BooleanField(
        default=True, verbose_name="Может редактировать"
    )
    can_delete = models.BooleanField(
        default=False, verbose_name="Может удалять"
    )
    can_manage_moderators = models.BooleanField(
        default=False, verbose_name="Может управлять модераторами"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата назначения",
    )

    class Meta:
        verbose_name = "Модератор канала"
        verbose_name_plural = "Модераторы каналов"
        unique_together = ["user", "channel"]
        db_table = "channel_moderators"

    def __str__(self) -> str:
        role = "Владелец" if self.is_owner else "Модератор"
        return f"{self.user} - {role} канала {self.channel.title}"


class ChannelStats(models.Model):
    channel = models.ForeignKey(
        TelegramChannel,
        on_delete=models.CASCADE,
        verbose_name="Канал",
    )
    participants_count = models.IntegerField(
        verbose_name="Количество участников",
    )
    daily_growth = models.IntegerField(
        default=0,
        verbose_name="Прирост за день",
    )
    parsed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Статистика канала"
        verbose_name_plural = "Статистика каналов"
        get_latest_by = "parsed_at"
        ordering = ["-parsed_at"]

    def __str__(self) -> str:
        return f"{self.channel} - {self.parsed_at}"


class CompetitorSet(models.Model):
    """Набор конкурентов пользователя."""

    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="competitor_sets",
        verbose_name="Владелец",
    )
    name = models.CharField(
        max_length=255,
        verbose_name="Название набора",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата создания",
    )

    class Meta:
        verbose_name = "Набор конкурентов"
        verbose_name_plural = "Наборы конкурентов"

    def __str__(self) -> str:
        return self.name


class CompetitorEntry(models.Model):
    """Канал в наборе конкурентов."""

    set = models.ForeignKey(
        CompetitorSet,
        on_delete=models.CASCADE,
        related_name="entries",
        verbose_name="Набор",
    )
    channel = models.ForeignKey(
        TelegramChannel,
        on_delete=models.CASCADE,
        related_name="competitor_entries",
        verbose_name="Канал",
    )
    added_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата добавления",
    )
    is_primary = models.BooleanField(
        default=False,
        verbose_name="Основной канал",
    )

    class Meta:
        verbose_name = "Конкурент"
        verbose_name_plural = "Конкуренты"
        constraints = [
            models.UniqueConstraint(
                fields=["set", "channel"],
                name="unique_competitor_set_channel",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.set.name}: {self.channel.title}"


class AIInsight(models.Model):
    """Модель для хранения AI-предложений для пользователей"""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="ai_insights",
        verbose_name="Пользователь",
    )
    channel = models.ForeignKey(
        TelegramChannel,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="ai_insights",
        verbose_name="Канал",
    )
    insight_text = models.TextField(verbose_name="Текст инсайта")
    insight_type = models.CharField(
        max_length=50,
        choices=[
            ("trend", "Тренд"),
            ("recommendation", "Рекомендация"),
            ("warning", "Предупреждение"),
            ("positive", "Позитивный"),
        ],
        verbose_name="Тип инсайта",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        verbose_name = "AI инсайт"
        verbose_name_plural = "AI инсайты"
        ordering = ["-created_at"]


class Post(models.Model):
    """
    Формат данных для пропсов поста:
    {
        "telegram_message_id": 12345,
        "text": "Hello!",
        "published_at": "2024-01-01T12:00:00Z",
        "views": 1000,
        "forwards": 50,
        "comments_count": 20,
        "is_pinned": False,
        "media_type": "photo",
        "permalink": "https://t.me/channel/12345",
        "reactions": [
            {"emoji": "👍", "count": 42},
            {"emoji": "❤️", "count": 15},
        ],
        "total_reactions": 57
    }
    """

    MEDIA_TYPES = [
        ("photo", "Photo"),
        ("video", "Video"),
        ("document", "Document"),
        ("sticker", "Sticker"),
        ("none", "No media"),
    ]

    channel = models.ForeignKey(
        TelegramChannel,
        on_delete=models.CASCADE,
        related_name="posts",
        verbose_name="Канал",
    )

    telegram_message_id = models.BigIntegerField(
        verbose_name="ID Телеграм сообщения",
    )

    text = models.TextField(
        verbose_name="Текст поста",
    )

    hashtags = models.JSONField(default=list, verbose_name="Хештеги")

    published_at = models.DateTimeField(
        db_index=True,
        verbose_name="Время публикации поста",
    )

    views = models.PositiveIntegerField(
        default=0,
        db_index=True,
        verbose_name="Количество просмотров",
    )

    forwards = models.PositiveIntegerField(
        default=0,
        verbose_name="Количество пересылок",
    )

    comments_count = models.PositiveIntegerField(
        default=0,
        verbose_name="Количество комментариев",
    )

    is_pinned = models.BooleanField(
        default=False,
        verbose_name="Закреплённый пост",
    )

    media_type = models.CharField(
        max_length=20,
        choices=MEDIA_TYPES,
        default="none",
        verbose_name="Тип медиа",
    )

    permalink = models.URLField(
        blank=True,
        null=True,
        verbose_name="Ссылка на пост",
    )

    fwd_from = models.BigIntegerField(
        blank=True,
        null=True,
        verbose_name="ID канала-источника репоста",
    )
    mentions = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Упоминания каналов",
    )

    class Meta:
        verbose_name = "Пост"
        verbose_name_plural = "Посты"
        unique_together = ("channel", "telegram_message_id")

        indexes = [
            models.Index(fields=["channel", "-published_at"]),
            models.Index(fields=["views"]),
        ]

    def total_reactions(self) -> int:
        """Метод для админки (одиночное число)."""
        return self.reactions.aggregate(total=models.Sum("count"))["total"] or 0

    def get_reactions_breakdown(self, limit: int | None = None) -> dict:
        """
        Метод для API/Сериализатора.
        Возвращает объект, содержащий общую сумму и список (top-N)
        """
        total = self.total_reactions()

        reactions_qs = self.reactions.values("emoji", "count").order_by(
            "-count"
        )

        if limit is not None:
            reactions_qs = reactions_qs[:limit]

        details = []
        for item in reactions_qs:
            count = item["count"]
            # Расчет процента с защитой от деления на ноль
            percent = round((count / total * 100), 2) if total > 0 else 0.0
            details.append(
                {"emoji": item["emoji"], "count": count, "percent": percent}
            )

        return {
            "total": total,
            "details": details,
        }

    def calculate_er(self) -> float:
        """
        Вычисляет Engagement Rate относительно просмотров.
        Формула: (reactions + comments + forwards) / views
        """
        total_interactions = (
            self.total_reactions() + self.comments_count + self.forwards
        )

        if self.views <= 0:
            return 0.0

        return round(total_interactions / self.views, 4)

    def __str__(self):
        return f"Post #{self.telegram_message_id} in {self.channel}"


class PostReaction(models.Model):
    post = models.ForeignKey(
        "Post",
        on_delete=models.CASCADE,
        related_name="reactions",
        verbose_name="Пост",
    )
    emoji = models.CharField(
        max_length=10,
        verbose_name="Эмоджи",
    )
    count = models.PositiveIntegerField(
        default=1,
        verbose_name="Количество реакций",
    )

    class Meta:
        verbose_name = "Реакция на пост"
        verbose_name_plural = "Реакции на пост"
        unique_together = ("post", "emoji")


class PostAnalysis(models.Model):
    """
    НОВАЯ МОДЕЛЬ: Хранит AI-разбор поста
    в соответствии с дизайном страницы (§4)
    Соответствует трем колонкам: «Почему зашёл», «Что улучшить», «Похожие идеи»
    """

    post = models.OneToOneField(
        "Post",
        on_delete=models.CASCADE,
        related_name="post_analysis",
        verbose_name="Пост",
    )

    why_worked = models.TextField(
        verbose_name="Почему зашёл",
    )

    how_to_improve = models.TextField(
        verbose_name="Что улучшить",
    )

    similar_posts = models.ManyToManyField(
        "Post",
        related_name="similar_to",
        blank=True,
        verbose_name="Похожие идеи",
    )  # type: ignore

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата генерации",
    )

    generated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Дата последней генерации",
    )

    model_version = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name="Версия модели AI",
    )

    class Meta:
        verbose_name = "AI анализ поста"
        verbose_name_plural = "AI анализы постов"

    def __str__(self):
        return f"AI Analysis for Post #{self.post.telegram_message_id}"


class PostIdea(models.Model):
    """Карточка идеи для канала."""

    class Status(models.TextChoices):
        NEW = "new", "Новая"
        USED = "used", "Использована"
        ARCHIVED = "archived", "В архиве"

    class SourceSignal(models.TextChoices):
        AI = "ai", "AI"
        TREND = "trend", "Тренд"
        TOPIC = "topic", "Тема"

    channel = models.ForeignKey(
        TelegramChannel,
        on_delete=models.CASCADE,
        related_name="post_ideas",
        verbose_name="Канал",
    )
    title = models.CharField(
        max_length=255,
        verbose_name="Заголовок идеи",
    )
    description = models.CharField(
        max_length=255,
        verbose_name="Описание",
    )
    rationale = models.TextField(
        verbose_name="Обоснование",
    )
    suggested_format = models.CharField(
        max_length=100,
        verbose_name="Рекомендуемый формат",
    )
    est_reach = models.PositiveIntegerField(
        default=0,
        verbose_name="Прогноз охвата",
    )
    source_signal = models.CharField(
        max_length=20,
        choices=SourceSignal.choices,
        default=SourceSignal.AI,
        verbose_name="Источник сигнала",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата создания",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NEW,
        db_index=True,
        verbose_name="Статус",
    )

    class Meta:
        verbose_name = "Идея поста"
        verbose_name_plural = "Идеи постов"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["channel", "status", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.channel})"

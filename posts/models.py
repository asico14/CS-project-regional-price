"""
Posts for the Telegram channel.

Life cycle (status):
    draft ──schedule──► scheduled ──worker claims──► publishing ──► published
                            ▲                              │
                            └──── operator reschedules ◄── failed

`publishing` is an internal state used by the worker to guarantee that a post is
never sent twice (see publisher/services.py and the README).
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from catalog.models import City, Product, Store
from core.text import normalize_hashtag

from . import telegram_html
from .hashtags import build_hashtags


class Rubric(models.Model):
    """A content type of the channel. Each has a hashtag (#chegirma, #narxlar...)."""

    # Stable code used by the post generators; the operator can edit name/hashtag freely.
    code = models.SlugField(_("kod"), max_length=30, unique=True)
    name = models.CharField(_("nomi"), max_length=100)
    name_ru = models.CharField(_("nomi (rus)"), max_length=100, blank=True)
    hashtag = models.CharField(_("heshteg"), max_length=50)
    order = models.PositiveSmallIntegerField(_("tartib"), default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = _("rubrika")
        verbose_name_plural = _("rubrikalar")

    def __str__(self):
        return f"{self.name} ({self.hashtag})"

    def save(self, *args, **kwargs):
        self.hashtag = normalize_hashtag(self.hashtag)
        super().save(*args, **kwargs)


class PostQuerySet(models.QuerySet):
    def due(self, now=None):
        """Scheduled posts whose publish time has come (oldest first)."""
        now = now or timezone.now()
        return self.filter(status=Post.Status.SCHEDULED, scheduled_at__lte=now).order_by("scheduled_at", "id")


class Post(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", _("Qoralama")
        SCHEDULED = "scheduled", _("Rejalashtirilgan")
        PUBLISHING = "publishing", _("Yuborilmoqda")
        PUBLISHED = "published", _("Chop etilgan")
        FAILED = "failed", _("Xato")

    class Language(models.TextChoices):
        UZ = "uz", _("O'zbekcha")
        RU = "ru", _("Ruscha")

    rubric = models.ForeignKey(Rubric, on_delete=models.PROTECT, related_name="posts", verbose_name=_("rubrika"))
    language = models.CharField(_("til"), max_length=2, choices=Language.choices, default=Language.UZ)
    text = models.TextField(
        _("matn"),
        help_text=_("Telegram HTML: <b>qalin</b>, <i>kursiv</i>, <a href=\"...\">havola</a>. Boshqa belgilar avtomatik ekranlanadi."),
    )
    photo = models.ImageField(_("rasm"), upload_to="posts/", blank=True)
    products = models.ManyToManyField(Product, blank=True, related_name="posts", verbose_name=_("mahsulotlar"))
    stores = models.ManyToManyField(Store, blank=True, related_name="posts", verbose_name=_("do'konlar"))
    cities = models.ManyToManyField(
        City,
        blank=True,
        related_name="posts",
        verbose_name=_("shaharlar"),
        help_text=_("Shahar heshteglari avtomatik qo'shiladi (bog'langan do'konlar shaharlari ham)."),
    )
    extra_hashtags = models.CharField(_("qo'shimcha heshteglar"), max_length=255, blank=True)

    scheduled_at = models.DateTimeField(_("chop etish vaqti"), null=True, blank=True)
    comments_enabled = models.BooleanField(_("izohlar yoqilgan"), default=True)
    status = models.CharField(_("holat"), max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)

    telegram_message_id = models.BigIntegerField(_("kanal xabari ID"), null=True, blank=True, editable=False)
    # Id of the automatic copy of the post inside the linked discussion group (comment thread root).
    discussion_message_id = models.BigIntegerField(null=True, blank=True, editable=False)
    published_at = models.DateTimeField(_("chop etilgan vaqt"), null=True, blank=True, editable=False)
    error_message = models.TextField(_("xato matni"), blank=True, editable=False)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, editable=False
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("post")
        verbose_name_plural = _("postlar")
        indexes = [models.Index(fields=["status", "scheduled_at"], name="post_due_idx")]

    def __str__(self):
        first_line = telegram_html.visible_text(self.text).strip().splitlines()[0:1]
        return f"#{self.pk} {self.rubric.name}: {(first_line[0] if first_line else '')[:50]}"

    def get_absolute_url(self):
        return reverse("posts:detail", args=[self.pk])

    # --- Hashtags & final text ------------------------------------------------
    def city_hashtags(self) -> list[str]:
        """Hashtags of the selected cities plus the cities of the linked stores."""
        if not self.pk:
            return []
        tags = [c.hashtag for c in self.cities.all()]
        tags += [s.city.hashtag for s in self.stores.select_related("city")]
        return tags

    def hashtags(self) -> list[str]:
        return build_hashtags(self.rubric.hashtag, self.city_hashtags(), self.extra_hashtags)

    def message_html(self) -> str:
        """Exactly what is sent to Telegram (HTML parse mode)."""
        return telegram_html.compose_message(self.text, self.hashtags())

    @property
    def is_editable(self) -> bool:
        return self.status in {self.Status.DRAFT, self.Status.SCHEDULED, self.Status.FAILED}

    @property
    def channel_link(self) -> str:
        """Public t.me link to the published message (only for @username channels)."""
        channel = settings.TELEGRAM_CHANNEL_ID
        if self.telegram_message_id and channel.startswith("@"):
            return f"https://t.me/{channel[1:]}/{self.telegram_message_id}"
        return ""

    def clean(self):
        if self.status == self.Status.SCHEDULED and not self.scheduled_at:
            raise ValidationError({"scheduled_at": _("Rejalashtirish uchun vaqtni kiriting.")})


class PostComment(models.Model):
    """A comment left under a published post (collected from the discussion group by the worker)."""

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    telegram_message_id = models.BigIntegerField()
    author_name = models.CharField(max_length=255, blank=True)
    text = models.TextField(blank=True)
    created_at = models.DateTimeField()

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("izoh")
        verbose_name_plural = _("izohlar")
        constraints = [
            models.UniqueConstraint(fields=["post", "telegram_message_id"], name="unique_comment_message"),
        ]

    def __str__(self):
        return f"{self.author_name}: {self.text[:40]}"

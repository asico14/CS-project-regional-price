"""
Catalog: where things are sold (City, Store) and what is sold for how much
(Category, Product, Price).

Key idea: a Price row is never updated when a price changes. A new row is added,
so the full price history stays available for comparison and charts.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import OuterRef, Q, Subquery
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from core.text import normalize_hashtag


class City(models.Model):
    """A city or district, e.g. Qo'qon. Every city has its own channel hashtag."""

    name = models.CharField(_("nomi"), max_length=100, unique=True)
    name_ru = models.CharField(_("nomi (rus)"), max_length=100, blank=True)
    hashtag = models.CharField(
        _("heshteg"), max_length=50, unique=True, help_text=_("Masalan: #qoqon")
    )

    class Meta:
        ordering = ["name"]
        verbose_name = _("shahar")
        verbose_name_plural = _("shaharlar")

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        # Always store the hashtag in one canonical form ("#qoqon").
        self.hashtag = normalize_hashtag(self.hashtag)
        super().save(*args, **kwargs)


class Store(models.Model):
    name = models.CharField(_("nomi"), max_length=150)
    city = models.ForeignKey(City, on_delete=models.PROTECT, related_name="stores", verbose_name=_("shahar"))
    address = models.CharField(_("manzil"), max_length=255)
    map_url = models.URLField(_("xarita havolasi"), blank=True)
    latitude = models.DecimalField(_("kenglik"), max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(_("uzunlik"), max_digits=9, decimal_places=6, null=True, blank=True)
    opened_on = models.DateField(_("ochilgan sana"), null=True, blank=True)
    is_new = models.BooleanField(_("yangi do'kon"), default=False)
    is_active = models.BooleanField(_("faol"), default=True, help_text=_("Yopilgan do'konlar uchun o'chiring"))

    class Meta:
        ordering = ["city__name", "name"]
        verbose_name = _("do'kon")
        verbose_name_plural = _("do'konlar")
        constraints = [
            models.UniqueConstraint(fields=["name", "city", "address"], name="unique_store_per_address"),
        ]

    def __str__(self):
        return f"{self.name} ({self.city})"

    def get_absolute_url(self):
        return reverse("catalog:store_edit", args=[self.pk])

    @property
    def map_link(self) -> str:
        """Explicit map URL, otherwise one built from the coordinates (or empty)."""
        if self.map_url:
            return self.map_url
        if self.latitude is not None and self.longitude is not None:
            return f"https://maps.google.com/?q={self.latitude},{self.longitude}"
        return ""


class Category(models.Model):
    name = models.CharField(_("nomi"), max_length=100, unique=True)
    name_ru = models.CharField(_("nomi (rus)"), max_length=100, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = _("kategoriya")
        verbose_name_plural = _("kategoriyalar")

    def __str__(self):
        return self.name


class Product(models.Model):
    class Unit(models.TextChoices):
        KG = "kg", _("kg")
        LITRE = "l", _("litr")
        PIECE = "pcs", _("dona")
        PACK = "pack", _("qadoq")

    # The primary key (id) is the product's unique ID.
    name = models.CharField(_("nomi (o'zbekcha)"), max_length=150)
    name_ru = models.CharField(_("nomi (ruscha)"), max_length=150, blank=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products", verbose_name=_("kategoriya")
    )
    unit = models.CharField(_("o'lchov birligi"), max_length=10, choices=Unit.choices, default=Unit.PIECE)
    brand = models.CharField(_("brend"), max_length=100, blank=True)
    description = models.TextField(_("tavsif"), blank=True)
    photo = models.ImageField(_("rasm"), upload_to="products/", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = _("mahsulot")
        verbose_name_plural = _("mahsulotlar")
        constraints = [
            models.UniqueConstraint(fields=["name", "brand", "unit"], name="unique_product_name_brand_unit"),
        ]

    def __str__(self):
        return f"{self.name} ({self.brand})" if self.brand else self.name

    def get_absolute_url(self):
        return reverse("catalog:product_detail", args=[self.pk])

    def display_name(self, language: str = "uz") -> str:
        """Name in the requested language; falls back to Uzbek when no translation exists."""
        name = self.name_ru if language == "ru" and self.name_ru else self.name
        return f"{name} ({self.brand})" if self.brand else name


class PriceQuerySet(models.QuerySet):
    def latest_per_store(self, as_of=None):
        """
        Only the newest price row for every (product, store) pair.

        A correlated subquery picks, for each row, the id of the newest row with the
        same product and store; we keep the row only if it is that newest one.
        With `as_of`, prices recorded after that moment are ignored ("what was the
        price last week?").
        """
        candidates = Price.objects.filter(product=OuterRef("product"), store=OuterRef("store"))
        if as_of is not None:
            candidates = candidates.filter(recorded_at__lte=as_of)
        newest = candidates.order_by("-recorded_at", "-id").values("id")[:1]
        return self.filter(id=Subquery(newest))

    def active_promotions(self, on_date=None):
        """Current prices that are promotions valid on the given date (today by default)."""
        on_date = on_date or timezone.localdate()
        return (
            self.latest_per_store()
            .filter(is_promotion=True)
            .filter(Q(promo_start__isnull=True) | Q(promo_start__lte=on_date))
            .filter(Q(promo_end__isnull=True) | Q(promo_end__gte=on_date))
        )


class Price(models.Model):
    """One observed price of one product in one store at one moment (append-only)."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="prices", verbose_name=_("mahsulot"))
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name="prices", verbose_name=_("do'kon"))
    price = models.PositiveIntegerField(_("narx (so'm)"))
    recorded_at = models.DateTimeField(_("qayd etilgan vaqt"), default=timezone.now, db_index=True)
    is_promotion = models.BooleanField(_("aksiya"), default=False)
    old_price = models.PositiveIntegerField(_("eski narx (so'm)"), null=True, blank=True)
    promo_start = models.DateField(_("aksiya boshlanishi"), null=True, blank=True)
    promo_end = models.DateField(_("aksiya tugashi"), null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, editable=False
    )

    objects = PriceQuerySet.as_manager()

    class Meta:
        ordering = ["-recorded_at", "-id"]
        verbose_name = _("narx")
        verbose_name_plural = _("narxlar")
        indexes = [models.Index(fields=["product", "store", "-recorded_at"], name="price_lookup_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(price__gt=0), name="price_positive"),
        ]

    def __str__(self):
        return f"{self.product} @ {self.store}: {self.price} so'm"

    def clean(self):
        errors = {}
        if self.is_promotion:
            if self.old_price is None:
                errors["old_price"] = _("Aksiya uchun eski narxni kiriting.")
            elif self.price is not None and self.old_price <= self.price:
                errors["old_price"] = _("Eski narx aksiya narxidan katta bo'lishi kerak.")
            if self.promo_start and self.promo_end and self.promo_end < self.promo_start:
                errors["promo_end"] = _("Aksiya tugash sanasi boshlanishidan oldin bo'lishi mumkin emas.")
        else:
            # Promotion details only make sense for promotions: drop stray values.
            self.old_price = None
            self.promo_start = None
            self.promo_end = None
        if errors:
            raise ValidationError(errors)

    @property
    def discount_percent(self) -> int | None:
        if self.is_promotion and self.old_price:
            return round((self.old_price - self.price) * 100 / self.old_price)
        return None

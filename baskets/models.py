from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from catalog.models import Product


class Basket(models.Model):
    """A named shopping list, e.g. "Haftalik savat": 1 kg sugar, 5 l oil, 10 eggs..."""

    name = models.CharField(_("nomi"), max_length=150, unique=True)
    description = models.TextField(_("tavsif"), blank=True)
    products = models.ManyToManyField(Product, through="BasketItem", related_name="baskets")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = _("savat")
        verbose_name_plural = _("savatlar")

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("baskets:compare", args=[self.pk])


class BasketItem(models.Model):
    """One line of a basket: which product and how many units of it."""

    basket = models.ForeignKey(Basket, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="basket_items", verbose_name=_("mahsulot"))
    quantity = models.DecimalField(
        _("miqdori"),
        max_digits=8,
        decimal_places=2,
        default=Decimal("1"),
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text=_("Mahsulot o'lchov birligida (kg, litr, dona...)"),
    )

    class Meta:
        ordering = ["product__name"]
        verbose_name = _("savat elementi")
        verbose_name_plural = _("savat elementlari")
        constraints = [
            models.UniqueConstraint(fields=["basket", "product"], name="unique_product_per_basket"),
        ]

    def __str__(self):
        return f"{self.quantity.normalize():f} {self.product.get_unit_display()} {self.product}"

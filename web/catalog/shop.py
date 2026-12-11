"""The shop-style catalogue: product cards, the chosen city, sorting.

Like a supermarket app (Korzinka, Yandex Lavka) the catalogue shows one
card per product with its lowest current price. Unlike a shop it compares
many stores, so the card also says in how many stores the product is and
where it is cheapest. The visitor picks a city once (it is kept in the
session) and every price shown is then for that city.
"""

from decimal import Decimal

from django.utils.translation import gettext_lazy as _

from locations.models import City

from .models import Price

SESSION_CITY = "city"

SORTS = {
    "recommended": _("Recommended"),
    "cheap": _("Cheapest first"),
    "discount": _("Biggest discount"),
    "dear": _("Most expensive first"),
    "name": _("By name"),
}
DEFAULT_SORT = "recommended"


def current_city(request):
    """The City picked in the header, or None for all cities."""
    slug = request.session.get(SESSION_CITY, "")
    if not slug:
        return None
    return City.objects.filter(slug=slug).first()


def unit_price_label(price):
    """Price per kg / litre / piece, when the pack is not exactly one unit."""
    product = price.product
    size = Decimal(str(product.unit_size))
    if size == 1:
        return None
    return {
        "unit": product.get_unit_display(),
        "price": round(Decimal(price.effective_price) / size),
    }


def product_cards(products, city=None):
    """One card per product: its lowest current price, its best running
    promotion and in how many stores it is sold (in ``city`` if given)."""
    products = list(products)
    prices = (
        Price.objects.current()
        .filter(product__in=products, store__is_active=True)
        .select_related("store__city", "product")
    )
    if city is not None:
        prices = prices.filter(store__city=city)
    cards = {product.pk: {"product": product, "price": None, "promo": None, "stores": 0}
             for product in products}
    for price in prices:
        card = cards[price.product_id]
        card["stores"] += 1
        if card["price"] is None or price.effective_price < card["price"].effective_price:
            card["price"] = price
        if price.is_promotion and (
            card["promo"] is None or price.discount_percent > card["promo"].discount_percent
        ):
            card["promo"] = price
    for card in cards.values():
        card["unit_price"] = unit_price_label(card["price"]) if card["price"] else None
        card["discount"] = card["promo"].discount_percent if card["promo"] else 0
    return [cards[product.pk] for product in products]


def sort_cards(cards, sort):
    def price_key(card):
        # Products without a price go last whatever the order.
        return card["price"] is None, card["price"].effective_price if card["price"] else 0

    if sort == "dear":
        with_price = [c for c in cards if c["price"]]
        return sorted(with_price, key=lambda c: -c["price"].effective_price) + \
            [c for c in cards if not c["price"]]
    if sort == "discount":
        return sorted(cards, key=lambda c: (-c["discount"], price_key(c)))
    if sort == "recommended":
        # Like a shop's front page: products with a photo and a price first,
        # promotions before regular prices, then by name.
        return sorted(cards, key=lambda c: (not c["product"].image, c["price"] is None,
                                            -c["discount"], c["product"].name))
    if sort == "name":
        return sorted(cards, key=lambda c: (c["product"].name, c["product"].brand))
    return sorted(cards, key=price_key)

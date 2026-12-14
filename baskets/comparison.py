"""
Basket price comparison.

The calculation itself (`compare`) is a pure function: it gets plain data in and
returns plain data out, so it is easy to test without a database.
`compare_basket` loads the data from the database and calls it.

Rules:
* every store's total uses the LATEST price of each product in that store;
* line cost = unit price x quantity, rounded to whole so'm;
* a product without any price in a store is reported as MISSING — it is never
  counted as 0, because that would make incomplete stores look cheap;
* ranking: stores that have the whole basket come first, cheapest first;
  stores with missing products come after them (fewer missing first, then by
  the partial total), so they can never "win" by having fewer products.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class Line:
    product_id: int
    product_name: str
    quantity: Decimal
    unit_price: int | None  # None = missing in this store
    is_promotion: bool = False

    @property
    def is_missing(self) -> bool:
        return self.unit_price is None

    @property
    def cost(self) -> int | None:
        if self.unit_price is None:
            return None
        return int((Decimal(self.unit_price) * self.quantity).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass
class StoreResult:
    store: object  # a Store instance (or anything describing the store)
    lines: list[Line] = field(default_factory=list)
    rank: int = 0

    @property
    def total(self) -> int:
        """Sum of the products that ARE available (partial total if something is missing)."""
        return sum(line.cost for line in self.lines if not line.is_missing)

    @property
    def missing(self) -> list[Line]:
        return [line for line in self.lines if line.is_missing]

    @property
    def is_complete(self) -> bool:
        return not self.missing


def compare(items, stores, price_lookup) -> list[StoreResult]:
    """
    items:        list of (product_id, product_name, quantity)
    stores:       list of store objects (must have `.pk`)
    price_lookup: dict {(product_id, store_pk): (price, is_promotion)} with the latest prices

    Returns StoreResults sorted cheapest-first, each with `rank` set (1 = best).
    """
    results = []
    for store in stores:
        lines = []
        for product_id, product_name, quantity in items:
            found = price_lookup.get((product_id, store.pk))
            unit_price, is_promo = found if found else (None, False)
            lines.append(Line(product_id, product_name, Decimal(quantity), unit_price, is_promo))
        results.append(StoreResult(store=store, lines=lines))

    # Complete baskets first (False sorts before True), then fewer missing, then cheaper.
    results.sort(key=lambda r: (not r.is_complete, len(r.missing), r.total, str(r.store)))
    for position, result in enumerate(results, start=1):
        result.rank = position
    return results


def compare_basket(basket, city=None, language="uz") -> list[StoreResult]:
    """Load the basket, the active stores (optionally of one city) and latest prices, then compare."""
    from catalog.models import Price, Store

    items = [
        (item.product_id, item.product.display_name(language), item.quantity)
        for item in basket.items.select_related("product")
    ]
    stores = Store.objects.filter(is_active=True).select_related("city")
    if city is not None:
        stores = stores.filter(city=city)
    stores = list(stores)

    product_ids = [product_id for product_id, _name, _qty in items]
    latest = Price.objects.latest_per_store().filter(product_id__in=product_ids, store__in=stores)
    price_lookup = {(p.product_id, p.store_id): (p.price, p.is_promotion) for p in latest}
    return compare(items, stores, price_lookup)

"""Read-side helpers for prices: current prices, history for charts, price change alerts."""
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from .models import Price, Product, Store


def current_prices(product: Product):
    """Latest price of the product in every active store, cheapest first."""
    return list(
        Price.objects.latest_per_store()
        .filter(product=product, store__is_active=True)
        .select_related("store", "store__city")
        .order_by("price", "store__name")
    )


def price_history_series(product: Product) -> dict:
    """
    Data for the Chart.js line chart: one line per store, x = date, y = price.
    Returns {"labels": [...dates...], "datasets": [{"label": store, "data": [...]}]}.
    """
    rows = (
        Price.objects.filter(product=product)
        .select_related("store", "store__city")
        .order_by("recorded_at", "id")
    )
    per_store: dict[str, dict[str, int]] = {}
    dates: set[str] = set()
    for row in rows:
        day = timezone.localtime(row.recorded_at).date().isoformat()
        dates.add(day)
        # Several prices on the same day: the later one wins.
        per_store.setdefault(str(row.store), {})[day] = row.price
    labels = sorted(dates)
    datasets = [
        {"label": store, "data": [points.get(day) for day in labels]}
        for store, points in sorted(per_store.items())
    ]
    return {"labels": labels, "datasets": datasets}


@dataclass(frozen=True)
class PriceChange:
    product_id: int
    store_id: int
    old_price: int
    new_price: int

    @property
    def percent(self) -> float:
        return round((self.new_price - self.old_price) * 100 / self.old_price, 1)


def detect_price_changes(old: dict, new: dict, threshold_percent: float) -> list[PriceChange]:
    """
    Compare two {(product_id, store_id): price} snapshots and return the pairs whose
    price moved by MORE than `threshold_percent` (up or down), biggest move first.
    Pairs that exist in only one snapshot are ignored (nothing to compare).
    """
    changes = []
    for key, new_price in new.items():
        old_price = old.get(key)
        if not old_price:
            continue
        change = PriceChange(key[0], key[1], old_price, new_price)
        if abs(change.percent) > threshold_percent:
            changes.append(change)
    return sorted(changes, key=lambda c: abs(c.percent), reverse=True)


def weekly_price_alerts(threshold_percent: float, now=None):
    """Price changes vs. one week ago, with product/store objects attached for display."""
    now = now or timezone.now()
    week_ago = now - timedelta(days=7)

    def snapshot(as_of):
        return {(p.product_id, p.store_id): p.price for p in Price.objects.latest_per_store(as_of=as_of)}

    changes = detect_price_changes(snapshot(week_ago), snapshot(None), threshold_percent)
    products = Product.objects.in_bulk({c.product_id for c in changes})
    stores = Store.objects.select_related("city").in_bulk({c.store_id for c in changes})
    return [
        {"change": c, "product": products[c.product_id], "store": stores[c.store_id]}
        for c in changes
    ]

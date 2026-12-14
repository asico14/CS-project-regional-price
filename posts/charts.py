"""Price history chart as a PNG image, attached to generated price posts (bonus feature)."""
import io
from datetime import timedelta

import matplotlib

matplotlib.use("Agg")  # no display in Docker: render straight to an image buffer
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from django.utils import timezone  # noqa: E402

from catalog.models import Price  # noqa: E402
from core.text import format_som  # noqa: E402

WEEKS_SHOWN = 8


def price_chart_png(product, stores=None, language="uz") -> bytes | None:
    """One line per store for the last weeks. Returns PNG bytes, or None if there is no data."""
    since = timezone.now() - timedelta(weeks=WEEKS_SHOWN)
    rows = Price.objects.filter(product=product, recorded_at__gte=since).select_related("store")
    if stores is not None:
        rows = rows.filter(store__in=stores)
    series: dict[str, tuple[list, list]] = {}
    for row in rows.order_by("recorded_at", "id"):
        xs, ys = series.setdefault(row.store.name, ([], []))
        xs.append(timezone.localtime(row.recorded_at))
        ys.append(row.price)
    if not series:
        return None

    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=120)
    try:
        for store_name, (xs, ys) in sorted(series.items()):
            ax.step(xs, ys, where="post", marker="o", markersize=3, label=store_name)
        ax.set_title(product.display_name(language))
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _pos: format_som(v)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8, loc="best")
        fig.tight_layout()
        buffer = io.BytesIO()
        fig.savefig(buffer, format="png")
        return buffer.getvalue()
    finally:
        plt.close(fig)  # free memory: the web process creates many charts over time

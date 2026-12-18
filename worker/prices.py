"""Price answers for the bot, read straight from the database (no Django).

With these the bot is useful on its own, without an editor in the back
office: anyone can ask it for prices (/narx sut), see the running
promotions (/aksiya), and once a day it can post the best promotions to
the channel by itself (``daily_digest``).

The rules match the web app (catalog/models.py):

* the *current* price of a product in a store is the newest row for that
  pair (observed_on, then created_at, then id);
* a promotion runs while ``promo_until`` is empty or not yet past; after
  that the shopper pays ``regular_price``.

The texts are in Uzbek, the channel's main language.
"""

import hashlib
import re
from datetime import datetime, timedelta, timezone

# Uzbekistan has no daylight saving time: always UTC+5 (Asia/Tashkent).
TASHKENT = timezone(timedelta(hours=5), "Asia/Tashkent")

# Tables and columns read here. A web test checks the Django models still
# have them (web/posts/tests_worker_schema.py).
COLUMNS = {
    "catalog_product": ("id", "name", "brand", "unit", "unit_size", "is_active",
                        "category_id", "barcode", "image"),
    "catalog_category": ("id", "name", "icon"),
    "catalog_price": ("id", "product_id", "store_id", "price", "regular_price",
                      "promo_until", "observed_on", "created_at"),
    "locations_store": ("id", "name", "city_id", "is_active"),
    "locations_city": ("id", "name"),
}

UNITS = {"kg": "kg", "l": "litr", "pc": "dona", "pack": "qadoq"}
MAX_PRODUCTS = 3
MAX_STORES = 3
MAX_PROMOTIONS = 10
# Promotions older than this are left out of the daily post: the data may
# simply not have been updated.
DIGEST_MAX_AGE_DAYS = 14

CURRENT_PRICES = """
SELECT pr.product_id, pr.price, pr.regular_price, pr.promo_until, pr.observed_on,
       s.name AS store, c.name AS city
FROM catalog_price pr
JOIN locations_store s ON s.id = pr.store_id AND s.is_active = 1
JOIN locations_city c ON c.id = s.city_id
WHERE pr.id = (
    SELECT q.id FROM catalog_price q
    WHERE q.product_id = pr.product_id AND q.store_id = pr.store_id
    ORDER BY q.observed_on DESC, q.created_at DESC, q.id DESC LIMIT 1
)
"""

HELP = (
    "Mahsulot nomini yozing, masalan:\n"
    "/narx sut\n"
    "/narx kartoshka Andijon\n"
    "Aksiyalar: /aksiya"
)


def today():
    return datetime.now(TASHKENT).date()


def som(value):
    return f"{int(value):,}".replace(",", " ") + " so'm"


def fold(text):
    """Lower case, one kind of apostrophe (o‘ ʻ ’ ` all become ')."""
    return re.sub(r"[‘’ʻʼ`´]", "'", (text or "").casefold()).strip()


def size_label(row):
    size = f"{float(row['unit_size']):g}".replace(".", ",")
    return f"{size} {UNITS.get(row['unit'], row['unit'])}"


def product_label(row):
    parts = [row["name"]]
    if row["brand"]:
        parts.append(row["brand"])
    parts.append(size_label(row))
    return ", ".join(parts)


def promotion_running(row, day):
    if row["regular_price"] is None:
        return False
    return not row["promo_until"] or str(row["promo_until"])[:10] >= day.isoformat()


def effective_price(row, day):
    if row["regular_price"] is not None and not promotion_running(row, day):
        return row["regular_price"]
    return row["price"]


def _products(conn):
    return conn.execute(
        "SELECT id, name, brand, unit, unit_size FROM catalog_product "
        "WHERE is_active = 1 ORDER BY name, brand"
    ).fetchall()


def _cities(conn):
    return [row["name"] for row in conn.execute("SELECT name FROM locations_city")]


def find_products(conn, words):
    """Products whose name or brand contains every word."""
    words = [fold(word) for word in words if fold(word)]
    found = []
    for row in _products(conn):
        haystack = fold(f"{row['name']} {row['brand']}")
        if words and all(word in haystack for word in words):
            found.append(row)
    return found


def split_city(conn, words):
    """Take a city name off the end of the query: "sut Andijon"."""
    cities = {fold(name): name for name in _cities(conn)}
    if len(words) > 1 and fold(words[-1]) in cities:
        return words[:-1], cities[fold(words[-1])]
    return words, None


def current_prices(conn, product_id=None, city=None):
    sql, params = CURRENT_PRICES, []
    if product_id is not None:
        sql += " AND pr.product_id = ?"
        params.append(product_id)
    if city is not None:
        sql += " AND c.name = ?"
        params.append(city)
    return conn.execute(sql, params).fetchall()


def price_answer(conn, words, day=None):
    """The bot's answer to "/narx <words>"."""
    day = day or today()
    words, city = split_city(conn, list(words))
    if not words:
        return HELP
    products = find_products(conn, words)
    if not products:
        names = ", ".join(row["name"] for row in _products(conn)[:8])
        return (f"“{' '.join(words)}” topilmadi.\n"
                f"Bor mahsulotlar, masalan: {names}.\n\n{HELP}")
    blocks = []
    for product in products[:MAX_PRODUCTS]:
        rows = sorted(current_prices(conn, product["id"], city),
                      key=lambda r: (effective_price(r, day), r["store"]))
        title = f"🛒 {product_label(product)}"
        if not rows:
            where = f" {city}da" if city else ""
            blocks.append(f"{title}\nHozircha{where} narx yo'q.")
            continue
        lines = [title]
        for place, row in enumerate(rows[:MAX_STORES], 1):
            store = row["store"] if city else f"{row['store']} ({row['city']})"
            line = f"{place}. {store} — {som(effective_price(row, day))}"
            if promotion_running(row, day):
                line += " 🔥 aksiya"
            lines.append(line)
        if len(rows) > MAX_STORES:
            dearest = effective_price(rows[-1], day)
            lines.append(f"Eng qimmat: {som(dearest)} ({len(rows)} ta do'kon)")
        newest = max(str(row["observed_on"])[:10] for row in rows)
        lines.append(f"Narxlar {_date(newest)} holatiga.")
        blocks.append("\n".join(lines))
    if len(products) > MAX_PRODUCTS:
        blocks.append(f"Yana {len(products) - MAX_PRODUCTS} ta mahsulot topildi: "
                      "aniqroq yozing.")
    return "\n\n".join(blocks)


def running_promotions(conn, day=None, max_age_days=None):
    """Running promotions, biggest discount first."""
    day = day or today()
    products = {row["id"]: row for row in _products(conn)}
    promotions = []
    for row in current_prices(conn):
        if row["product_id"] not in products or not promotion_running(row, day):
            continue
        if max_age_days is not None and \
                str(row["observed_on"])[:10] < (day - timedelta(days=max_age_days)).isoformat():
            continue
        discount = round(100 * (row["regular_price"] - row["price"]) / row["regular_price"])
        promotions.append((discount, products[row["product_id"]], row))
    promotions.sort(key=lambda item: (-item[0], item[1]["name"], item[2]["store"]))
    return promotions


def _promotion_line(discount, product, row):
    line = (f"• {product_label(product)} — {row['store']} ({row['city']}): "
            f"{som(row['price'])} ({som(row['regular_price'])} o'rniga, −{discount}%)")
    if row["promo_until"]:
        line += f", {_date(str(row['promo_until'])[:10])} gacha"
    return line


def promotions_answer(conn, day=None):
    promotions = running_promotions(conn, day)
    if not promotions:
        return "Hozir aksiyalar yo'q."
    lines = ["🔥 Hozirgi aksiyalar:"]
    lines += [_promotion_line(*item) for item in promotions[:MAX_PROMOTIONS]]
    if len(promotions) > MAX_PROMOTIONS:
        lines.append(f"…va yana {len(promotions) - MAX_PROMOTIONS} ta.")
    return "\n".join(lines)


def daily_digest(conn, day=None):
    """The bot's own daily channel post, or None when there is nothing new
    to say. Returns (text, fingerprint); the same fingerprint as the last
    post means the promotions have not changed, so it is not posted again."""
    day = day or today()
    promotions = running_promotions(conn, day, DIGEST_MAX_AGE_DAYS)
    if not promotions:
        return None
    shown = promotions[:MAX_PROMOTIONS]
    lines = [f"🔥 Bugungi aksiyalar — {_date(day.isoformat())}", ""]
    lines += [_promotion_line(*item) for item in shown]
    lines += ["", "Istalgan mahsulot narxini botdan so'rang: /narx sut",
              "#aksiya #narxlar"]
    fingerprint = hashlib.sha256(
        repr([(p["id"], r["store"], r["price"], r["promo_until"]) for _, p, r in shown])
        .encode("utf-8")).hexdigest()[:16]
    return "\n".join(lines), fingerprint


def _date(iso):
    year, month, day = iso.split("-")
    return f"{day}.{month}.{year}"

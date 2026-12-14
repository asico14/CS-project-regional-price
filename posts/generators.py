"""
Post generators: build a DRAFT post automatically from the data.

The wording is NOT in this file. Each generator renders a Django template from
templates/posts/generators/ inside `translation.override(language)`, so the texts are
translatable with gettext ({% blocktrans %}) and can be changed without touching
Python code. Data values are HTML-escaped by the template engine (autoescape), which
is exactly what Telegram's HTML mode needs.
"""
import re

from django.core.files.base import ContentFile
from django.template.loader import render_to_string
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from baskets.comparison import compare_basket
from catalog.models import Price
from catalog.services import current_prices

from .charts import price_chart_png
from .models import Post, Rubric
from .telegram_html import CAPTION_LIMIT, compose_message, visible_length

MAX_PROMOTIONS_IN_POST = 15


class NothingToGenerate(Exception):
    """There is no data for this generator (e.g. no active promotions)."""


def tidy(text: str) -> str:
    """Clean template output: trim lines, at most one empty line in a row."""
    # Django escapes ' as &#x27;. An apostrophe is harmless in Telegram HTML text and very
    # common in Uzbek (Qo'qon, so'm), so we keep it readable in the editor.
    text = text.replace("&#x27;", "'")
    lines = [line.strip() for line in text.strip().splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


def render_post_text(template_name: str, context: dict, language: str) -> str:
    with translation.override(language):
        return tidy(render_to_string(f"posts/generators/{template_name}.html", {**context, "language": language}))


def _create_draft(rubric_code, text, language, user=None, products=(), stores=(), cities=()) -> Post:
    post = Post.objects.create(
        rubric=Rubric.objects.get(code=rubric_code),
        language=language,
        text=text,
        status=Post.Status.DRAFT,
        created_by=user,
    )
    post.products.set(products)
    post.stores.set(stores)
    post.cities.set(cities)
    return post


def promotion_post(city=None, store=None, language="uz", user=None) -> Post:
    promotions = Price.objects.active_promotions().filter(store__is_active=True).select_related(
        "product", "store", "store__city"
    )
    if store is not None:
        promotions = promotions.filter(store=store)
    elif city is not None:
        promotions = promotions.filter(store__city=city)
    promotions = sorted(promotions, key=lambda p: p.discount_percent or 0, reverse=True)[:MAX_PROMOTIONS_IN_POST]
    if not promotions:
        raise NothingToGenerate(_("Tanlangan joyda faol aksiyalar yo'q."))
    for promo in promotions:
        promo.product_name = promo.product.display_name(language)

    text = render_post_text(
        "promotion",
        {"promotions": promotions, "city": city, "store": store, "today": timezone.localdate()},
        language,
    )
    cities = [city] if city else []
    return _create_draft(
        "promotion", text, language, user,
        products={p.product for p in promotions}, stores={p.store for p in promotions}, cities=cities,
    )


def price_post(product, city=None, language="uz", user=None, with_chart=True) -> Post:
    prices = current_prices(product)
    if city is not None:
        prices = [p for p in prices if p.store.city_id == city.pk]
    if not prices:
        raise NothingToGenerate(_("Bu mahsulot uchun narxlar yo'q."))

    text = render_post_text(
        "price",
        {"product": product, "product_name": product.display_name(language), "prices": prices,
         "city": city, "today": timezone.localdate()},
        language,
    )
    stores = [p.store for p in prices]
    post = _create_draft("prices", text, language, user, products=[product], stores=stores,
                         cities=[city] if city else [])

    # Attach the chart only if the text still fits into a photo caption (1024 chars).
    if with_chart and visible_length(compose_message(post.text, post.hashtags())) <= CAPTION_LIMIT:
        png = price_chart_png(product, stores=stores, language=language)
        if png:
            post.photo.save(f"price_chart_{product.pk}_{timezone.now():%Y%m%d%H%M%S}.png", ContentFile(png))
    return post


def basket_post(basket, city=None, language="uz", user=None) -> Post:
    results = compare_basket(basket, city=city, language=language)
    if not results:
        raise NothingToGenerate(_("Bu shaharda faol do'konlar yo'q."))
    complete = [r for r in results if r.is_complete]
    incomplete = [r for r in results if not r.is_complete]
    items = list(basket.items.select_related("product"))
    for item in items:
        item.product_name = item.product.display_name(language)
    text = render_post_text(
        "basket",
        {"basket": basket, "items": items, "complete": complete, "incomplete": incomplete,
         # How much the operator's readers save by choosing the cheapest complete store.
         "savings": complete[-1].total - complete[0].total if len(complete) > 1 else 0,
         "city": city, "today": timezone.localdate()},
        language,
    )
    return _create_draft(
        "comparison", text, language, user,
        products=[item.product for item in items],
        cities=[city] if city else [],
    )


def new_store_post(store, language="uz", user=None) -> Post:
    text = render_post_text("new_store", {"store": store}, language)
    return _create_draft("news", text, language, user, stores=[store])

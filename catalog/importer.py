"""
Bulk price import from CSV (bonus feature).

The parser is all-or-nothing: if any line has an error, nothing is saved and the
operator gets a report with the line numbers. Uploading the corrected file again
is then safe (no half-imported files, no duplicates).
"""
import csv
import io
from dataclasses import dataclass, field
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from .models import Price, Product, Store

REQUIRED_COLUMNS = {"product_id", "store_id", "price"}
TEMPLATE_HEADER = "product_id,store_id,price,old_price,promo_start,promo_end\n"


@dataclass
class ImportResult:
    rows: list[Price] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors and bool(self.rows)


def _parse_int(value: str, column: str):
    value = (value or "").strip().replace(" ", "")
    if not value:
        return None
    if not value.isdigit():
        raise ValueError(_("'%(column)s' butun son bo'lishi kerak: %(value)s") % {"column": column, "value": value})
    return int(value)


def _parse_date(value: str, column: str):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(_("'%(column)s' sana YYYY-MM-DD formatida bo'lishi kerak: %(value)s") % {"column": column, "value": value})


def parse_price_csv(text: str, products: dict[int, Product], stores: dict[int, Store]) -> ImportResult:
    """Validate every line and build (unsaved) Price objects."""
    result = ImportResult()
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))  # ﻿ = BOM written by Excel
    columns = {c.strip() for c in (reader.fieldnames or [])}
    missing = REQUIRED_COLUMNS - columns
    if missing:
        result.errors.append(_("Majburiy ustunlar yo'q: %s") % ", ".join(sorted(missing)))
        return result

    for line_no, raw in enumerate(reader, start=2):  # line 1 is the header
        row = {(k or "").strip(): (v or "") for k, v in raw.items()}
        try:
            product_id = _parse_int(row.get("product_id"), "product_id")
            store_id = _parse_int(row.get("store_id"), "store_id")
            price_value = _parse_int(row.get("price"), "price")
            old_price = _parse_int(row.get("old_price"), "old_price")
            promo_start = _parse_date(row.get("promo_start"), "promo_start")
            promo_end = _parse_date(row.get("promo_end"), "promo_end")
            if product_id not in products:
                raise ValueError(_("mahsulot topilmadi: %s") % product_id)
            if store_id not in stores:
                raise ValueError(_("do'kon topilmadi: %s") % store_id)
            if not price_value:
                raise ValueError(_("narx ko'rsatilmagan"))
            price = Price(
                product=products[product_id],
                store=stores[store_id],
                price=price_value,
                is_promotion=old_price is not None,
                old_price=old_price,
                promo_start=promo_start,
                promo_end=promo_end,
            )
            price.clean()
        except ValidationError as exc:
            messages = [m for msgs in exc.message_dict.values() for m in msgs]
            result.errors.append(_("%(line)s-qator: %(error)s") % {"line": line_no, "error": "; ".join(messages)})
        except ValueError as exc:
            result.errors.append(_("%(line)s-qator: %(error)s") % {"line": line_no, "error": exc})
        else:
            result.rows.append(price)

    if not result.rows and not result.errors:
        result.errors.append(_("Faylda ma'lumot yo'q."))
    return result


def import_prices(text: str, user=None) -> ImportResult:
    result = parse_price_csv(text, Product.objects.in_bulk(), Store.objects.filter(is_active=True).in_bulk())
    if result.ok:
        with transaction.atomic():
            for price in result.rows:
                price.created_by = user
            Price.objects.bulk_create(result.rows)
    return result

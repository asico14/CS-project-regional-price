from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from core.testing import make_price, make_product, make_store

from .importer import import_prices, parse_price_csv
from .models import Price
from .services import detect_price_changes


class PriceHistoryTests(TestCase):
    def setUp(self):
        self.store = make_store()
        self.sugar = make_product()

    def test_latest_per_store_keeps_history_but_returns_newest(self):
        make_price(self.sugar, self.store, 10000, recorded_at=timezone.now() - timedelta(days=14))
        newest = make_price(self.sugar, self.store, 12000)
        self.assertEqual(Price.objects.filter(product=self.sugar).count(), 2)  # nothing overwritten
        self.assertEqual(list(Price.objects.latest_per_store()), [newest])

    def test_latest_as_of_a_past_moment(self):
        old = make_price(self.sugar, self.store, 10000, recorded_at=timezone.now() - timedelta(days=14))
        make_price(self.sugar, self.store, 12000)
        week_ago = timezone.now() - timedelta(days=7)
        self.assertEqual(list(Price.objects.latest_per_store(as_of=week_ago)), [old])

    def test_active_promotions_ignore_expired_and_superseded(self):
        today = timezone.localdate()
        make_price(self.sugar, self.store, 9000, is_promotion=True, old_price=12000,
                   promo_end=today + timedelta(days=2), recorded_at=timezone.now() - timedelta(days=1))
        self.assertEqual(Price.objects.active_promotions().count(), 1)
        make_price(self.sugar, self.store, 12000)  # promotion ended early: a new normal price
        self.assertEqual(Price.objects.active_promotions().count(), 0)

    def test_promotion_validation(self):
        price = Price(product=self.sugar, store=self.store, price=10000, is_promotion=True)
        with self.assertRaises(ValidationError):
            price.clean()  # old price missing
        price.old_price = 9000
        with self.assertRaises(ValidationError):
            price.clean()  # old price must be higher
        price.old_price = 12000
        price.clean()

    def test_non_promotion_drops_promotion_fields(self):
        price = Price(product=self.sugar, store=self.store, price=10000, old_price=12000)
        price.clean()
        self.assertIsNone(price.old_price)


class PriceChangeTests(SimpleTestCase):
    def test_changes_above_threshold_biggest_first(self):
        old = {(1, 1): 10000, (2, 1): 10000, (3, 1): 10000}
        new = {(1, 1): 10500, (2, 1): 12000, (3, 1): 8000, (4, 1): 5000}
        changes = detect_price_changes(old, new, threshold_percent=10)
        self.assertEqual([(c.product_id, c.percent) for c in changes], [(2, 20.0), (3, -20.0)])


class CsvImportTests(TestCase):
    def setUp(self):
        self.store = make_store()
        self.sugar = make_product()

    def test_valid_file_is_imported(self):
        text = (f"product_id,store_id,price,old_price,promo_start,promo_end\n"
                f"{self.sugar.pk},{self.store.pk},14000,,,\n"
                f"{self.sugar.pk},{self.store.pk},12000,15000,2026-01-01,2026-01-10\n")
        result = import_prices(text)
        self.assertTrue(result.ok)
        self.assertEqual(Price.objects.count(), 2)
        self.assertEqual(Price.objects.filter(is_promotion=True).count(), 1)

    def test_any_error_imports_nothing_and_reports_line_numbers(self):
        text = (f"product_id,store_id,price\n"
                f"{self.sugar.pk},{self.store.pk},14000\n"
                f"999,{self.store.pk},abc\n")
        result = import_prices(text)
        self.assertFalse(result.ok)
        self.assertEqual(Price.objects.count(), 0)
        self.assertTrue(result.errors[0].startswith("3"))

    def test_missing_columns(self):
        result = parse_price_csv("product,price\n1,2\n", {}, {})
        self.assertIn("store_id", result.errors[0])

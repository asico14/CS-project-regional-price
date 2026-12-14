from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from core.testing import make_basket, make_city, make_price, make_product, make_store

from .comparison import compare, compare_basket


@dataclass(frozen=True)
class FakeStore:
    pk: int
    name: str

    def __str__(self):
        return self.name


class CompareLogicTests(SimpleTestCase):
    """The pure ranking function — no database needed."""

    def setUp(self):
        self.a, self.b, self.c = FakeStore(1, "A"), FakeStore(2, "B"), FakeStore(3, "C")
        self.items = [(10, "Shakar", Decimal("1")), (20, "Yog'", Decimal("5"))]

    def test_ranks_complete_stores_cheapest_first(self):
        prices = {(10, 1): (14000, False), (20, 1): (21000, False),
                  (10, 2): (13000, False), (20, 2): (20000, False)}
        results = compare(self.items, [self.a, self.b], prices)
        self.assertEqual([r.store for r in results], [self.b, self.a])
        self.assertEqual(results[0].total, 13000 + 5 * 20000)
        self.assertEqual([r.rank for r in results], [1, 2])

    def test_missing_product_is_not_counted_as_zero(self):
        # Store C lacks the oil: its partial total (12000) is the smallest, but it must not win.
        prices = {(10, 1): (14000, False), (20, 1): (21000, False), (10, 3): (12000, False)}
        results = compare(self.items, [self.a, self.c], prices)
        self.assertEqual(results[0].store, self.a)
        self.assertTrue(results[0].is_complete)
        loser = results[1]
        self.assertFalse(loser.is_complete)
        self.assertEqual([line.product_name for line in loser.missing], ["Yog'"])
        self.assertIsNone(loser.missing[0].cost)
        self.assertEqual(loser.total, 12000)

    def test_fewer_missing_ranks_higher_among_incomplete(self):
        prices = {(10, 1): (99000, False)}  # A misses 1 product, B misses both
        results = compare(self.items, [self.b, self.a], prices)
        self.assertEqual([r.store for r in results], [self.a, self.b])

    def test_fractional_quantity_is_rounded_to_whole_som(self):
        items = [(10, "Go'sht", Decimal("1.5"))]
        results = compare(items, [self.a], {(10, 1): (38333, False)})
        self.assertEqual(results[0].total, 57500)  # 57499.5 rounds half up


class CompareBasketDatabaseTests(TestCase):
    def test_uses_latest_price_and_filters_by_city(self):
        qoqon, fargona = make_city(), make_city("Farg'ona", "#fargona")
        s1, s2 = make_store(qoqon, "S1"), make_store(fargona, "S2")
        sugar = make_product()
        make_price(sugar, s1, 10000, recorded_at=timezone.now() - timedelta(days=7))
        make_price(sugar, s1, 15000)  # newer price wins
        make_price(sugar, s2, 12000)
        basket = make_basket([(sugar, 2)])

        results = compare_basket(basket)
        self.assertEqual([(r.store, r.total) for r in results], [(s2, 24000), (s1, 30000)])

        only_qoqon = compare_basket(basket, city=qoqon)
        self.assertEqual([r.store for r in only_qoqon], [s1])

    def test_closed_store_is_ignored(self):
        sugar = make_product()
        closed = make_store(name="Closed", is_active=False)
        make_price(sugar, closed, 1000)
        self.assertEqual(compare_basket(make_basket([(sugar, 1)])), [])

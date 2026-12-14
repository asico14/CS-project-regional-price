import shutil
import tempfile
from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from core.testing import make_basket, make_city, make_price, make_product, make_store
from posts import generators
from posts.models import Post

TEMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class GeneratorTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.qoqon = make_city()
        self.store = make_store(self.qoqon, "Arzon Narx")
        self.other = make_store(self.qoqon, "Oila Market")
        self.sugar = make_product("Shakar")

    def test_price_post_lists_stores_cheapest_first_with_chart(self):
        make_price(self.sugar, self.store, 15000, recorded_at=timezone.now() - timedelta(days=7))
        make_price(self.sugar, self.store, 14000)
        make_price(self.sugar, self.other, 13500)
        post = generators.price_post(self.sugar)
        self.assertEqual((post.status, post.rubric.code), (Post.Status.DRAFT, "prices"))
        self.assertLess(post.text.index("Oila Market"), post.text.index("Arzon Narx"))
        self.assertIn("13 500", post.text)
        self.assertIn("#qoqon", post.hashtags())
        self.assertTrue(post.photo)  # chart image attached

    def test_promotion_post_contains_active_promotions_only(self):
        today = timezone.localdate()
        make_price(self.sugar, self.store, 12000, is_promotion=True, old_price=15000,
                   promo_start=today, promo_end=today + timedelta(days=3))
        oil = make_product("Yog'", unit="l")
        make_price(oil, self.store, 20000, is_promotion=True, old_price=25000,
                   promo_start=today - timedelta(days=10), promo_end=today - timedelta(days=1))  # expired
        post = generators.promotion_post(city=self.qoqon)
        self.assertEqual(post.rubric.code, "promotion")
        self.assertIn("Shakar", post.text)
        self.assertIn("-20%", post.text)
        self.assertNotIn("Yog", post.text)
        self.assertEqual(post.hashtags()[:2], ["#chegirma", "#qoqon"])

    def test_promotion_post_without_promotions_raises(self):
        with self.assertRaises(generators.NothingToGenerate):
            generators.promotion_post()

    def test_basket_post_marks_missing_products(self):
        oil = make_product("Yog'", unit="l")
        make_price(self.sugar, self.store, 14000)
        make_price(oil, self.store, 20000)
        make_price(self.sugar, self.other, 10000)  # no oil here
        post = generators.basket_post(make_basket([(self.sugar, 1), (oil, 1)]), city=self.qoqon)
        self.assertEqual(post.rubric.code, "comparison")
        self.assertIn("34 000", post.text)
        self.assertIn("Oila Market (Yog')", post.text)

    def test_new_store_post_and_apostrophes_stay_readable(self):
        post = generators.new_store_post(self.store)
        self.assertEqual(post.rubric.code, "news")
        self.assertIn("Qo'qon", post.text)  # not &#x27;
        self.assertEqual(post.hashtags(), ["#yangilik", "#qoqon"])

    def test_russian_post_uses_russian_product_name(self):
        self.sugar.name_ru = "Сахар"
        self.sugar.save()
        make_price(self.sugar, self.store, 14000)
        post = generators.price_post(self.sugar, language="ru", with_chart=False)
        self.assertEqual(post.language, "ru")
        self.assertIn("Сахар", post.text)

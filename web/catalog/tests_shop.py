from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from baskets.models import Basket, BasketItem
from core.testing import StaffTestCase
from locations.models import City, Store

from .models import Category, Price, Product


class ShopTestCase(StaffTestCase):
    def setUp(self):
        super().setUp()
        self.dairy = Category.objects.create(name="Sut mahsulotlari", slug="sut")
        self.andijon = City.objects.create(name="Andijon", slug="andijon")
        self.fergana = City.objects.create(name="Farg'ona", slug="fargona")
        a = Store.objects.create(name="Korzinka", city=self.andijon)
        f = Store.objects.create(name="Makro", city=self.fergana)
        self.milk = Product.objects.create(name="Sut 3,2%", brand="Lactel", category=self.dairy,
                                           unit="l", unit_size=Decimal("0.9"))
        self.kefir = Product.objects.create(name="Qatiq", brand="Musaffo", category=self.dairy,
                                            unit="l", unit_size=Decimal("1"))
        self.cheese = Product.objects.create(name="Pishloq", brand="Lactel", category=self.dairy)
        Price.objects.create(product=self.milk, store=a, price=9000)
        Price.objects.create(product=self.milk, store=f, price=12000)
        Price.objects.create(product=self.kefir, store=f, price=7000, regular_price=10000,
                             promo_until=timezone.localdate() + timedelta(days=3))
        self.url = reverse("catalog:product_list")

    def names(self, url=None, **params):
        response = self.client.get(url or self.url, params)
        self.assertEqual(response.status_code, 200)
        return [p.name for p in response.context["product_list"]]


class CatalogShopTests(ShopTestCase):
    def test_sorting(self):
        self.assertEqual(self.names(), ["Qatiq", "Sut 3,2%", "Pishloq"])  # no price last
        self.assertEqual(self.names(sort="dear"), ["Sut 3,2%", "Qatiq", "Pishloq"])
        self.assertEqual(self.names(sort="discount")[0], "Qatiq")
        self.assertEqual(self.names(sort="name"), ["Pishloq", "Qatiq", "Sut 3,2%"])
        self.assertEqual(self.names(sort="nonsense"), self.names())

    def test_brand_and_promotion_filters(self):
        self.assertEqual(self.names(brand="Lactel", sort="name"), ["Pishloq", "Sut 3,2%"])
        self.assertEqual(self.names(promo="1"), ["Qatiq"])
        self.assertEqual(self.names(reverse("catalog:promotion_list")), ["Qatiq"])

    def test_card_shows_unit_price_and_promotion_end(self):
        response = self.client.get(self.url)
        self.assertContains(response, "10\xa0000 so'm / 1 litr")  # 9 000 for 0,9 l
        self.assertContains(response, "−30%")
        self.assertContains(response, "gacha")
        self.assertContains(response, "Savatga")

    def test_city_picker_changes_the_prices(self):
        response = self.client.post(reverse("catalog:set_city"),
                                    {"city": "fargona", "next": self.url})
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        response = self.client.get(self.url)
        milk = next(p for p in response.context["product_list"] if p.name == "Sut 3,2%")
        self.assertEqual(milk.card["price"].price, 12000)
        self.assertContains(response, "Farg&#x27;ona narxlari")
        detail = self.client.get(reverse("catalog:product_detail", args=[self.milk.pk]))
        self.assertEqual(detail.context["cheapest"].price, 12000)
        # Back to all cities; an unknown city or outside "next" is ignored.
        self.client.post(reverse("catalog:set_city"), {"city": "", "next": "https://evil.example"})
        self.assertIsNone(self.client.get(self.url).context["city"])

    def test_product_page_has_specs_crumbs_and_similar_products(self):
        self.milk.barcode = "4870001234567"
        self.milk.save()
        response = self.client.get(reverse("catalog:product_detail", args=[self.milk.pk]))
        self.assertContains(response, "4870001234567")
        self.assertContains(response, 'class="crumbs')
        self.assertEqual({c["product"].name for c in response.context["similar"]},
                         {"Qatiq", "Pishloq"})


class AddToBasketTests(ShopTestCase):
    def test_first_add_creates_a_basket_then_adds_up(self):
        url = reverse("baskets:basket_add")
        next_url = reverse("catalog:product_detail", args=[self.milk.pk])
        response = self.client.post(url, {"product": self.milk.pk, "next": next_url})
        self.assertRedirects(response, next_url, fetch_redirect_response=False)
        basket = Basket.objects.get()
        self.assertEqual(basket.name, "Mening savatim")
        self.client.post(url, {"product": self.milk.pk, "quantity": "2", "next": next_url})
        self.assertEqual(BasketItem.objects.get(basket=basket, product=self.milk).quantity, 3)
        self.client.post(url, {"product": self.kefir.pk, "quantity": "-1", "next": next_url})
        self.assertEqual(BasketItem.objects.get(basket=basket, product=self.kefir).quantity, 1)

    def test_chosen_basket_and_safe_redirect(self):
        weekly = Basket.objects.create(name="Haftalik")
        response = self.client.post(reverse("baskets:basket_add"), {
            "product": self.milk.pk, "basket": weekly.pk, "next": "https://evil.example/"})
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertTrue(weekly.items.filter(product=self.milk).exists())

    def test_staff_only_and_get_does_nothing(self):
        self.assertStaffOnly(reverse("baskets:basket_add"))
        self.client.get(reverse("baskets:basket_add"))
        self.assertFalse(Basket.objects.exists())

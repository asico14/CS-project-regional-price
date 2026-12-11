import io
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from core.testing import StaffTestCase
from locations.models import City, Store
from posts import generators

from .management.commands.add_product_photos import add_photos, load_catalog
from .models import Category, Price, Product


def jpeg():
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buffer, "JPEG")
    return SimpleUploadedFile("photo.jpg", buffer.getvalue(), content_type="image/jpeg")


class SizeLabelTests(TestCase):
    def test_decimal_mark_and_whole_numbers(self):
        category = Category.objects.create(name="Sut", slug="sut")
        eggs = Product(name="Tuxum", category=category, unit="pc", unit_size=Decimal("10.000"))
        pasta = Product(name="Makaron", category=category, unit="kg", unit_size=Decimal("0.450"))
        self.assertEqual(eggs.size_label, "10 dona")
        self.assertEqual(pasta.size_label, "0,45 kg")


class AddProductPhotosTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Sut", slug="sut")
        item = next(i for i in load_catalog()["products"] if i.get("photo"))
        self.code = item["code"]
        self.with_photo = Product.objects.create(
            name=item["name"], brand=item["brand"], category=category, barcode=item["code"])
        self.other = Product.objects.create(name="Banan", category=category, barcode="1")

    def test_photos_and_credits_are_added_once(self):
        self.assertEqual(add_photos(), 1)
        product = Product.objects.get(pk=self.with_photo.pk)
        self.assertTrue(product.image.name.startswith(f"products/{self.code}"))
        self.assertIn("Open Food Facts", product.image_credit)
        self.assertIn("CC BY-SA", product.image_credit)
        self.assertFalse(Product.objects.get(pk=self.other.pk).image)
        call_command("add_product_photos", stdout=io.StringIO())
        self.assertEqual(Product.objects.get(pk=product.pk).image.name, product.image.name)
        self.assertEqual(add_photos(replace=True), 1)

    def test_catalogue_is_big_branded_and_uzbek(self):
        catalog = load_catalog()
        self.assertGreaterEqual(len(catalog["products"]), 300)
        self.assertTrue(all(item["brand"] for item in catalog["products"]))
        for item in catalog["products"]:
            self.assertIn(item["category"], catalog["categories"])


class ProductPhotoPageTests(StaffTestCase):
    def setUp(self):
        super().setUp()
        self.category = Category.objects.create(name="Sut", slug="sut")
        self.milk = Product.objects.create(name="Sut", category=self.category,
                                           image_credit="Ali, CC BY 4.0")
        self.milk.image.save("milk.jpg", jpeg())

    def test_list_and_detail_show_the_photo_and_credit(self):
        html = self.client.get(reverse("catalog:product_list")).content.decode()
        self.assertIn('<img src="/media/products/milk', html)
        html = self.client.get(reverse("catalog:product_detail", args=[self.milk.pk])).content.decode()
        self.assertIn("<figcaption", html)
        self.assertIn("Ali, CC BY 4.0", html)

    def test_cards_show_the_lowest_price_and_promotion(self):
        city = City.objects.create(name="Qo'qon", slug="qoqon")
        a = Store.objects.create(name="Korzinka", city=city)
        b = Store.objects.create(name="Makro", city=city)
        Price.objects.create(product=self.milk, store=a, price=11000)
        Price.objects.create(product=self.milk, store=b, price=9000, regular_price=12000)
        response = self.client.get(reverse("catalog:product_list"))
        (product,) = response.context["product_list"]
        card = product.card
        self.assertEqual((card["price"].price, card["stores"]), (9000, 2))
        self.assertContains(response, '<span class="shop-price">9\xa0000 <small>')
        self.assertContains(response, '<s class="shop-old">12\xa0000</s>')
        self.assertContains(response, "−25%")
        self.assertContains(response, "2 ta do'kon")

    def test_upload_a_photo_in_the_form(self):
        response = self.client.post(reverse("catalog:product_create"), {
            "name": "Qatiq", "category": self.category.pk, "unit": "l",
            "unit_size": "0.5", "is_active": "on", "image": jpeg(),
            "image_credit": "",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Product.objects.get(name="Qatiq").image.name.startswith("products/"))


class GeneratedPostPhotoTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Sut", slug="sut")
        self.milk = Product.objects.create(name="Sut", category=category)
        city = City.objects.create(name="Qo'qon", slug="qoqon")
        store = Store.objects.create(name="Korzinka", city=city)
        self.price = Price.objects.create(product=self.milk, store=store, price=9000,
                                          regular_price=12000)

    def test_price_and_promotion_posts_take_the_product_photo(self):
        self.assertFalse(generators.price_post(self.milk).image)
        self.milk.image.save("milk.jpg", jpeg())
        self.assertEqual(generators.price_post(self.milk).image.name, self.milk.image.name)
        self.assertEqual(generators.promotion_post(self.price).image.name,
                         self.milk.image.name)

    def test_no_photo_when_the_text_is_too_long_for_a_caption(self):
        self.milk.image.save("milk.jpg", jpeg())
        with mock.patch.object(generators, "CAPTION_LIMIT", 20):
            self.assertFalse(generators.price_post(self.milk).image)

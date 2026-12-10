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

from .management.commands.add_product_photos import add_photos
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
        self.milk = Product.objects.create(name="Sut 3.2%", brand="Nestle", category=category)
        self.other = Product.objects.create(name="Banan", category=category)

    def test_photos_and_credits_are_added_once(self):
        self.assertEqual(add_photos(), 1)
        self.milk.refresh_from_db()
        self.assertTrue(self.milk.image.name.startswith("products/sut-3-2"))
        self.assertIn("Wikimedia Commons", self.milk.image_credit)
        self.assertIn("CC BY", self.milk.image_credit)
        self.assertFalse(Product.objects.get(pk=self.other.pk).image)
        first = self.milk.image.name
        call_command("add_product_photos", stdout=io.StringIO())
        self.milk.refresh_from_db()
        self.assertEqual(self.milk.image.name, first)  # kept
        self.assertEqual(add_photos(replace=True), 1)


class ProductPhotoPageTests(StaffTestCase):
    def setUp(self):
        super().setUp()
        self.category = Category.objects.create(name="Sut", slug="sut")
        self.milk = Product.objects.create(name="Sut", category=self.category,
                                           image_credit="Ali, CC BY 4.0")
        self.milk.image.save("milk.jpg", jpeg())

    def test_list_and_detail_show_the_photo_and_credit(self):
        html = self.client.get(reverse("catalog:product_list")).content.decode()
        self.assertIn('class="thumb" src="/media/products/milk', html)
        html = self.client.get(reverse("catalog:product_detail", args=[self.milk.pk])).content.decode()
        self.assertIn("<figcaption", html)
        self.assertIn("Ali, CC BY 4.0", html)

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

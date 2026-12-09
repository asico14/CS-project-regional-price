"""Every back-office page is translated, and photos are for staff only."""

import re
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from baskets.models import Basket
from catalog.models import Product
from locations.models import Store
from posts.models import Post

from .testing import make_user

# English words of the user interface. None of them may be left on a page
# once it is shown in Uzbek or Russian (product and store names are data,
# and the demo data is in Uzbek, so it cannot contain them).
ENGLISH = [
    "Edit", "Cancel", "Save", "New ", "All cities", "All categories", "Products",
    "Stores", "Store", "Price", "Search", "Filter", "Name", "Brand", "Category",
    "Size", "City", "District", "Address", "Status", "Rubric", "Published",
    "Scheduled", "Draft", "Generate", "Contents", "Details", "Quantity",
    "Remove", "Continue", "Previous", "Next", "Cheapest", "history", "promo",
    "inactive", "Leave", "Length", "Title", "Text", "Photo", "Comments",
    "Active", "Date", "Unit", "Description", "Basket", "days", "Page ",
    "litre", "piece", "Promotion", "Tip:", "Make a",
]


class TranslatedPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.user = make_user()
        cls.product = Product.objects.filter(prices__isnull=False).first()
        cls.store = Store.objects.first()
        cls.basket = Basket.objects.get(name="Haftalik savat")  # from seed_demo
        cls.post = Post.objects.create(body="Arzon sut!", rubric=Post.Rubric.PRICE)

    def pages(self):
        return [
            reverse("index"),
            reverse("catalog:product_list"),
            reverse("catalog:product_create"),
            reverse("catalog:product_detail", args=[self.product.pk]),
            reverse("catalog:product_edit", args=[self.product.pk]),
            reverse("catalog:price_entry"),
            reverse("catalog:price_entry") + f"?store={self.store.pk}&observed_on=2026-01-05",
            reverse("locations:store_list"),
            reverse("locations:store_create"),
            reverse("locations:store_edit", args=[self.store.pk]),
            reverse("baskets:basket_list"),
            reverse("baskets:basket_create"),
            reverse("baskets:basket_compare", args=[self.basket.pk]),
            reverse("baskets:basket_edit", args=[self.basket.pk]),
            reverse("posts:post_list"),
            reverse("posts:post_create"),
            reverse("posts:post_edit", args=[self.post.pk]),
            reverse("posts:post_generate"),
        ]

    def visible_text(self, html):
        """The text a user reads: no tags, scripts, styles or attribute values."""
        html = re.sub(r"<(script|style|template)\b.*?</\1>", " ", html, flags=re.S)
        html = re.sub(r"<select\b.*?</select>", " ", html, flags=re.S)  # data
        html = html.replace("Regional Price &amp; Deals", " ")  # the brand
        return re.sub(r"<[^>]+>", " ", html).replace("Regional Price & Deals", " ")

    def check_language(self, language, expected):
        client = Client()
        client.force_login(self.user)
        client.post(reverse("set_language"), {"language": language, "next": "/"})
        for url in self.pages():
            with self.subTest(language=language, url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'<html lang="{language}">')
                self.assertContains(response, expected)
                text = self.visible_text(response.content.decode())
                left = [word for word in ENGLISH if re.search(rf"\b{word}", text)]
                self.assertEqual(left, [], "untranslated text")

    def test_pages_in_uzbek(self):
        self.check_language("uz", "Mahsulotlar")

    def test_pages_in_russian(self):
        self.check_language("ru", "Товары")

    def test_messages_are_translated(self):
        client = Client()
        client.force_login(self.user)
        client.post(reverse("set_language"), {"language": "ru", "next": "/"})
        response = client.post(
            reverse("locations:store_edit", args=[self.store.pk]),
            {"name": self.store.name, "city": self.store.city_id,
             "district": self.store.district_id or "", "address": self.store.address,
             "is_active": "on"},
            follow=True,
        )
        self.assertContains(response, f"Магазин «{self.store}» сохранён.")


class MediaTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        Path(self.media, "posts").mkdir()
        Path(self.media, "posts", "photo.jpg").write_bytes(b"jpeg")

    def get(self, client):
        with override_settings(MEDIA_ROOT=self.media):
            return client.get("/media/posts/photo.jpg")

    def test_photos_are_for_staff_only(self):
        anonymous = self.get(Client())
        self.assertEqual(anonymous.status_code, 302)
        self.assertTrue(anonymous.url.startswith("/login/"))

        staff = Client()
        staff.force_login(make_user())
        response = self.get(staff)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"jpeg")

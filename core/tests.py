"""Smoke tests: every custom page opens for staff and is closed for everybody else."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Product, Store
from baskets.models import Basket
from core.testing import make_staff
from posts.models import Post, Rubric


class PageAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command

        call_command("seed_demo", verbosity=0)
        cls.staff = make_staff()

    def urls(self):
        product, store, basket = Product.objects.first(), Store.objects.first(), Basket.objects.first()
        post = Post.objects.create(rubric=Rubric.objects.first(), text="Salom")
        return [
            reverse("dashboard"),
            reverse("catalog:product_list") + "?q=sha",
            reverse("catalog:product_create"),
            reverse("catalog:product_detail", args=[product.pk]),
            reverse("catalog:product_edit", args=[product.pk]),
            reverse("catalog:store_list"),
            reverse("catalog:store_edit", args=[store.pk]),
            reverse("catalog:price_entry"),
            reverse("catalog:price_sheet", args=[store.pk]),
            reverse("catalog:price_import"),
            reverse("baskets:list"),
            reverse("baskets:create"),
            reverse("baskets:compare", args=[basket.pk]),
            reverse("posts:list") + "?status=draft",
            reverse("posts:create"),
            reverse("posts:detail", args=[post.pk]),
            reverse("posts:edit", args=[post.pk]),
            reverse("posts:generate"),
        ]

    def test_staff_can_open_every_page(self):
        self.client.force_login(self.staff)
        for url in self.urls():
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, reverse("login") + "?next=/")

    def test_non_staff_user_is_forbidden(self):
        user = get_user_model().objects.create_user("customer", password="x12345678")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("catalog:product_list")).status_code, 403)


class OperatorFlowTests(TestCase):
    """The main operator actions through the real views."""

    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command

        call_command("seed_demo", verbosity=0)
        cls.staff = make_staff()

    def setUp(self):
        self.client.force_login(self.staff)

    def test_price_entry_saves_and_remembers_store(self):
        product, store = Product.objects.first(), Store.objects.filter(is_active=True).first()
        response = self.client.post(reverse("catalog:price_entry"),
                                    {"store": store.pk, "product": product.pk, "price": "12345"})
        self.assertRedirects(response, reverse("catalog:price_entry"))
        self.assertEqual(product.prices.order_by("-id").first().price, 12345)
        self.assertEqual(self.client.session["price_entry_store"], store.pk)

    def test_price_sheet_saves_only_filled_rows(self):
        store = Store.objects.filter(is_active=True).first()
        first, second = Product.objects.all()[:2]
        before = store.prices.count()
        self.client.post(reverse("catalog:price_sheet", args=[store.pk]),
                         {f"price_{first.pk}": "5000", f"price_{second.pk}": ""})
        self.assertEqual(store.prices.count(), before + 1)

    def test_generate_basket_post_then_schedule_it(self):
        basket = Basket.objects.first()
        response = self.client.post(reverse("posts:generate_basket"), {"basket": basket.pk})
        post = Post.objects.latest("id")
        self.assertRedirects(response, reverse("posts:edit", args=[post.pk]))
        self.assertEqual(post.status, Post.Status.DRAFT)

        from django.utils import timezone
        from datetime import timedelta
        when = (timezone.localtime() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(reverse("posts:edit", args=[post.pk]), {
            "rubric": post.rubric_id, "language": "uz", "text": post.text + "\nTahrirlandi",
            "scheduled_at": when, "schedule": "1",
        })
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.SCHEDULED)
        self.assertIn("Tahrirlandi", post.text)

    def test_post_being_published_cannot_be_overwritten(self):
        post = Post.objects.create(rubric=Rubric.objects.first(), text="x", status=Post.Status.PUBLISHING)
        self.assertEqual(self.client.get(reverse("posts:edit", args=[post.pk])).status_code, 404)

    def test_preview_returns_exact_telegram_html(self):
        rubric = Rubric.objects.get(code="lifehack")
        response = self.client.post(reverse("posts:preview"), {"rubric": rubric.pk, "text": "<b>Guruch</b> < 20 000"})
        data = response.json()
        self.assertEqual(data["html"], "<b>Guruch</b> &lt; 20 000\n\n#maslahat")
        self.assertEqual(data["limit"], 4096)

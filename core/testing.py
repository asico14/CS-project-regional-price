"""Small factories shared by the test modules (keeps each test short and readable)."""
from decimal import Decimal

from django.contrib.auth import get_user_model

from baskets.models import Basket, BasketItem
from catalog.models import Category, City, Price, Product, Store
from posts.models import Post, Rubric


def make_city(name="Qo'qon", hashtag="#qoqon"):
    return City.objects.create(name=name, hashtag=hashtag)


def make_store(city=None, name="Arzon Narx", **kwargs):
    city = city or make_city()
    return Store.objects.create(name=name, city=city, address=f"{name} manzil", **kwargs)


def make_product(name="Shakar", unit="kg", category=None):
    category = category or Category.objects.get_or_create(name="Bakaleya")[0]
    return Product.objects.create(name=name, unit=unit, category=category)


def make_price(product, store, price, **kwargs):
    return Price.objects.create(product=product, store=store, price=price, **kwargs)


def make_basket(items, name="Haftalik savat"):
    """items: list of (product, quantity)."""
    basket = Basket.objects.create(name=name)
    for product, quantity in items:
        BasketItem.objects.create(basket=basket, product=product, quantity=Decimal(str(quantity)))
    return basket


def make_post(**kwargs):
    kwargs.setdefault("rubric", Rubric.objects.get(code="news"))
    kwargs.setdefault("text", "Test post")
    return Post.objects.create(**kwargs)


def make_staff(username="operator", password="pass12345", **kwargs):
    return get_user_model().objects.create_user(username=username, password=password, is_staff=True, **kwargs)

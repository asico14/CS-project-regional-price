"""
python manage.py seed_demo [--reset]

Fills the database with realistic demo data for the Fergana Valley:
5 cities, 10 stores, 6 categories, 32 products, 6 weeks of price history
(some stores do not sell some products -> "missing" in basket comparison),
active promotions, a few >10% price jumps (dashboard alerts) and 2 baskets.

Store names are fictional on purpose: demo prices must not be attributed to real shops.
The data is generated with a fixed random seed, so every run produces the same numbers.
"""
import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from baskets.models import Basket, BasketItem
from catalog.models import Category, City, Price, Product, Store
from posts.models import Post

CITIES = [
    ("Qo'qon", "Коканд", "#qoqon"),
    ("Farg'ona", "Фергана", "#fargona"),
    ("Andijon", "Андижан", "#andijon"),
    ("Namangan", "Наманган", "#namangan"),
    ("Marg'ilon", "Маргилан", "#margilon"),
]

# name, city, address, price factor (cheap/expensive store), is_new
STORES = [
    ("Arzon Narx", "Qo'qon", "Turkiston ko'chasi, 12", 0.95, False),
    ("Oila Market", "Qo'qon", "Istiqlol ko'chasi, 45", 1.02, False),
    ("Baraka Savdo", "Qo'qon", "Navoiy ko'chasi, 3", 0.98, True),
    ("Oila Market", "Farg'ona", "Al-Farg'oniy ko'chasi, 21", 1.03, False),
    ("Vodiy Supermarket", "Farg'ona", "Mustaqillik ko'chasi, 88", 1.08, False),
    ("Dehqon Do'koni", "Farg'ona", "Qirguli bozori yonida", 0.93, False),
    ("Vodiy Supermarket", "Andijon", "Bobur shoh ko'chasi, 5", 1.06, False),
    ("Arzon Narx", "Andijon", "Navoiy shoh ko'chasi, 140", 0.96, False),
    ("Yangi Hayot", "Namangan", "Uychi ko'chasi, 17", 1.00, True),
    ("Atlas Market", "Marg'ilon", "Burhoniddin Marg'inoniy ko'chasi, 9", 0.99, False),
]

CATEGORIES = [
    ("Bakaleya", "Бакалея"),
    ("Sut mahsulotlari", "Молочные продукты"),
    ("Go'sht va tuxum", "Мясо и яйца"),
    ("Meva va sabzavot", "Фрукты и овощи"),
    ("Ichimliklar", "Напитки"),
    ("Maishiy kimyo", "Бытовая химия"),
]

# name, name_ru, category, unit, brand, base price (so'm)
PRODUCTS = [
    ("Shakar", "Сахар", "Bakaleya", "kg", "", 14000),
    ("Guruch (lazer)", "Рис (лазер)", "Bakaleya", "kg", "", 19000),
    ("Un, oliy nav", "Мука высшего сорта", "Bakaleya", "kg", "", 7000),
    ("Kungaboqar yog'i", "Подсолнечное масло", "Bakaleya", "l", "Oltin Dala", 21000),
    ("Makaron", "Макароны", "Bakaleya", "pack", "Pasta Vodiy", 9000),
    ("Grechka", "Гречка", "Bakaleya", "kg", "", 16000),
    ("Tuz", "Соль", "Bakaleya", "kg", "", 3000),
    ("Qora choy", "Чай чёрный", "Bakaleya", "pack", "Choyxona", 18000),
    ("Mosh", "Маш", "Bakaleya", "kg", "", 17000),
    ("No'xat", "Нут", "Bakaleya", "kg", "", 15000),
    ("Sut 3,2%", "Молоко 3,2%", "Sut mahsulotlari", "l", "Musaffo", 11000),
    ("Qatiq", "Катык", "Sut mahsulotlari", "l", "Musaffo", 10000),
    ("Smetana 20%", "Сметана 20%", "Sut mahsulotlari", "pack", "Musaffo", 12000),
    ("Tvorog", "Творог", "Sut mahsulotlari", "kg", "", 38000),
    ("Sariyog'", "Сливочное масло", "Sut mahsulotlari", "pack", "Sut Olami", 26000),
    ("Pishloq", "Сыр", "Sut mahsulotlari", "kg", "", 95000),
    ("Tuxum (10 dona)", "Яйца (10 шт)", "Go'sht va tuxum", "pack", "", 16000),
    ("Mol go'shti", "Говядина", "Go'sht va tuxum", "kg", "", 110000),
    ("Qo'y go'shti", "Баранина", "Go'sht va tuxum", "kg", "", 120000),
    ("Tovuq go'shti", "Курица", "Go'sht va tuxum", "kg", "", 38000),
    ("Kartoshka", "Картофель", "Meva va sabzavot", "kg", "", 6000),
    ("Piyoz", "Лук", "Meva va sabzavot", "kg", "", 4000),
    ("Sabzi", "Морковь", "Meva va sabzavot", "kg", "", 5000),
    ("Pomidor", "Помидоры", "Meva va sabzavot", "kg", "", 15000),
    ("Olma", "Яблоки", "Meva va sabzavot", "kg", "", 12000),
    ("Mineral suv 1,5 l", "Минеральная вода 1,5 л", "Ichimliklar", "pcs", "Tog' Suvi", 4000),
    ("Gazli ichimlik 1,5 l", "Газированный напиток 1,5 л", "Ichimliklar", "pcs", "Vodiy Cola", 12000),
    ("Olma sharbati 1 l", "Яблочный сок 1 л", "Ichimliklar", "pcs", "Bog'bon", 14000),
    ("Kir yuvish kukuni 3 kg", "Стиральный порошок 3 кг", "Maishiy kimyo", "pack", "Oqlik", 85000),
    ("Idish yuvish vositasi", "Средство для мытья посуды", "Maishiy kimyo", "pcs", "Tozalik", 22000),
    ("Hojatxona qog'ozi (4 dona)", "Туалетная бумага (4 шт)", "Maishiy kimyo", "pack", "Yumshoq", 14000),
    ("Sovun", "Мыло", "Maishiy kimyo", "pcs", "Tozalik", 5000),
]

BASKETS = [
    ("Haftalik savat", "Oila uchun bir haftalik asosiy mahsulotlar", [
        ("Shakar", "1"), ("Kungaboqar yog'i", "5"), ("Tuxum (10 dona)", "1"), ("Guruch (lazer)", "2"),
        ("Un, oliy nav", "2"), ("Kartoshka", "3"), ("Piyoz", "2"), ("Sut 3,2%", "3"), ("Tovuq go'shti", "1.5"),
    ]),
    ("Tozalik to'plami", "Uy uchun maishiy kimyo", [
        ("Kir yuvish kukuni 3 kg", "1"), ("Idish yuvish vositasi", "1"),
        ("Hojatxona qog'ozi (4 dona)", "2"), ("Sovun", "3"),
    ]),
]

WEEKS = 6


def round_som(value: float) -> int:
    """Shops price in hundreds of so'm."""
    return max(100, int(round(value / 100.0)) * 100)


class Command(BaseCommand):
    help = "Fill the database with demo data (cities, stores, products, price history, baskets)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing catalog/basket/post data first.")
        parser.add_argument("--if-empty", action="store_true", help="Do nothing if products already exist.")

    @transaction.atomic
    def handle(self, *args, reset=False, if_empty=False, **options):
        if if_empty and Product.objects.exists():
            self.stdout.write("Demo data already present, skipping.")
            return
        if reset:
            for model in (Post, BasketItem, Basket, Price, Product, Category, Store, City):
                model.objects.all().delete()
        elif Product.objects.exists():
            self.stderr.write("Database already has products. Use --reset to replace them with demo data.")
            return

        rng = random.Random(42)  # fixed seed -> reproducible demo
        cities = {name: City.objects.create(name=name, name_ru=ru, hashtag=tag) for name, ru, tag in CITIES}
        today = timezone.localdate()
        stores = []
        for name, city, address, factor, is_new in STORES:
            store = Store.objects.create(
                name=name, city=cities[city], address=address, is_new=is_new,
                opened_on=today - timedelta(days=5) if is_new else today - timedelta(days=rng.randint(400, 3000)),
            )
            stores.append((store, factor))
        categories = {name: Category.objects.create(name=name, name_ru=ru) for name, ru in CATEGORIES}
        products = {}
        for name, ru, category, unit, brand, base in PRODUCTS:
            products[name] = (
                Product.objects.create(name=name, name_ru=ru, category=categories[category], unit=unit, brand=brand),
                base,
            )

        user = get_user_model().objects.filter(is_superuser=True).first()
        prices = self.build_price_history(rng, stores, products, today, user)
        Price.objects.bulk_create(prices)

        for name, description, items in BASKETS:
            basket = Basket.objects.create(name=name, description=description)
            for product_name, qty in items:
                BasketItem.objects.create(basket=basket, product=products[product_name][0], quantity=Decimal(qty))

        self.stdout.write(self.style.SUCCESS(
            f"Demo data: {City.objects.count()} cities, {Store.objects.count()} stores, "
            f"{Category.objects.count()} categories, {Product.objects.count()} products, "
            f"{Price.objects.count()} prices ({Price.objects.filter(is_promotion=True).count()} promotions), "
            f"{Basket.objects.count()} baskets."
        ))

    @staticmethod
    def build_price_history(rng, stores, products, today, user):
        tz = timezone.get_current_timezone()
        basket_products = {name for _basket, _desc, items in BASKETS for name, _qty in items}
        prices = []
        for store, factor in stores:
            for name, (product, base) in products.items():
                # Established stores sell every basket product (so baskets have a clear winner) and
                # miss ~12% of the rest. New stores have not stocked everything yet: ~25% missing,
                # which shows how the comparison reports missing products.
                missing_chance = 0.25 if store.is_new else (0 if name in basket_products else 0.12)
                if rng.random() < missing_chance:
                    continue
                level = base * factor * rng.uniform(0.97, 1.03)
                weeks = 1 if store.is_new else WEEKS
                for week in range(weeks - 1, -1, -1):  # oldest first
                    level *= rng.uniform(0.98, 1.035)  # slow inflation with noise
                    if week == 0 and rng.random() < 0.06:
                        level *= rng.choice([0.85, 1.15, 1.2])  # a sharp change -> dashboard alert
                    day = today - timedelta(days=7 * week + rng.randint(0, 2))
                    recorded_at = datetime.combine(day, time(rng.randint(9, 19), rng.randint(0, 59)), tzinfo=tz)
                    price = Price(product=product, store=store, price=round_som(level), recorded_at=recorded_at,
                                  created_by=user)
                    if week == 0 and rng.random() < 0.10:  # current promotion
                        price.is_promotion = True
                        price.old_price = price.price
                        price.price = round_som(price.price * rng.uniform(0.70, 0.90))
                        price.promo_start = day
                        price.promo_end = today + timedelta(days=rng.randint(3, 12))
                    prices.append(price)
        return prices

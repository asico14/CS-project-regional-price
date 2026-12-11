"""Fill the database with demo data for the Fergana Valley.

    python manage.py seed_demo
    python manage.py seed_demo --replace-catalog   # swap in the current catalogue

The products are real branded products sold in Uzbekistan, from the Open
Food Facts database (catalog/demo_catalog/catalog.json, photos under CC
BY-SA). Their prices are generated: demo data, not real prices.

The command is idempotent: running it again does not create duplicates.
Price history is only generated when the database has no prices yet
(use --reset-prices to throw the old history away and generate it again).
"""

import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from baskets.models import Basket, BasketItem
from catalog.management.commands.add_product_photos import add_photos, load_catalog
from catalog.models import Category, Price, Product
from locations.models import City, District, Store

# slug: (name, [districts])
CITIES = {
    "qoqon": ("Qo'qon", ["Markaz", "Navbahor", "Ibrat"]),
    "fargona": ("Farg'ona", ["Markaz", "Yangi Farg'ona", "Kirgili"]),
    "andijon": ("Andijon", ["Markaz", "Bobur", "Eski shahar"]),
    "namangan": ("Namangan", ["Markaz", "Davlatobod", "Chorsu"]),
    "margilon": ("Marg'ilon", ["Markaz", "Toshloq yo'li"]),
}

# (store name, city slug, district, address)
STORES = [
    ("Korzinka", "qoqon", "Markaz", "Turkiston ko'chasi 12"),
    ("Makro", "qoqon", "Navbahor", "Navbahor ko'chasi 5"),
    ("Qo'qon dehqon bozori", "qoqon", "Ibrat", "Ibrat ko'chasi 1"),
    ("Korzinka", "fargona", "Markaz", "Al-Farg'oniy ko'chasi 20"),
    ("Havas", "fargona", "Yangi Farg'ona", "Mustaqillik ko'chasi 44"),
    ("Farg'ona markaziy bozori", "fargona", "Kirgili", "Kirgili ko'chasi 3"),
    ("Korzinka", "andijon", "Bobur", "Bobur shoh ko'chasi 9"),
    ("Makro", "andijon", "Markaz", "Navoiy shoh ko'chasi 17"),
    ("Jahon bozori", "andijon", "Eski shahar", "Eski shahar 2"),
    ("Havas", "namangan", "Davlatobod", "Davlatobod 7"),
    ("Makro", "namangan", "Markaz", "Islom Karimov ko'chasi 30"),
    ("Chorsu bozori", "namangan", "Chorsu", "Chorsu maydoni"),
    ("Korzinka", "margilon", "Markaz", "Burhoniddin Marg'iloniy ko'chasi 4"),
    ("Marg'ilon dehqon bozori", "margilon", "Toshloq yo'li", "Toshloq yo'li 11"),
]

class Command(BaseCommand):
    help = "Create demo cities, stores, products, price history and promotions."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days", type=int, default=60, help="Days of price history (default 60)."
        )
        parser.add_argument(
            "--seed", type=int, default=42, help="Random seed, for repeatable data."
        )
        parser.add_argument(
            "--replace-catalog",
            action="store_true",
            help="Delete products, prices and basket items that are not in the "
                 "current demo catalogue, then load it (stores are kept).",
        )
        parser.add_argument(
            "--reset-prices",
            action="store_true",
            help="Delete all prices before generating the history.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        rng = random.Random(options["seed"])
        cities = self.seed_locations()
        catalog = load_catalog()
        if options["replace_catalog"]:
            self.clear_old_catalog(catalog)
        products = self.seed_catalog(catalog)
        if options["reset_prices"]:
            Price.objects.all().delete()
        if Price.objects.exists():
            self.stdout.write("Prices already exist, history not generated.")
        else:
            history, promos = self.seed_prices(products, options["days"], rng)
            self.stdout.write(f"Prices: {history} history rows, {promos} promotions.")
        self.seed_basket(catalog)
        photos = add_photos()
        self.stdout.write(f"Product photos: {photos} added.")
        self.stdout.write(
            self.style.SUCCESS(
                f"Locations: {len(cities)} cities, {Store.objects.count()} stores. "
                f"Catalog: {Category.objects.count()} categories, "
                f"{len(products)} products."
            )
        )

    def seed_locations(self):
        cities = {}
        for slug, (name, districts) in CITIES.items():
            city, _ = City.objects.get_or_create(slug=slug, defaults={"name": name})
            cities[slug] = city
            for district in districts:
                District.objects.get_or_create(city=city, name=district)
        for name, city_slug, district, address in STORES:
            city = cities[city_slug]
            Store.objects.get_or_create(
                city=city,
                name=name,
                address=address,
                defaults={"district": District.objects.get(city=city, name=district)},
            )
        return cities

    def clear_old_catalog(self, catalog):
        codes = [item["code"] for item in catalog["products"]]
        BasketItem.objects.all().delete()
        Price.objects.all().delete()
        Product.objects.exclude(barcode__in=codes).delete()
        Category.objects.exclude(slug__in=catalog["categories"]).filter(products=None).delete()
        self.stdout.write("Old demo catalogue, prices and basket items removed.")

    def seed_catalog(self, catalog):
        categories = {}
        for slug, (name, icon) in catalog["categories"].items():
            category, _ = Category.objects.get_or_create(slug=slug, defaults={"name": name})
            if category.icon != icon:
                category.icon = icon
                category.save(update_fields=["icon"])
            categories[slug] = category
        products = {}
        for item in catalog["products"]:
            product = Product.objects.filter(barcode=item["code"]).first()
            if product is not None:
                # Keep demo products in step with the catalogue file.
                product.name, product.brand = item["name"], item["brand"]
                product.unit, product.unit_size = item["unit"], Decimal(str(item["size"]))
                product.category = categories[item["category"]]
                product.save()
            else:
                product, _ = Product.objects.get_or_create(
                    name=item["name"],
                    brand=item["brand"],
                    unit=item["unit"],
                    unit_size=Decimal(str(item["size"])),
                    defaults={"category": categories[item["category"]],
                              "barcode": item["code"]},
                )
            products[product] = item["price"]
        return products

    def seed_prices(self, products, days, rng):
        """Generate a believable price history and a few running promotions.

        Every store has its own price level (bazaars are cheaper, supermarkets
        dearer), stocks about 80% of the products, and changes a price every
        few days by a small random step. A new row is only written when the
        price changes, the way real price tracking works.
        """
        today = timezone.localdate()
        start = today - timedelta(days=days - 1)
        rows = []
        for store in Store.objects.all():
            level = 0.92 if "bozor" in store.name.lower() else rng.uniform(0.97, 1.06)
            for product, base_price in products.items():
                if rng.random() > 0.8:
                    continue  # this store does not sell the product
                price = base_price * level * rng.uniform(0.95, 1.05)
                day = start
                while day <= today:
                    rows.append(
                        Price(product=product, store=store, price=_round(price),
                              observed_on=day)
                    )
                    day += timedelta(days=rng.randint(3, 10))
                    # Prices creep up over time (inflation) with some noise.
                    price *= rng.uniform(0.97, 1.05)
        Price.objects.bulk_create(rows)

        # Promotions: a discount on ~12% of the current prices.
        promos = []
        for current in Price.objects.current().select_related("product", "store"):
            if rng.random() > 0.12:
                continue
            promos.append(
                Price(
                    product=current.product,
                    store=current.store,
                    price=_round(current.price * rng.uniform(0.7, 0.9)),
                    regular_price=current.price,
                    promo_until=today + timedelta(days=rng.randint(2, 10)),
                    observed_on=today,
                )
            )
        Price.objects.bulk_create(promos)
        return len(rows), len(promos)

    def seed_basket(self, catalog):
        """A weekly shopping basket, so the comparison page has data."""
        basket, _ = Basket.objects.get_or_create(
            name="Haftalik savat",
            defaults={"description": "Bir haftalik asosiy mahsulotlar"},
        )
        if not basket.items.exists():
            for code, quantity in catalog["basket"]:
                product = Product.objects.filter(barcode=code).first()
                if product is not None:
                    BasketItem.objects.create(basket=basket, product=product, quantity=quantity)

def _round(price):
    """Shops price in whole hundreds of so'm."""
    return max(100, int(round(price / 100)) * 100)

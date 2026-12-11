"""Give the demo products their photos (catalog/demo_catalog/photos/).

The demo catalogue is real branded products sold in Uzbekistan, taken from
the Open Food Facts database; their photos are shared there under CC BY-SA
3.0, so each one is credited under the photo on the product page. Only
photos that look clean in the shop were kept: a product without one shows
a designed tile instead. Products that already have a photo keep it,
unless --replace is given.
"""

import json
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand

from catalog.models import Product

CATALOG = Path(__file__).resolve().parents[2] / "demo_catalog"


def load_catalog():
    return json.loads((CATALOG / "catalog.json").read_text(encoding="utf-8"))


def add_photos(replace=False):
    """Returns how many products got a photo."""
    catalog = load_catalog()
    done = 0
    for item in catalog["products"]:
        photo = CATALOG / "photos" / f"{item['code']}.jpg"
        if not item.get("photo") or not photo.exists():
            continue
        for product in Product.objects.filter(barcode=item["code"]):
            if product.image and not replace:
                continue
            with open(photo, "rb") as file:
                product.image.save(f"{item['code']}.jpg", File(file), save=False)
            product.image_credit = catalog["photo_credit"]
            product.save(update_fields=["image", "image_credit"])
            done += 1
    return done


class Command(BaseCommand):
    help = "Add the bundled photos to the demo products that have none."

    def add_arguments(self, parser):
        parser.add_argument("--replace", action="store_true",
                            help="also replace photos the products already have")

    def handle(self, *args, **options):
        done = add_photos(replace=options["replace"])
        self.stdout.write(self.style.SUCCESS(f"{done} product photo(s) added."))

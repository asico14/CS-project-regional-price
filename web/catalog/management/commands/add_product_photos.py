"""Give the demo products real photos (catalog/demo_photos/).

The photos come from Wikimedia Commons under free licences; the author
and licence of each one are in demo_photos/credits.json and are shown
under the photo on the product page. Products that already have a photo
keep it, unless --replace is given.
"""

import json
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand

from catalog.models import Product

PHOTOS = Path(__file__).resolve().parents[2] / "demo_photos"


def credit_line(credit):
    return f"{credit['author']}, {credit['license']}, Wikimedia Commons"


def add_photos(replace=False):
    """Returns how many products got a photo."""
    credits = json.loads((PHOTOS / "credits.json").read_text(encoding="utf-8"))
    done = 0
    for name, credit in credits.items():
        for product in Product.objects.filter(name=name):
            if product.image and not replace:
                continue
            with open(PHOTOS / credit["file"], "rb") as file:
                product.image.save(credit["file"], File(file), save=False)
            product.image_credit = credit_line(credit)[:300]
            product.save(update_fields=["image", "image_credit"])
            done += 1
    return done


class Command(BaseCommand):
    help = "Add the bundled real photos to the demo products that have none."

    def add_arguments(self, parser):
        parser.add_argument("--replace", action="store_true",
                            help="also replace photos the products already have")

    def handle(self, *args, **options):
        done = add_photos(replace=options["replace"])
        self.stdout.write(self.style.SUCCESS(f"{done} product photo(s) added."))

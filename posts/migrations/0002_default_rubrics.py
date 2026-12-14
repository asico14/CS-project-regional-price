"""Create the six rubrics of the channel (the operator can rename them or add more later)."""
from django.db import migrations

RUBRICS = [
    # code,        name (uz),              name (ru),               hashtag,       order
    ("promotion", "Aksiyalar", "Акции", "#chegirma", 1),
    ("prices", "Narxlar", "Цены", "#narxlar", 2),
    ("comparison", "Narxlarni solishtirish", "Сравнение цен", "#arzon_savat", 3),
    ("review", "Mahsulot sharhi", "Обзор товара", "#obzor", 4),
    ("lifehack", "Foydali maslahatlar", "Лайфхаки", "#maslahat", 5),
    ("news", "Yangiliklar / yangi do'konlar", "Новости / новые магазины", "#yangilik", 6),
]


def create_rubrics(apps, schema_editor):
    Rubric = apps.get_model("posts", "Rubric")
    for code, name, name_ru, hashtag, order in RUBRICS:
        Rubric.objects.update_or_create(
            code=code, defaults={"name": name, "name_ru": name_ru, "hashtag": hashtag, "order": order}
        )


def remove_rubrics(apps, schema_editor):
    apps.get_model("posts", "Rubric").objects.filter(code__in=[r[0] for r in RUBRICS]).delete()


class Migration(migrations.Migration):
    dependencies = [("posts", "0001_initial")]

    operations = [migrations.RunPython(create_rubrics, remove_rubrics)]

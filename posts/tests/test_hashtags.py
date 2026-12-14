from django.test import SimpleTestCase, TestCase

from core.testing import make_city, make_post, make_store
from core.text import normalize_hashtag
from posts.hashtags import build_hashtags
from posts.models import Rubric


class NormalizeHashtagTests(SimpleTestCase):
    def test_normalizes_user_input(self):
        self.assertEqual(normalize_hashtag("Qo'qon"), "#qoqon")
        self.assertEqual(normalize_hashtag("##Narx"), "#narx")
        self.assertEqual(normalize_hashtag("arzon savat"), "#arzon_savat")
        self.assertEqual(normalize_hashtag("Farg‘ona"), "#fargona")
        self.assertEqual(normalize_hashtag("  #  "), "")


class BuildHashtagsTests(SimpleTestCase):
    def test_rubric_first_then_cities_then_extra(self):
        self.assertEqual(
            build_hashtags("#chegirma", ["#qoqon", "#fargona"], "yog, #shakar"),
            ["#chegirma", "#qoqon", "#fargona", "#yog", "#shakar"],
        )

    def test_duplicates_are_removed_keeping_first(self):
        self.assertEqual(build_hashtags("#narxlar", ["#qoqon", "#qoqon"], "#Qoqon #narxlar"), ["#narxlar", "#qoqon"])

    def test_empty_parts_are_ignored(self):
        self.assertEqual(build_hashtags("#obzor", [], "  ,, "), ["#obzor"])


class PostHashtagsTests(TestCase):
    def test_post_gets_rubric_selected_city_and_store_city_hashtags(self):
        qoqon, andijon = make_city(), make_city("Andijon", "#andijon")
        post = make_post(rubric=Rubric.objects.get(code="promotion"), extra_hashtags="#tuxum")
        post.cities.add(qoqon)
        post.stores.add(make_store(andijon))
        self.assertEqual(post.hashtags(), ["#chegirma", "#qoqon", "#andijon", "#tuxum"])
        self.assertTrue(post.message_html().endswith("\n\n#chegirma #qoqon #andijon #tuxum"))

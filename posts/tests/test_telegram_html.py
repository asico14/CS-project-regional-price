from django.test import SimpleTestCase

from posts import telegram_html as tg


class SanitizeTests(SimpleTestCase):
    def test_plain_special_characters_are_escaped(self):
        self.assertEqual(tg.sanitize("Narx < 10 000 & arzon > 5"), "Narx &lt; 10 000 &amp; arzon &gt; 5")

    def test_supported_tags_are_kept(self):
        text = '<b>Aksiya</b> <i>bugun</i> <a href="https://t.me/x">link</a>'
        self.assertEqual(tg.sanitize(text), text)

    def test_unsupported_tags_and_javascript_links_are_escaped(self):
        self.assertEqual(tg.sanitize("<script>x</script>"), "&lt;script&gt;x&lt;/script&gt;")
        self.assertIn("&lt;a href", tg.sanitize('<a href="javascript:alert(1)">x</a>'))

    def test_existing_entities_are_not_double_escaped(self):
        self.assertEqual(tg.sanitize("M&amp;M"), "M&amp;M")


class LengthTests(SimpleTestCase):
    def test_tags_do_not_count_and_entities_count_as_one(self):
        self.assertEqual(tg.visible_length("<b>ab</b> &amp;"), 4)

    def test_emoji_counts_as_two_utf16_units(self):
        self.assertEqual(tg.visible_length("🔥"), 2)

    def test_limits(self):
        self.assertEqual(tg.limit_for(has_photo=True), 1024)
        self.assertEqual(tg.limit_for(has_photo=False), 4096)


class TagErrorTests(SimpleTestCase):
    def test_balanced(self):
        self.assertEqual(tg.find_tag_errors("<b><i>x</i></b>"), [])

    def test_unclosed_and_misnested(self):
        self.assertEqual(tg.find_tag_errors("<b>x"), ["<b>"])
        self.assertNotEqual(tg.find_tag_errors("<b><i>x</b></i>"), [])


class ComposeTests(SimpleTestCase):
    def test_body_and_hashtags_separated_by_blank_line(self):
        self.assertEqual(tg.compose_message("  Salom  ", ["#a", "#b"]), "Salom\n\n#a #b")

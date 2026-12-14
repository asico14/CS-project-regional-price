import io
import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from posts.forms import PostForm
from posts.models import Post, Rubric

TEMP_MEDIA = tempfile.mkdtemp()


def png_file():
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2)).save(buffer, format="PNG")
    return SimpleUploadedFile("photo.png", buffer.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class PostFormValidationTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.rubric = Rubric.objects.get(code="news")  # hashtag "#yangilik" -> 9 chars + 2 newlines

    def form(self, text, photo=None, action=PostForm.ACTION_DRAFT, **extra):
        data = {"rubric": self.rubric.pk, "language": "uz", "text": text, "comments_enabled": "on", **extra}
        files = {"photo": photo} if photo else None
        return PostForm(data, files, action=action)

    def test_text_message_limit_includes_hashtags(self):
        hashtags_len = len("\n\n#yangilik")
        self.assertTrue(self.form("a" * (4096 - hashtags_len)).is_valid())
        form = self.form("a" * (4096 - hashtags_len + 1))
        self.assertFalse(form.is_valid())
        self.assertIn("4096", form.errors["text"][0])

    def test_photo_caption_limit_is_1024(self):
        hashtags_len = len("\n\n#yangilik")
        self.assertTrue(self.form("a" * (1024 - hashtags_len), photo=png_file()).is_valid())
        form = self.form("a" * (1024 - hashtags_len + 1), photo=png_file())
        self.assertFalse(form.is_valid())
        self.assertIn("1024", form.errors["text"][0])

    def test_html_tags_do_not_count_towards_the_limit(self):
        text = "<b>" + "a" * 1000 + "</b>"
        self.assertTrue(self.form(text, photo=png_file()).is_valid())

    def test_unclosed_tag_is_rejected(self):
        form = self.form("<b>Aksiya")
        self.assertFalse(form.is_valid())
        self.assertIn("<b>", form.errors["text"][0])

    def test_scheduling_requires_a_future_time(self):
        self.assertFalse(self.form("Salom", action=PostForm.ACTION_SCHEDULE).is_valid())
        past = (timezone.localtime() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        self.assertFalse(self.form("Salom", action=PostForm.ACTION_SCHEDULE, scheduled_at=past).is_valid())
        future = (timezone.localtime() + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        form = self.form("Salom", action=PostForm.ACTION_SCHEDULE, scheduled_at=future)
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save()
        self.assertEqual(post.status, Post.Status.SCHEDULED)

    def test_rescheduling_a_failed_post_clears_the_error(self):
        post = Post.objects.create(rubric=self.rubric, text="x", status=Post.Status.FAILED, error_message="boom")
        future = (timezone.localtime() + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        data = {"rubric": self.rubric.pk, "language": "uz", "text": "x", "scheduled_at": future}
        form = PostForm(data, instance=post, action=PostForm.ACTION_SCHEDULE)
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save()
        self.assertEqual((post.status, post.error_message), (Post.Status.SCHEDULED, ""))

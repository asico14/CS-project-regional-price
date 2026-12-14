import logging

from django.contrib import messages
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import DetailView, ListView

from core.mixins import StaffRequiredMixin
from publisher import telegram

from . import generators, telegram_html
from .forms import (
    BasketGeneratorForm,
    NewStoreGeneratorForm,
    PostForm,
    PriceGeneratorForm,
    PromotionGeneratorForm,
)
from .models import Post, Rubric

logger = logging.getLogger(__name__)


class PostListView(StaffRequiredMixin, ListView):
    model = Post
    paginate_by = 30
    template_name = "posts/post_list.html"

    def get_queryset(self):
        queryset = Post.objects.select_related("rubric")
        status = self.request.GET.get("status")
        rubric = self.request.GET.get("rubric")
        if status in Post.Status.values:
            queryset = queryset.filter(status=status)
        if rubric and rubric.isdigit():
            queryset = queryset.filter(rubric_id=rubric)
        return queryset

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            statuses=Post.Status.choices,
            rubrics=Rubric.objects.all(),
            current_status=self.request.GET.get("status", ""),
            current_rubric=self.request.GET.get("rubric", ""),
            **kwargs,
        )


class PostEditView(StaffRequiredMixin, View):
    """Create (pk=None) or edit a post. Two submit buttons: save as draft / schedule."""

    template_name = "posts/post_form.html"

    def get_post(self, pk):
        if pk is None:
            return Post(created_by=self.request.user)
        post = get_object_or_404(Post, pk=pk)
        if not post.is_editable:
            raise Http404("Published posts cannot be edited")
        return post

    def get(self, request, pk=None):
        post = self.get_post(pk)
        initial = {}
        if pk is None and request.GET.get("rubric"):
            initial["rubric"] = request.GET["rubric"]
        return render(request, self.template_name, {"form": PostForm(instance=post, initial=initial), "post": post})

    def post(self, request, pk=None):
        post = self.get_post(pk)
        action = PostForm.ACTION_SCHEDULE if "schedule" in request.POST else PostForm.ACTION_DRAFT
        form = PostForm(request.POST, request.FILES, instance=post, action=action)
        if form.is_valid():
            with transaction.atomic():
                # The transaction takes SQLite's write lock at once (transaction_mode=IMMEDIATE),
                # so the worker cannot claim the post between this check and the save.
                if pk is not None and not Post.objects.filter(pk=pk, status__in=[
                    Post.Status.DRAFT, Post.Status.SCHEDULED, Post.Status.FAILED,
                ]).exists():
                    messages.error(request, _("Post allaqachon yuborilmoqda yoki chop etilgan — o'zgartirish saqlanmadi."))
                    return redirect("posts:detail", pk=pk)
                post = form.save()
            if action == PostForm.ACTION_SCHEDULE:
                messages.success(request, _("Post rejalashtirildi."))
            else:
                messages.success(request, _("Qoralama saqlandi."))
            return redirect("posts:detail", pk=post.pk)
        return render(request, self.template_name, {"form": form, "post": post})


class PostPreviewView(StaffRequiredMixin, View):
    """Live preview for the post form: returns the exact Telegram HTML and its length."""

    def post(self, request):
        instance = None
        if request.POST.get("post_id", "").isdigit():
            instance = Post.objects.filter(pk=request.POST["post_id"]).first()
        form = PostForm(request.POST, request.FILES, instance=instance)
        form.is_valid()  # fills cleaned_data; errors are reported below
        # The browser tells us whether a photo is chosen (the file itself is not uploaded for a preview).
        has_photo = request.POST.get("has_photo") == "1"
        html = form.message_html() if "text" in form.cleaned_data else ""
        tag_errors = telegram_html.find_tag_errors(telegram_html.sanitize(request.POST.get("text", "")))
        errors = [_("Teglar noto'g'ri yopilgan: %s") % ", ".join(tag_errors)] if tag_errors else []
        return JsonResponse({
            "html": html,
            "length": telegram_html.visible_length(html),
            "limit": telegram_html.limit_for(has_photo),
            "hashtags": form.hashtags_from_data(),
            "errors": errors,
        })


class PostDetailView(StaffRequiredMixin, DetailView):
    model = Post
    template_name = "posts/post_detail.html"

    def get_queryset(self):
        return Post.objects.select_related("rubric", "created_by").prefetch_related("comments")


class PostDeleteView(StaffRequiredMixin, View):
    def post(self, request, pk):
        post = get_object_or_404(Post, pk=pk, status__in=[Post.Status.DRAFT, Post.Status.FAILED])
        post.delete()
        messages.success(request, _("Post o'chirildi."))
        return redirect("posts:list")


class PostSendTestView(StaffRequiredMixin, View):
    """Bonus: send the post to the operator's private chat to see it in real Telegram."""

    def post(self, request, pk):
        post = get_object_or_404(Post, pk=pk)
        try:
            telegram.send_test_message(telegram.outgoing_from_post(post))
        except Exception as exc:  # show any Telegram/config error to the operator
            logger.warning("Test send failed for post %s: %s", post.pk, exc)
            messages.error(request, _("Test xabar yuborilmadi: %s") % exc)
        else:
            messages.success(request, _("Test xabar shaxsiy chatingizga yuborildi."))
        return redirect("posts:detail", pk=pk)


class PostDisableCommentsView(StaffRequiredMixin, View):
    """
    Turn comments OFF for an already published post. The worker then deletes the post's
    copy in the discussion group, which removes the comment thread (see README).
    Turning comments back ON after publishing is not possible via the Bot API.
    """

    def post(self, request, pk):
        updated = Post.objects.filter(pk=pk, status=Post.Status.PUBLISHED, comments_enabled=True).update(
            comments_enabled=False
        )
        if updated:
            messages.success(request, _("Izohlar o'chiriladi (worker bir necha soniyada bajaradi)."))
        return redirect("posts:detail", pk=pk)


# ---------------------------------------------------------------- Generators


class GeneratorPageView(StaffRequiredMixin, View):
    def get(self, request):
        return render(request, "posts/generate.html", {
            "promotion_form": PromotionGeneratorForm(),
            "price_form": PriceGeneratorForm(),
            "basket_form": BasketGeneratorForm(),
            "new_store_form": NewStoreGeneratorForm(),
        })


class BaseGenerateView(StaffRequiredMixin, View):
    """POST a generator form -> create a draft -> open it in the editor."""

    form_class = None

    def generate(self, data: dict, user) -> Post:
        raise NotImplementedError

    def post(self, request):
        form = self.form_class(request.POST)
        if not form.is_valid():
            messages.error(request, _("Generator ma'lumotlari noto'g'ri: %s") % form.errors.as_text())
            return redirect("posts:generate")
        data = dict(form.cleaned_data)
        data["language"] = data.get("language") or Post.Language.UZ
        try:
            post = self.generate(data, request.user)
        except generators.NothingToGenerate as exc:
            messages.warning(request, str(exc))
            return redirect(request.META.get("HTTP_REFERER") or "posts:generate")
        messages.success(request, _("Qoralama yaratildi. Matnni tekshirib, rejalashtiring."))
        return redirect("posts:edit", pk=post.pk)


class GeneratePromotionView(BaseGenerateView):
    form_class = PromotionGeneratorForm

    def generate(self, data, user):
        return generators.promotion_post(city=data.get("city"), store=data.get("store"),
                                         language=data["language"], user=user)


class GeneratePriceView(BaseGenerateView):
    form_class = PriceGeneratorForm

    def generate(self, data, user):
        return generators.price_post(data["product"], city=data.get("city"), language=data["language"],
                                     user=user, with_chart=data.get("with_chart", True))


class GenerateBasketView(BaseGenerateView):
    form_class = BasketGeneratorForm

    def generate(self, data, user):
        return generators.basket_post(data["basket"], city=data.get("city"), language=data["language"], user=user)


class GenerateNewStoreView(BaseGenerateView):
    form_class = NewStoreGeneratorForm

    def generate(self, data, user):
        return generators.new_store_post(data["store"], language=data["language"], user=user)

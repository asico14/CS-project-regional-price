from datetime import timedelta

from django import forms
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from baskets.models import Basket
from catalog.models import City, Product, Store
from core.forms import BootstrapFormMixin

from . import telegram_html
from .hashtags import build_hashtags
from .models import Post

# A post scheduled a little in the past is fine ("publish now"); more is probably a typo.
PAST_TOLERANCE = timedelta(minutes=5)


class PostForm(BootstrapFormMixin, forms.ModelForm):
    ACTION_DRAFT = "draft"
    ACTION_SCHEDULE = "schedule"

    scheduled_at = forms.DateTimeField(
        label=gettext_lazy("Chop etish vaqti (Toshkent vaqti)"),
        required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"],
    )

    class Meta:
        model = Post
        fields = [
            "rubric", "language", "text", "photo", "products", "stores", "cities",
            "extra_hashtags", "comments_enabled", "scheduled_at",
        ]
        widgets = {"text": forms.Textarea(attrs={"rows": 12})}

    def __init__(self, *args, action=ACTION_DRAFT, **kwargs):
        self.action = action
        super().__init__(*args, **kwargs)
        self.fields["stores"].queryset = Store.objects.select_related("city")
        self.fields["products"].queryset = Product.objects.all()
        self.fields["cities"].queryset = City.objects.all()
        for name in ("products", "stores", "cities"):
            self.fields[name].widget.attrs["class"] = "form-select searchable"
        if self.instance.scheduled_at:
            self.initial["scheduled_at"] = timezone.localtime(self.instance.scheduled_at)

    # -- helpers used by clean() and by the live preview -------------------------
    def hashtags_from_data(self) -> list[str]:
        """Hashtags computed from the submitted (not yet saved) form data."""
        data = self.cleaned_data
        rubric = data.get("rubric")
        city_tags = [c.hashtag for c in data.get("cities") or []]
        city_tags += [s.city.hashtag for s in data.get("stores") or []]
        return build_hashtags(rubric.hashtag if rubric else "", city_tags, data.get("extra_hashtags", ""))

    def has_photo(self) -> bool:
        photo = self.cleaned_data.get("photo")
        # photo is False when the "clear" checkbox was ticked, None/"" when nothing is set.
        return bool(photo)

    def message_html(self) -> str:
        return telegram_html.compose_message(self.cleaned_data.get("text", ""), self.hashtags_from_data())

    def clean(self):
        cleaned = super().clean()
        text = cleaned.get("text", "")

        tag_errors = telegram_html.find_tag_errors(telegram_html.sanitize(text))
        if tag_errors:
            self.add_error("text", _("Teglar noto'g'ri yopilgan: %s") % ", ".join(tag_errors))

        if "text" in cleaned:
            length = telegram_html.visible_length(self.message_html())
            limit = telegram_html.limit_for(self.has_photo())
            if length > limit:
                kind = _("rasm izohi") if self.has_photo() else _("matnli xabar")
                self.add_error(
                    "text",
                    _("Juda uzun: %(length)s belgi (heshteglar bilan). Telegram %(kind)s uchun chegara — %(limit)s.")
                    % {"length": length, "kind": kind, "limit": limit},
                )

        if self.action == self.ACTION_SCHEDULE:
            scheduled_at = cleaned.get("scheduled_at")
            if not scheduled_at:
                self.add_error("scheduled_at", _("Rejalashtirish uchun vaqtni kiriting."))
            elif scheduled_at < timezone.now() - PAST_TOLERANCE:
                self.add_error("scheduled_at", _("Bu vaqt allaqachon o'tib ketgan."))
        return cleaned

    def save(self, commit=True):
        post = super().save(commit=False)
        if self.action == self.ACTION_SCHEDULE:
            post.status = Post.Status.SCHEDULED
            post.error_message = ""  # a failed post that is rescheduled starts clean
        else:
            post.status = Post.Status.DRAFT
        if commit:
            post.save()
            self.save_m2m()
        return post


class PromotionGeneratorForm(BootstrapFormMixin, forms.Form):
    city = forms.ModelChoiceField(City.objects.all(), required=False, label=gettext_lazy("Shahar"),
                                  empty_label=gettext_lazy("Barcha shaharlar"))
    store = forms.ModelChoiceField(Store.objects.filter(is_active=True), required=False,
                                   label=gettext_lazy("yoki do'kon"), empty_label="—")
    language = forms.ChoiceField(choices=Post.Language.choices, required=False, label=gettext_lazy("Til"))


class PriceGeneratorForm(BootstrapFormMixin, forms.Form):
    product = forms.ModelChoiceField(Product.objects.all(), label=gettext_lazy("Mahsulot"))
    city = forms.ModelChoiceField(City.objects.all(), required=False, label=gettext_lazy("Shahar"),
                                  empty_label=gettext_lazy("Barcha shaharlar"))
    with_chart = forms.BooleanField(required=False, initial=True, label=gettext_lazy("Narx grafigi rasmini qo'shish"))
    language = forms.ChoiceField(choices=Post.Language.choices, required=False, label=gettext_lazy("Til"))


class BasketGeneratorForm(BootstrapFormMixin, forms.Form):
    basket = forms.ModelChoiceField(Basket.objects.all(), label=gettext_lazy("Savat"))
    city = forms.ModelChoiceField(City.objects.all(), required=False, label=gettext_lazy("Shahar"),
                                  empty_label=gettext_lazy("Barcha shaharlar"))
    language = forms.ChoiceField(choices=Post.Language.choices, required=False, label=gettext_lazy("Til"))


class NewStoreGeneratorForm(BootstrapFormMixin, forms.Form):
    store = forms.ModelChoiceField(Store.objects.filter(is_new=True, is_active=True), label=gettext_lazy("Yangi do'kon"))
    language = forms.ChoiceField(choices=Post.Language.choices, required=False, label=gettext_lazy("Til"))

from django import forms
from django.utils.translation import gettext_lazy as _

from core.forms import BootstrapFormMixin

from .models import Category, City, Price, Product, Store


class ProductForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = ["name", "name_ru", "category", "unit", "brand", "description", "photo"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class StoreForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Store
        fields = ["name", "city", "address", "map_url", "latitude", "longitude", "opened_on", "is_new", "is_active"]
        widgets = {"opened_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class PriceForm(BootstrapFormMixin, forms.ModelForm):
    """Fast single price entry. Validation rules live in Price.clean()."""

    class Meta:
        model = Price
        fields = ["store", "product", "price", "is_promotion", "old_price", "promo_start", "promo_end"]
        widgets = {
            "price": forms.NumberInput(attrs={"min": 1, "step": 1, "inputmode": "numeric"}),
            "old_price": forms.NumberInput(attrs={"min": 1, "step": 1, "inputmode": "numeric"}),
            "promo_start": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "promo_end": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["store"].queryset = Store.objects.filter(is_active=True).select_related("city")
        self.fields["product"].queryset = Product.objects.all()
        for name in ("store", "product"):
            self.fields[name].widget.attrs["class"] = "form-select searchable"


class ProductFilterForm(forms.Form):
    q = forms.CharField(required=False, label=_("Qidirish"))
    category = forms.ModelChoiceField(Category.objects.all(), required=False, label=_("Kategoriya"))


class StoreFilterForm(forms.Form):
    city = forms.ModelChoiceField(City.objects.all(), required=False, label=_("Shahar"))


class PriceImportForm(BootstrapFormMixin, forms.Form):
    file = forms.FileField(
        label=_("CSV fayl"),
        help_text=_("Ustunlar: product_id, store_id, price, old_price, promo_start, promo_end (YYYY-MM-DD). "
                    "Excel faylni \"CSV UTF-8\" formatida saqlang."),
    )

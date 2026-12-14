from django import forms
from django.utils.translation import gettext_lazy as _

from catalog.models import City
from core.forms import BootstrapFormMixin

from .models import Basket, BasketItem


class BasketForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Basket
        fields = ["name", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class BasketItemForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = BasketItem
        fields = ["product", "quantity"]


BasketItemFormSet = forms.inlineformset_factory(
    Basket, BasketItem, form=BasketItemForm, extra=3, can_delete=True, min_num=1, validate_min=True
)


class CityChoiceForm(BootstrapFormMixin, forms.Form):
    city = forms.ModelChoiceField(City.objects.all(), required=False, label=_("Shahar"),
                                  empty_label=_("Barcha shaharlar"))

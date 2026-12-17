from django import forms

from core.forms import FriendlyChoicesMixin
from django.utils.translation import gettext_lazy as _

from .models import Store


class StoreForm(FriendlyChoicesMixin, forms.ModelForm):
    class Meta:
        model = Store
        fields = ["name", "city", "district", "address", "is_active"]
        labels = {
            "name": _("Name"),
            "city": _("City"),
            "district": _("District"),
            "address": _("Address"),
            "is_active": _("Active"),
        }
        help_texts = {
            "district": _("Optional. Must be a district of the chosen city."),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["district"].queryset = self.fields[
            "district"
        ].queryset.select_related("city")

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

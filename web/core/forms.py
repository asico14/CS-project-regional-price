from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.utils.translation import gettext_lazy as _


class LoginForm(AuthenticationForm):
    """Django's login form with labels from this project's translations
    (Django itself has no Uzbek text for "Username")."""

    username = forms.CharField(
        label=_("Username"),
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )
    password = forms.CharField(
        label=_("Password"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.label_suffix = ""  # "Parol", not "Parol:"


EMPTY_CHOICE = "---------"


class FriendlyChoicesMixin:
    """Dropdowns start with "— choose —" instead of Django's "---------"."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")  # "Name", not "Name:"
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, forms.ModelChoiceField):
                if field.empty_label == EMPTY_CHOICE:
                    field.empty_label = _("— choose —")
            elif isinstance(field, forms.ChoiceField):
                field.choices = [
                    ("", _("— choose —")) if value == "" and label == EMPTY_CHOICE
                    else (value, label)
                    for value, label in field.choices
                ]

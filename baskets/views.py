from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import ListView

from core.mixins import StaffRequiredMixin

from .comparison import compare_basket
from .forms import BasketForm, BasketItemFormSet, CityChoiceForm
from .models import Basket


class BasketListView(StaffRequiredMixin, ListView):
    model = Basket
    template_name = "baskets/basket_list.html"

    def get_queryset(self):
        return Basket.objects.prefetch_related("items__product")


class BasketEditView(StaffRequiredMixin, View):
    """Create (pk=None) or edit a basket together with its items (inline formset)."""

    template_name = "baskets/basket_form.html"

    def get_basket(self, pk):
        return get_object_or_404(Basket, pk=pk) if pk else Basket()

    def get(self, request, pk=None):
        basket = self.get_basket(pk)
        return self.render(request, BasketForm(instance=basket), BasketItemFormSet(instance=basket), basket)

    def post(self, request, pk=None):
        basket = self.get_basket(pk)
        form = BasketForm(request.POST, instance=basket)
        formset = BasketItemFormSet(request.POST, instance=basket)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                basket = form.save()
                formset.instance = basket
                formset.save()
            messages.success(request, _("Savat saqlandi."))
            return redirect("baskets:compare", pk=basket.pk)
        return self.render(request, form, formset, basket)

    def render(self, request, form, formset, basket):
        return render(request, self.template_name, {"form": form, "formset": formset, "basket": basket})


class BasketCompareView(StaffRequiredMixin, View):
    template_name = "baskets/basket_compare.html"

    def get(self, request, pk):
        basket = get_object_or_404(Basket, pk=pk)
        city_form = CityChoiceForm(request.GET or None)
        city = city_form.cleaned_data["city"] if city_form.is_valid() else None
        results = compare_basket(basket, city=city)
        return render(request, self.template_name, {
            "basket": basket,
            "city_form": city_form,
            "city": city,
            "results": results,
            "items": basket.items.select_related("product"),
        })

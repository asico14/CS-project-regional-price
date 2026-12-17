from django.contrib import messages
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.generic import ListView

from core.permissions import StaffRequiredMixin, staff_required
from locations.models import City

from .forms import BasketForm, BasketItemFormSet
from .models import Basket
from .services import compare_basket


class BasketListView(StaffRequiredMixin, ListView):
    model = Basket
    template_name = "baskets/basket_list.html"
    queryset = Basket.objects.annotate(item_count=Count("items"))

    def get_context_data(self, **kwargs):
        """Each basket with a few product photos and where it is cheapest
        (in the city picked in the header)."""
        from catalog.shop import current_city

        context = super().get_context_data(**kwargs)
        city = current_city(self.request)
        for basket in context["basket_list"]:
            basket.photos = [item.product for item in basket.items.select_related("product")
                             if item.product.image][:4]
            basket.best = compare_basket(basket, city).best if basket.item_count else None
        context["city"] = city
        return context


@staff_required
def basket_edit(request, pk=None):
    """Create or edit a basket together with its products (inline formset)."""
    basket = get_object_or_404(Basket, pk=pk) if pk else Basket()
    form = BasketForm(request.POST or None, instance=basket)
    formset = BasketItemFormSet(request.POST or None, instance=basket)
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            if basket.pk is None:
                form.instance.created_by = request.user
            basket = form.save()
            formset.instance = basket
            formset.save()
        messages.success(request, _("Basket “%(basket)s” saved.") % {"basket": basket})
        return redirect("baskets:basket_compare", pk=basket.pk)
    return render(request, "baskets/basket_form.html", {
        "form": form,
        "formset": formset,
        "basket": basket if basket.pk else None,
    })


@staff_required
def basket_compare(request, pk):
    """Ranking of the stores by the cost of the whole basket."""
    basket = get_object_or_404(Basket, pk=pk)
    city = None
    city_slug = request.GET.get("city", "")
    if city_slug:
        city = get_object_or_404(City, slug=city_slug)
    comparison = compare_basket(basket, city=city)
    return render(request, "baskets/basket_compare.html", {
        "basket": basket,
        "comparison": comparison,
        "items": basket.items.select_related("product"),
        "cities": City.objects.all(),
        "selected_city": city_slug,
        "city": city,
    })


@staff_required
def add_to_basket(request):
    """The "add to basket" button on product cards and pages (POST).

    Adds the product to the chosen basket, or to the one used last, or to
    a new "Mening savatim" basket. Adding a product that is already in the
    basket raises its quantity.
    """
    from decimal import Decimal, InvalidOperation

    from django.urls import reverse
    from django.utils.http import url_has_allowed_host_and_scheme

    from catalog.models import Product

    from .models import BasketItem

    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}):
        target = reverse("catalog:product_list")
    if request.method != "POST":
        return redirect(target)
    product = get_object_or_404(Product, pk=request.POST.get("product"))
    try:
        quantity = Decimal(request.POST.get("quantity") or "1")
    except InvalidOperation:
        quantity = Decimal("1")
    if quantity <= 0:
        quantity = Decimal("1")
    basket_id = request.POST.get("basket") or request.session.get("basket_id")
    basket = Basket.objects.filter(pk=basket_id, is_active=True).first() if basket_id else None
    if basket is None:
        basket = Basket.objects.filter(is_active=True).order_by("-updated_at").first()
    if basket is None:
        basket = Basket.objects.create(name=_("My basket"), created_by=request.user)
    with transaction.atomic():
        item, created = BasketItem.objects.get_or_create(
            basket=basket, product=product, defaults={"quantity": quantity}
        )
        if not created:
            item.quantity += quantity
            item.save(update_fields=["quantity"])
        basket.save(update_fields=["updated_at"])
    request.session["basket_id"] = basket.pk
    messages.success(request, _("“%(product)s” added to the basket “%(basket)s”.")
                     % {"product": product.name, "basket": basket.name})
    return redirect(target)

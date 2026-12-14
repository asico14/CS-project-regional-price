from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.db.models import Q
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from core.mixins import StaffRequiredMixin

from .forms import PriceForm, PriceImportForm, ProductFilterForm, ProductForm, StoreFilterForm, StoreForm
from .importer import TEMPLATE_HEADER, import_prices
from .models import Price, Product, Store
from .services import current_prices, price_history_series

# ---------------------------------------------------------------- Products


class ProductListView(StaffRequiredMixin, ListView):
    model = Product
    paginate_by = 25
    template_name = "catalog/product_list.html"

    def get_queryset(self):
        queryset = Product.objects.select_related("category")
        self.filter_form = ProductFilterForm(self.request.GET or None)
        if self.filter_form.is_valid():
            q = self.filter_form.cleaned_data["q"]
            category = self.filter_form.cleaned_data["category"]
            if q:
                queryset = queryset.filter(Q(name__icontains=q) | Q(name_ru__icontains=q) | Q(brand__icontains=q))
            if category:
                queryset = queryset.filter(category=category)
        return queryset.order_by("name")

    def get_context_data(self, **kwargs):
        return super().get_context_data(filter_form=self.filter_form, **kwargs)


class ProductCreateView(StaffRequiredMixin, CreateView):
    model = Product
    form_class = ProductForm
    template_name = "catalog/form.html"
    extra_context = {"title": gettext_lazy("Yangi mahsulot")}

    def form_valid(self, form):
        messages.success(self.request, _("Mahsulot saqlandi."))
        return super().form_valid(form)


class ProductUpdateView(ProductCreateView, UpdateView):
    extra_context = {"title": gettext_lazy("Mahsulotni tahrirlash")}


class ProductDetailView(StaffRequiredMixin, DetailView):
    model = Product
    template_name = "catalog/product_detail.html"

    def get_context_data(self, **kwargs):
        prices = current_prices(self.object)
        cheapest = prices[0].price if prices else None
        return super().get_context_data(
            prices=prices,
            cheapest=cheapest,
            history=self.object.prices.select_related("store", "store__city", "created_by")[:100],
            chart_data=price_history_series(self.object),
            **kwargs,
        )


# ---------------------------------------------------------------- Stores


class StoreListView(StaffRequiredMixin, ListView):
    model = Store
    template_name = "catalog/store_list.html"

    def get_queryset(self):
        queryset = Store.objects.select_related("city")
        self.filter_form = StoreFilterForm(self.request.GET or None)
        if self.filter_form.is_valid() and self.filter_form.cleaned_data["city"]:
            queryset = queryset.filter(city=self.filter_form.cleaned_data["city"])
        return queryset

    def get_context_data(self, **kwargs):
        return super().get_context_data(filter_form=self.filter_form, **kwargs)


class StoreCreateView(StaffRequiredMixin, CreateView):
    model = Store
    form_class = StoreForm
    template_name = "catalog/form.html"
    success_url = reverse_lazy("catalog:store_list")
    extra_context = {"title": gettext_lazy("Yangi do'kon")}

    def form_valid(self, form):
        messages.success(self.request, _("Do'kon saqlandi."))
        return super().form_valid(form)


class StoreUpdateView(StoreCreateView, UpdateView):
    extra_context = {"title": gettext_lazy("Do'konni tahrirlash")}


# ---------------------------------------------------------------- Prices


class PriceEntryView(StaffRequiredMixin, View):
    """
    Fast price entry. Designed for many entries in a row:
    * the last used store stays selected (remembered in the session);
    * after saving, the cursor jumps back to the product field;
    * the current price in the chosen store is shown as a hint;
    * the last entries are listed below so mistakes are noticed at once.
    """

    template_name = "catalog/price_entry.html"
    SESSION_KEY = "price_entry_store"

    def get(self, request):
        initial = {"store": request.session.get(self.SESSION_KEY)}
        if request.GET.get("product"):
            initial["product"] = request.GET["product"]
        return self.render(request, PriceForm(initial=initial))

    def post(self, request):
        form = PriceForm(request.POST)
        if form.is_valid():
            price = form.save(commit=False)
            price.created_by = request.user
            price.save()
            request.session[self.SESSION_KEY] = price.store_id
            messages.success(
                request,
                _("Saqlandi: %(product)s — %(price)s so'm (%(store)s)")
                % {"product": price.product, "price": price.price, "store": price.store},
            )
            return redirect("catalog:price_entry")
        return self.render(request, form)

    def render(self, request, form):
        recent = Price.objects.filter(created_by=request.user).select_related("product", "store", "store__city")[:15]
        return render(request, self.template_name, {"form": form, "recent": recent})


class CurrentPriceView(StaffRequiredMixin, View):
    """JSON hint for the price entry form: latest price of a product in a store."""

    def get(self, request):
        latest = (
            Price.objects.filter(product_id=request.GET.get("product") or 0, store_id=request.GET.get("store") or 0)
            .order_by("-recorded_at", "-id")
            .first()
        )
        if latest is None:
            return JsonResponse({"found": False})
        return JsonResponse(
            {"found": True, "price": latest.price, "is_promotion": latest.is_promotion,
             "recorded_at": latest.recorded_at.isoformat(), "unit": latest.product.get_unit_display()}
        )


class StorePriceSheetView(StaffRequiredMixin, View):
    """
    Price sheet for ONE store: every product in a row with its current price and an
    input for the new one. The operator walks through a store and types only the
    prices that changed; empty inputs are ignored.
    """

    template_name = "catalog/price_sheet.html"

    def get(self, request, store_pk):
        store = get_object_or_404(Store, pk=store_pk, is_active=True)
        return render(request, self.template_name, self.context(store))

    def post(self, request, store_pk):
        store = get_object_or_404(Store, pk=store_pk, is_active=True)
        products = Product.objects.in_bulk()
        new_prices, errors = [], []
        for key, value in request.POST.items():
            product_id = key.removeprefix("price_")
            if not key.startswith("price_") or not product_id.isdigit() or not value.strip():
                continue
            product = products.get(int(product_id))
            if product is None:
                continue
            cleaned = value.strip().replace(" ", "")
            if not cleaned.isdigit() or int(cleaned) <= 0:
                errors.append(_("%(product)s: noto'g'ri narx \"%(value)s\"") % {"product": product, "value": value})
                continue
            new_prices.append(Price(product=product, store=store, price=int(cleaned), created_by=request.user))
        if errors:
            for error in errors:
                messages.error(request, error)
            return render(request, self.template_name, self.context(store, posted=request.POST))
        with transaction.atomic():
            Price.objects.bulk_create(new_prices)
        messages.success(request, _("%(count)s ta narx saqlandi (%(store)s).") % {"count": len(new_prices), "store": store})
        return redirect("catalog:price_sheet", store_pk=store.pk)

    def context(self, store, posted=None):
        latest = {p.product_id: p for p in Price.objects.latest_per_store().filter(store=store)}
        rows = [
            {"product": product, "current": latest.get(product.pk),
             "posted": (posted or {}).get(f"price_{product.pk}", "")}
            for product in Product.objects.select_related("category").order_by("category__name", "name")
        ]
        return {"store": store, "rows": rows, "stores": Store.objects.filter(is_active=True).select_related("city")}


class StorePriceSheetPickView(StaffRequiredMixin, View):
    def get(self, request):
        if request.GET.get("store"):
            return redirect("catalog:price_sheet", store_pk=request.GET["store"])
        return redirect("catalog:price_entry")


class PriceImportView(StaffRequiredMixin, View):
    template_name = "catalog/price_import.html"

    def get(self, request):
        if "template" in request.GET:
            response = HttpResponse(TEMPLATE_HEADER, content_type="text/csv")
            response["Content-Disposition"] = 'attachment; filename="prices_template.csv"'
            return response
        return render(request, self.template_name, self.context(PriceImportForm()))

    def post(self, request):
        form = PriceImportForm(request.POST, request.FILES)
        result = None
        if form.is_valid():
            try:
                text = form.cleaned_data["file"].read().decode("utf-8")
            except UnicodeDecodeError:
                form.add_error("file", _("Fayl UTF-8 kodlashda bo'lishi kerak."))
            else:
                result = import_prices(text, request.user)
                if result.ok:
                    messages.success(request, _("%s ta narx import qilindi.") % len(result.rows))
                    return redirect(reverse("catalog:price_import"))
        return render(request, self.template_name, self.context(form, result))

    @staticmethod
    def context(form, result=None):
        return {
            "form": form,
            "result": result,
            "products": Product.objects.order_by("pk"),
            "stores": Store.objects.filter(is_active=True).select_related("city").order_by("pk"),
        }

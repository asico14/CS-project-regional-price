from django.urls import path

from . import views

app_name = "catalog"
urlpatterns = [
    path("products/", views.ProductListView.as_view(), name="product_list"),
    path("products/new/", views.ProductCreateView.as_view(), name="product_create"),
    path("products/<int:pk>/", views.ProductDetailView.as_view(), name="product_detail"),
    path("products/<int:pk>/edit/", views.ProductUpdateView.as_view(), name="product_edit"),
    path("stores/", views.StoreListView.as_view(), name="store_list"),
    path("stores/new/", views.StoreCreateView.as_view(), name="store_create"),
    path("stores/<int:pk>/edit/", views.StoreUpdateView.as_view(), name="store_edit"),
    path("prices/new/", views.PriceEntryView.as_view(), name="price_entry"),
    path("prices/current/", views.CurrentPriceView.as_view(), name="current_price"),
    path("prices/sheet/", views.StorePriceSheetPickView.as_view(), name="price_sheet_pick"),
    path("prices/sheet/<int:store_pk>/", views.StorePriceSheetView.as_view(), name="price_sheet"),
    path("prices/import/", views.PriceImportView.as_view(), name="price_import"),
]

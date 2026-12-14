from django.contrib import admin

from .models import Category, City, Price, Product, Store


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ("name", "name_ru", "hashtag")
    search_fields = ("name", "hashtag")


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "address", "is_new", "is_active", "opened_on")
    list_filter = ("city", "is_new", "is_active")
    search_fields = ("name", "address")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "name_ru")
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "brand", "category", "unit")
    list_filter = ("category", "unit")
    search_fields = ("name", "name_ru", "brand")


@admin.register(Price)
class PriceAdmin(admin.ModelAdmin):
    list_display = ("product", "store", "price", "is_promotion", "old_price", "recorded_at", "created_by")
    list_filter = ("is_promotion", "store__city", "store")
    search_fields = ("product__name", "store__name")
    autocomplete_fields = ("product", "store")
    date_hierarchy = "recorded_at"

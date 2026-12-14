from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
    path("", include("core.urls")),
    path("catalog/", include("catalog.urls")),
    path("baskets/", include("baskets.urls")),
    path("posts/", include("posts.urls")),
]

# Uploaded photos. Served by Django: fine for one operator on a small server.
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

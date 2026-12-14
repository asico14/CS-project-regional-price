from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
    path("", include("core.urls")),
    path("catalog/", include("catalog.urls")),
    path("baskets/", include("baskets.urls")),
    path("posts/", include("posts.urls")),
]

# Uploaded photos and generated charts. Served by Django itself (also with DEBUG=0):
# good enough for one operator; a bigger setup would put nginx in front.
urlpatterns += [
    re_path(r"^%s(?P<path>.*)$" % settings.MEDIA_URL.lstrip("/"), serve, {"document_root": settings.MEDIA_ROOT}),
]

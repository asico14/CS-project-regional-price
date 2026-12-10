from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core.forms import LoginForm
from core.views import media

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
    path("login/", auth_views.LoginView.as_view(authentication_form=LoginForm),
         name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("catalog.urls")),
    path("", include("locations.urls")),
    path("", include("baskets.urls")),
    path("", include("posts.urls")),
    path("", include("core.urls")),
    # Uploaded post photos, for the editor's preview. Staff only, and served
    # with or without DEBUG: subscribers get the photos from Telegram.
    path(f"{settings.MEDIA_URL.strip('/')}/<path:path>", media, name="media"),
]

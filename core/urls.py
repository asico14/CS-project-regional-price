from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

# Not namespaced: "login", "logout" and "dashboard" are used by settings.LOGIN_URL etc.
urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("login/", auth_views.LoginView.as_view(template_name="core/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
]

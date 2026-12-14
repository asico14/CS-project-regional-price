from django.urls import path

from . import views

app_name = "baskets"
urlpatterns = [
    path("", views.BasketListView.as_view(), name="list"),
    path("new/", views.BasketEditView.as_view(), name="create"),
    path("<int:pk>/edit/", views.BasketEditView.as_view(), name="edit"),
    path("<int:pk>/", views.BasketCompareView.as_view(), name="compare"),
]

from django.urls import path

from . import views

app_name = "posts"
urlpatterns = [
    path("", views.PostListView.as_view(), name="list"),
    path("new/", views.PostEditView.as_view(), name="create"),
    path("preview/", views.PostPreviewView.as_view(), name="preview"),
    path("<int:pk>/", views.PostDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.PostEditView.as_view(), name="edit"),
    path("<int:pk>/delete/", views.PostDeleteView.as_view(), name="delete"),
    path("<int:pk>/send-test/", views.PostSendTestView.as_view(), name="send_test"),
    path("<int:pk>/disable-comments/", views.PostDisableCommentsView.as_view(), name="disable_comments"),
    path("generate/", views.GeneratorPageView.as_view(), name="generate"),
    path("generate/promotion/", views.GeneratePromotionView.as_view(), name="generate_promotion"),
    path("generate/price/", views.GeneratePriceView.as_view(), name="generate_price"),
    path("generate/basket/", views.GenerateBasketView.as_view(), name="generate_basket"),
    path("generate/new-store/", views.GenerateNewStoreView.as_view(), name="generate_new_store"),
]

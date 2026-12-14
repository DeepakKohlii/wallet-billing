from django.urls import path

from apps.accounts.views import LoginView, MeView, ProviderListView, RefreshView, RegisterView

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("token/refresh/", RefreshView.as_view(), name="token-refresh"),
    path("me/", MeView.as_view(), name="me"),
    path("providers/", ProviderListView.as_view(), name="providers"),
]

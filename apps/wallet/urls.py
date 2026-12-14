from django.urls import path

from apps.wallet.views import WalletTransactionListView, WalletView

urlpatterns = [
    path("", WalletView.as_view(), name="wallet"),
    path("transactions/", WalletTransactionListView.as_view(), name="wallet-transactions"),
]

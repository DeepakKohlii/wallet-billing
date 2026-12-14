import hmac

from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.wallet import services
from apps.wallet.models import Recharge, Wallet, WalletTransaction
from apps.wallet.serializers import (
    RechargeCallbackSerializer,
    RechargeSerializer,
    WalletSerializer,
    WalletTransactionSerializer,
)


class WalletView(generics.RetrieveAPIView):
    serializer_class = WalletSerializer

    def get_object(self):
        wallet, _ = Wallet.objects.get_or_create(user=self.request.user)
        return wallet


class WalletTransactionListView(generics.ListAPIView):
    serializer_class = WalletTransactionSerializer

    def get_queryset(self):
        return WalletTransaction.objects.filter(wallet__user=self.request.user)


class RechargeListCreateView(generics.ListCreateAPIView):
    serializer_class = RechargeSerializer

    def get_queryset(self):
        return Recharge.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.instance = services.initiate_recharge(
            self.request.user, serializer.validated_data["amount"]
        )


class RechargeCallbackView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @extend_schema(
        request=RechargeCallbackSerializer,
        responses=RechargeSerializer,
        parameters=[
            OpenApiParameter(
                "X-Webhook-Secret", OpenApiTypes.STR, OpenApiParameter.HEADER, required=True
            )
        ],
        description="Mock payment gateway callback. Safe to call multiple times.",
    )
    def post(self, request):
        secret = request.headers.get("X-Webhook-Secret", "")
        if not hmac.compare_digest(secret, settings.RECHARGE_WEBHOOK_SECRET):
            raise AuthenticationFailed("Invalid webhook secret.")

        serializer = RechargeCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recharge = services.process_recharge_callback(**serializer.validated_data)
        return Response(RechargeSerializer(recharge).data, status=status.HTTP_200_OK)

import hmac

from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema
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


IDEMPOTENCY_HEADER = OpenApiParameter(
    "Idempotency-Key",
    OpenApiTypes.STR,
    OpenApiParameter.HEADER,
    description="Optional. Retrying with the same key returns the original recharge "
    "instead of creating a new one.",
)


class RechargeListCreateView(generics.ListCreateAPIView):
    serializer_class = RechargeSerializer

    def get_queryset(self):
        return Recharge.objects.filter(user=self.request.user)

    @extend_schema(parameters=[IDEMPOTENCY_HEADER], responses={201: RechargeSerializer})
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = request.headers.get("Idempotency-Key", "").strip()[:64] or None
        recharge, created = services.initiate_recharge(
            request.user, serializer.validated_data["amount"], idempotency_key=key
        )
        return Response(
            RechargeSerializer(recharge).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class RechargeCallbackView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @extend_schema(
        request=RechargeCallbackSerializer,
        responses=RechargeSerializer,
        parameters=[
            OpenApiParameter(
                "X-Webhook-Secret",
                OpenApiTypes.STR,
                OpenApiParameter.HEADER,
                required=True,
                description=(
                    "Live demo server: `wallet-demo-webhook-secret`. "
                    "Local: `dev-webhook-secret`."
                ),
                examples=[
                    OpenApiExample("Live demo", value="wallet-demo-webhook-secret"),
                    OpenApiExample("Local", value="dev-webhook-secret"),
                ],
            )
        ],
        description=(
            "Mock payment gateway callback. Safe to call multiple times. "
            "Use the `reference` returned by initiate recharge, and the webhook secret below."
        ),
    )
    def post(self, request):
        secret = request.headers.get("X-Webhook-Secret", "")
        if not hmac.compare_digest(secret, settings.RECHARGE_WEBHOOK_SECRET):
            raise AuthenticationFailed("Invalid webhook secret.")

        serializer = RechargeCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recharge = services.process_recharge_callback(**serializer.validated_data)
        return Response(RechargeSerializer(recharge).data, status=status.HTTP_200_OK)

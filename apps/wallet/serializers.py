from decimal import Decimal

from rest_framework import serializers

from apps.wallet.models import Recharge, Wallet, WalletTransaction


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = ["balance", "updated_at"]


class WalletTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = WalletTransaction
        fields = ["id", "txn_type", "amount", "balance_after", "description", "created_at"]


class RechargeSerializer(serializers.ModelSerializer):
    expires_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = Recharge
        fields = [
            "id", "reference", "amount", "status", "created_at", "expires_at", "completed_at",
        ]
        read_only_fields = ["reference", "status", "created_at", "completed_at"]
        extra_kwargs = {
            "amount": {"min_value": Decimal("1"), "max_value": Decimal("100000")},
        }


class RechargeCallbackSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=64)
    status = serializers.ChoiceField(
        choices=[Recharge.Status.SUCCESS, Recharge.Status.FAILED]
    )

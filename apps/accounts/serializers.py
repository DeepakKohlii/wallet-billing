from decimal import Decimal

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.accounts.models import User

RATE_KWARGS = {"min_value": Decimal("1"), "max_value": Decimal("10000")}


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])

    class Meta:
        model = User
        fields = ["id", "username", "email", "password", "role", "per_minute_rate"]
        extra_kwargs = {"per_minute_rate": RATE_KWARGS}

    def validate(self, attrs):
        role = attrs.get("role", User.Role.USER)
        rate = attrs.get("per_minute_rate")
        if role == User.Role.PROVIDER and rate is None:
            raise serializers.ValidationError(
                {"per_minute_rate": "Providers must set a per-minute rate."}
            )
        if role == User.Role.USER and rate is not None:
            raise serializers.ValidationError(
                {"per_minute_rate": "Only providers can set a per-minute rate."}
            )
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "email", "role", "per_minute_rate"]
        read_only_fields = ["username", "role"]
        extra_kwargs = {"per_minute_rate": RATE_KWARGS}

    def validate_per_minute_rate(self, value):
        if not self.instance.is_provider:
            raise serializers.ValidationError("Only providers can set a per-minute rate.")
        if value is None:
            raise serializers.ValidationError("Providers must set a per-minute rate.")
        return value


class ProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "per_minute_rate"]

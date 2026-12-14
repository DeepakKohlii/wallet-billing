from rest_framework import serializers

from apps.consultations.models import Consultation


class ConsultationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Consultation
        fields = [
            "id",
            "user",
            "provider",
            "status",
            "per_minute_rate",
            "started_at",
            "ended_at",
            "ended_by",
            "end_reason",
            "billed_minutes",
            "total_billed",
            "duration_seconds",
            "created_at",
        ]
        read_only_fields = fields


class AssignSerializer(serializers.Serializer):
    provider_id = serializers.IntegerField()

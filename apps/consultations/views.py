from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.common.permissions import IsConsumer, IsProvider
from apps.consultations import services
from apps.consultations.models import Consultation
from apps.consultations.serializers import AssignSerializer, ConsultationSerializer


class ConsultationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    serializer_class = ConsultationSerializer
    queryset = Consultation.objects.all()

    def get_queryset(self):
        user = self.request.user
        return self.queryset.filter(Q(user=user) | Q(provider=user))

    def get_permissions(self):
        if self.action in ("create", "assign", "start"):
            return [IsConsumer()]
        if self.action == "accept":
            return [IsProvider()]
        return super().get_permissions()

    def _respond(self, consultation, code=status.HTTP_200_OK):
        return Response(ConsultationSerializer(consultation).data, status=code)

    @extend_schema(request=None, responses={201: ConsultationSerializer})
    def create(self, request):
        return self._respond(
            services.create_consultation(request.user), status.HTTP_201_CREATED
        )

    @extend_schema(request=AssignSerializer, responses=ConsultationSerializer)
    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        serializer = AssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._respond(
            services.assign(
                self.get_object(), request.user, serializer.validated_data["provider_id"]
            )
        )

    @extend_schema(request=None, responses=ConsultationSerializer)
    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        return self._respond(services.accept(self.get_object(), request.user))

    @extend_schema(request=None, responses=ConsultationSerializer)
    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return self._respond(services.start(self.get_object(), request.user))

    @extend_schema(request=None, responses=ConsultationSerializer)
    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        return self._respond(services.end(self.get_object(), request.user))

    @extend_schema(
        request=None,
        responses=ConsultationSerializer,
        description="Charge every fully elapsed minute that has not been billed yet. "
        "Safe to call repeatedly. Ends the session when the wallet cannot cover the "
        "next minute.",
    )
    @action(detail=True, methods=["post"])
    def bill(self, request, pk=None):
        return self._respond(services.bill(self.get_object()))

    @extend_schema(request=None, responses=ConsultationSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._respond(services.cancel(self.get_object(), request.user))

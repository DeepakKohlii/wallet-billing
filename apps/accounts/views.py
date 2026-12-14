from rest_framework import generics, permissions

from apps.accounts.models import User
from apps.accounts.serializers import ProviderSerializer, RegisterSerializer, UserSerializer


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    http_method_names = ["get", "patch"]

    def get_object(self):
        return self.request.user


class ProviderListView(generics.ListAPIView):
    serializer_class = ProviderSerializer
    queryset = User.objects.filter(role=User.Role.PROVIDER, is_active=True).order_by("id")

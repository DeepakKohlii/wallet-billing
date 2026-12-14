from rest_framework.permissions import BasePermission


class IsConsumer(BasePermission):
    message = "Only users can perform this action."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_consumer


class IsProvider(BasePermission):
    message = "Only providers can perform this action."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_provider

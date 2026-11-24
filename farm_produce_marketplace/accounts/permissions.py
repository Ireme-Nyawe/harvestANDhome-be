from rest_framework.permissions import BasePermission

from .models import User


class IsAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.role == User.Role.ADMIN)


class IsSeller(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.role == User.Role.SELLER)


class IsDeliverer(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.role == User.Role.DELIVERER)

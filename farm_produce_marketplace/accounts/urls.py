from django.urls import path
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

from . import views

urlpatterns = [
    path('register/', views.register),
    path('login/', TokenObtainPairView.as_view()),
    path('refresh/', TokenRefreshView.as_view()),
    path('me/', views.me),
    path('admin/users/', views.admin_users_by_role),
    path('admin/sellers/pending/', views.pending_sellers),
    path('admin/sellers/<uuid:user_id>/approve/', views.approve_seller),
    path('admin/sellers/<uuid:user_id>/status/', views.set_seller_status),
    path('deliverers/', views.deliverers),
]

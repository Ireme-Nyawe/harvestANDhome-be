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
    path('me/password/', views.change_my_password, name='account-change-my-password'),
    path('admin/users/', views.admin_users_by_role),
    path(
        'admin/users/<uuid:user_id>/password/',
        views.admin_reset_user_password,
        name='account-admin-reset-user-password',
    ),
    path('admin/sellers/pending/', views.pending_sellers),
    path('admin/sellers/<uuid:user_id>/approve/', views.approve_seller),
    path('admin/sellers/<uuid:user_id>/status/', views.set_seller_status),
    path('deliverers/', views.deliverers),
    path(
        'deliverers/<uuid:user_id>/password/',
        views.seller_reset_deliverer_password,
        name='account-seller-reset-deliverer-password',
    ),
]

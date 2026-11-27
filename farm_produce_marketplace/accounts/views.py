from django.core.mail import send_mail
from django.db import IntegrityError
from django.db.models import Prefetch
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from .models import User
from .permissions import IsAdmin, IsSeller
from .serializers import (
    AdminUsersByRoleSerializer,
    DelivererCreateSerializer,
    PasswordPairSerializer,
    RegisterSerializer,
    SelfPasswordChangeSerializer,
    SellerWithDeliverersSerializer,
    UserSerializer,
)


@extend_schema(
    request=RegisterSerializer,
    responses={201: UserSerializer},
    auth=[],
    operation_id='register_user',
    description=(
        'Public registration for buyers and sellers. Buyers are activated '
        'immediately; sellers remain inactive until an administrator approves them.'
    ),
)
@api_view(['POST'])
@permission_classes([AllowAny])
def register(request):
    serializer = RegisterSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    return Response(
        UserSerializer(user).data,
        status=status.HTTP_201_CREATED,
    )


@extend_schema(
    request=None,
    responses=UserSerializer,
    methods=['GET'],
)
@extend_schema(
    request=UserSerializer(partial=True),
    responses=UserSerializer,
    methods=['PATCH'],
)
@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated])
def me(request):
    if request.method == 'GET':
        return Response(UserSerializer(request.user).data)
    serializer = UserSerializer(request.user, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@extend_schema(
    request=SelfPasswordChangeSerializer,
    responses={204: None},
    description='Change your password after verifying your current password.',
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def change_my_password(request):
    serializer = SelfPasswordChangeSerializer(
        data=request.data,
        context={'user': request.user},
    )
    serializer.is_valid(raise_exception=True)
    request.user.set_password(serializer.validated_data['new_password'])
    request.user.save(update_fields=['password'])
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    request=PasswordPairSerializer,
    responses={204: None},
    description='Reset a seller or buyer password. Available to administrators.',
)
@api_view(['POST'])
@permission_classes([IsAdmin])
def admin_reset_user_password(request, user_id):
    user = User.objects.filter(
        id=user_id,
        role__in=(User.Role.SELLER, User.Role.BUYER),
    ).first()
    if user is None:
        return Response(
            {'detail': 'User not found.'},
            status=status.HTTP_404_NOT_FOUND,
        )
    return _reset_password(request, user)


@extend_schema(
    request=PasswordPairSerializer,
    responses={204: None},
    description='Reset the password of one of your deliverers.',
)
@api_view(['POST'])
@permission_classes([IsSeller])
def seller_reset_deliverer_password(request, user_id):
    user = User.objects.filter(
        id=user_id,
        role=User.Role.DELIVERER,
        seller=request.user,
    ).first()
    if user is None:
        return Response(
            {'detail': 'Deliverer not found.'},
            status=status.HTTP_404_NOT_FOUND,
        )
    return _reset_password(request, user)


def _reset_password(request, user):
    serializer = PasswordPairSerializer(
        data=request.data,
        context={'user': user},
    )
    serializer.is_valid(raise_exception=True)
    user.set_password(serializer.validated_data['new_password'])
    user.save(update_fields=['password'])
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    responses=AdminUsersByRoleSerializer,
    description="List buyers and sellers, with each seller's deliverers nested below them.",
)
@api_view(['GET'])
@permission_classes([IsAdmin])
def admin_users_by_role(request):
    sellers = (
        User.objects.filter(role=User.Role.SELLER)
        .prefetch_related(
            Prefetch(
                'deliverers',
                queryset=User.objects.filter(
                    role=User.Role.DELIVERER,
                ).order_by('email'),
            )
        )
        .order_by('email')
    )
    buyers = User.objects.filter(role=User.Role.BUYER).order_by('email')
    return Response(
        {
            'sellers': SellerWithDeliverersSerializer(sellers, many=True).data,
            'buyers': UserSerializer(buyers, many=True).data,
        }
    )


@extend_schema(responses=UserSerializer(many=True))
@api_view(['GET'])
@permission_classes([IsAdmin])
def pending_sellers(request):
    users = User.objects.filter(
        role=User.Role.SELLER,
        status__in=(User.Status.INACTIVE, User.Status.PENDING_APPROVAL),
    )
    return Response(UserSerializer(users, many=True).data)


@extend_schema(request=None, responses=UserSerializer)
@api_view(['POST'])
@permission_classes([IsAdmin])
def approve_seller(request, user_id):
    try:
        user = User.objects.get(id=user_id, role=User.Role.SELLER)
    except User.DoesNotExist:
        return Response({'detail': 'Seller not found.'}, status=404)
    user.status = User.Status.ACTIVE
    user.is_active = True
    user.save(update_fields=['status', 'is_active'])
    send_mail(
        'Your seller account was approved',
        'Your seller account is now active. You can log in and start selling.',
        None,
        [user.email],
        fail_silently=False,
    )
    return Response(UserSerializer(user).data)


@extend_schema(
    request=None,
    responses=UserSerializer,
    description='Toggle the seller between active and inactive status.',
)
@api_view(['POST'])
@permission_classes([IsAdmin])
def set_seller_status(request, user_id):
    try:
        user = User.objects.get(id=user_id, role=User.Role.SELLER)
    except User.DoesNotExist:
        return Response({'detail': 'Seller not found.'}, status=404)
    active = not user.is_active
    user.status = User.Status.ACTIVE if active else User.Status.INACTIVE
    user.is_active = active
    user.save(update_fields=['status', 'is_active'])
    return Response(UserSerializer(user).data)


@extend_schema(
    request=None,
    responses=UserSerializer(many=True),
    methods=['GET'],
)
@extend_schema(
    request=DelivererCreateSerializer,
    responses={201: UserSerializer},
    methods=['POST'],
)
@api_view(['GET', 'POST'])
@permission_classes([IsSeller])
def deliverers(request):
    if request.method == 'GET':
        users = User.objects.filter(
            seller=request.user,
            role=User.Role.DELIVERER,
        ).order_by('email')
        return Response(UserSerializer(users, many=True).data)

    serializer = DelivererCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user_data = serializer.validated_data.copy()
    password = user_data.pop('password')
    try:
        user = User.objects.create_user(
            password=password,
            status=User.Status.ACTIVE,
            is_active=True,
            seller=request.user,
            role=User.Role.DELIVERER,
            **user_data,
        )
    except IntegrityError:
        return Response({'email': 'A user with this email already exists.'}, status=400)
    send_mail(
        'You have been added as a deliverer',
        f'Log in to the platform using {user.email}.',
        None,
        [user.email],
        fail_silently=False,
    )
    return Response(UserSerializer(user).data, status=201)


from django.db import transaction
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from accounts.models import User
from accounts.permissions import IsAdmin, IsSeller
from .models import Category, Harvest, Product
from .serializers import (
    CategorySerializer,
    HarvestSerializer,
    ProductImageRemovalSerializer,
    ProductImageUploadSerializer,
    ProductSerializer,
)
from .storage import delete_product_image, upload_product_image


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    filterset_fields = ('name',)
    search_fields = ('name', 'description')

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [permissions.AllowAny()]
        return [IsAdmin()]


class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.select_related('seller', 'category').all()
    serializer_class = ProductSerializer
    filterset_fields = ('category', 'seller')
    search_fields = ('name', 'description')
    ordering_fields = ('price', 'stock', 'created_at')

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [permissions.AllowAny()]
        if not self.request.user.is_authenticated:
            return [permissions.IsAuthenticated()]
        if self.request.user.role == User.Role.ADMIN:
            return [IsAdmin()]
        return [IsSeller()]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_authenticated and user.role == User.Role.ADMIN:
            return queryset
        if self.action not in ('list', 'retrieve'):
            if user.is_authenticated and user.role == User.Role.SELLER:
                return queryset.filter(seller=user)
            return queryset.none()
        return queryset.filter(seller__status=User.Status.ACTIVE)

    def perform_create(self, serializer):
        if self.request.user.role == User.Role.ADMIN:
            serializer.save()
            return
        if self.request.user.status != User.Status.ACTIVE:
            raise PermissionDenied(
                'Your seller account must be active.'
            )
        serializer.save(seller=self.request.user)

    @extend_schema(
        request=ProductImageUploadSerializer,
        responses=ProductSerializer,
    )
    @action(
        detail=True,
        methods=['post'],
        parser_classes=[MultiPartParser],
    )
    def upload_image(self, request, pk=None):
        product = self.get_object()
        uploaded_file = request.FILES.get('image')
        if not uploaded_file:
            return Response(
                {'image': 'This field is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            url = upload_product_image(product, uploaded_file)
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=400)
        product.images = [*product.images, url]
        product.save(update_fields=['images'])
        return Response(ProductSerializer(product).data)

    @extend_schema(
        request=ProductImageRemovalSerializer,
        responses=ProductSerializer,
    )
    @action(
        detail=True,
        methods=['post'],
        parser_classes=[JSONParser],
    )
    def remove_image(self, request, pk=None):
        product = self.get_object()
        serializer = ProductImageRemovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            product = self.get_queryset().select_for_update().filter(
                pk=product.pk,
            ).first()
            if product is None:
                return Response(
                    {'detail': 'Product not found.'},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if 'index' in data:
                index = data['index']
                if index >= len(product.images):
                    return Response(
                        {'detail': 'Image index out of range.'},
                        status=status.HTTP_404_NOT_FOUND,
                    )
            else:
                try:
                    index = product.images.index(data['url'])
                except ValueError:
                    return Response(
                        {'detail': 'Image URL not found.'},
                        status=status.HTTP_404_NOT_FOUND,
                    )

            image_url = product.images[index]
            remaining_images = [
                image for image_index, image in enumerate(product.images)
                if image_index != index
            ]
            product.images = remaining_images
            product.save(update_fields=['images'])
            try:
                delete_product_image(product, image_url)
            except ValueError as exc:
                raise ValidationError({'detail': str(exc)}) from exc
        return Response(ProductSerializer(product).data)


class HarvestViewSet(viewsets.ModelViewSet):
    queryset = Harvest.objects.select_related('product').all()
    serializer_class = HarvestSerializer
    http_method_names = ['get', 'post']
    permission_classes = [IsSeller]
    filterset_fields = ('product', 'date')

    def get_queryset(self):
        return super().get_queryset().filter(product__seller=self.request.user)

    def perform_create(self, serializer):
        with transaction.atomic():
            harvest = serializer.save()
            product = harvest.product
            product.stock += harvest.quantity
            product.save(update_fields=['stock'])

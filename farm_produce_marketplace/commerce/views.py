from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed, PermissionDenied
from rest_framework.filters import OrderingFilter
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from accounts.models import User
from catalog.models import Product
from delivery.models import Delivery
from .models import Cart, Order
from .serializers import (
    AssignOrderSerializer,
    CheckoutSerializer,
    OrderSerializer,
    SalesSummarySerializer,
)


class OrderViewSet(viewsets.ModelViewSet):
    queryset = Order.objects.select_related(
        'buyer', 'seller',
    ).prefetch_related('cart_items__product')
    serializer_class = OrderSerializer
    http_method_names = ['get', 'post', 'patch']
    filter_backends = (DjangoFilterBackend, OrderingFilter)
    filterset_fields = ('status', 'seller', 'buyer')
    ordering_fields = ('date', 'total_amount')

    def get_queryset(self):
        user = self.request.user
        if user.role == User.Role.ADMIN:
            return super().get_queryset()
        if user.role == User.Role.SELLER:
            return super().get_queryset().filter(
                Q(buyer=user) | Q(seller=user),
            ).distinct()
        if user.role == User.Role.DELIVERER:
            return super().get_queryset().filter(
                Q(buyer=user) | Q(delivery__deliverer=user),
            ).distinct()
        return super().get_queryset().filter(buyer=user)

    @extend_schema(exclude=True)
    def create(self, request, *args, **kwargs):
        raise MethodNotAllowed(request.method)

    @extend_schema(
        request=CheckoutSerializer,
        responses={201: OrderSerializer},
    )
    @action(
        detail=False,
        methods=['post'],
        parser_classes=[JSONParser],
    )
    def checkout(self, request):
        if request.user.role not in (
            User.Role.BUYER,
            User.Role.SELLER,
            User.Role.DELIVERER,
        ):
            raise PermissionDenied(
                'Only buyers, sellers, and deliverers can check out.'
            )
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            seller = User.objects.get(
                id=data['seller'],
                role=User.Role.SELLER,
                status=User.Status.ACTIVE,
            )
        except User.DoesNotExist:
            return Response({'seller': 'Active seller not found.'}, status=404)

        with transaction.atomic():
            quantities = {}
            for item in data['items']:
                product_id = item['product']
                quantity = item['quantity']
                quantities[product_id] = quantities.get(product_id, 0) + quantity

            products = {}
            for product_id in quantities:
                try:
                    products[product_id] = Product.objects.select_for_update().get(
                        id=product_id,
                        seller=seller,
                    )
                except Product.DoesNotExist:
                    return Response(
                        {'detail': 'A product does not belong to this seller.'},
                        status=400,
                    )

            order = Order.objects.create(
                buyer=request.user,
                seller=seller,
                address=data['address'],
                phone=request.user.phone,
                status=Order.Status.PENDING,
            )
            total = Decimal('0.00')
            for product_id, quantity in quantities.items():
                product = products[product_id]
                unit_price = product.price
                subtotal = unit_price * quantity
                Cart.objects.create(
                    order=order,
                    product=product,
                    quantity=quantity,
                    unit_price=unit_price,
                    subtotal=subtotal,
                )
                total += subtotal
            order.total_amount = total
            order.save(update_fields=['total_amount'])
        return Response(OrderSerializer(order).data, status=201)

    @extend_schema(request=None, responses=OrderSerializer)
    @action(detail=True, methods=['post'])
    def accept(self, request, pk=None):
        order = self.get_object()
        if request.user.role != User.Role.SELLER or order.seller != request.user:
            raise PermissionDenied()
        if order.status != Order.Status.PENDING:
            return Response({'detail': 'Only pending orders can be accepted.'}, status=400)
        order.status = Order.Status.ACCEPTED
        order.save(update_fields=['status'])
        return Response(OrderSerializer(order).data)

    @extend_schema(request=None, responses=OrderSerializer)
    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        order = self.get_object()
        if request.user.role != User.Role.SELLER or order.seller != request.user:
            raise PermissionDenied()
        if order.status != Order.Status.PENDING:
            return Response({'detail': 'Only pending orders can be rejected.'}, status=400)
        order.status = Order.Status.REJECTED
        order.save(update_fields=['status'])
        return Response(OrderSerializer(order).data)

    @extend_schema(
        request=AssignOrderSerializer,
        responses=OrderSerializer,
    )
    @action(
        detail=True,
        methods=['post'],
        parser_classes=[JSONParser],
    )
    def assign(self, request, pk=None):
        order = self.get_object()
        if request.user.role != User.Role.SELLER or order.seller != request.user:
            raise PermissionDenied()
        if order.status != Order.Status.ACCEPTED:
            return Response({'detail': 'Only accepted orders can be assigned.'}, status=400)

        serializer = AssignOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        deliverer_id = serializer.validated_data['deliverer']
        try:
            deliverer = User.objects.get(
                id=deliverer_id,
                role=User.Role.DELIVERER,
                status=User.Status.ACTIVE,
                seller=request.user,
            )
        except User.DoesNotExist:
            return Response(
                {'deliverer': 'A valid deliverer is required.'},
                status=400,
            )

        with transaction.atomic():
            order = Order.objects.select_for_update().get(id=order.id)
            if order.status != Order.Status.ACCEPTED:
                return Response(
                    {'detail': 'Only accepted orders can be assigned.'},
                    status=400,
                )
            for item in order.cart_items.select_for_update():
                product = Product.objects.select_for_update().get(id=item.product_id)
                if product.stock < item.quantity:
                    return Response(
                        {'detail': f'Insufficient stock for {product.name}.'},
                        status=400,
                    )
            for item in order.cart_items.all():
                product = Product.objects.select_for_update().get(id=item.product_id)
                product.stock -= item.quantity
                product.save(update_fields=['stock'])
            Delivery.objects.create(order=order, deliverer=deliverer)
            order.status = Order.Status.ASSIGNED
            order.save(update_fields=['status'])
        return Response(OrderSerializer(order).data)

    @extend_schema(request=None, responses=OrderSerializer)
    @action(detail=True, methods=['post'])
    def confirm_receipt(self, request, pk=None):
        order = self.get_object()
        if request.user != order.buyer:
            raise PermissionDenied()
        delivery = getattr(order, 'delivery', None)
        if not delivery:
            return Response({'detail': 'Order has not been assigned.'}, status=400)
        if delivery.status != Delivery.Status.DELIVERED:
            return Response(
                {'detail': 'Order delivery has not been marked as delivered.'},
                status=400,
            )
        order.buyer_confirmed = True
        if order.deliverer_confirmed:
            order.status = Order.Status.COMPLETED
        order.save(update_fields=['buyer_confirmed', 'status'])
        return Response(OrderSerializer(order).data)

    @extend_schema(responses=SalesSummarySerializer)
    @action(detail=False, methods=['get'])
    def sales_summary(self, request):
        if request.user.role != User.Role.SELLER:
            raise PermissionDenied()
        queryset = super().get_queryset().filter(
            seller=request.user,
            status=Order.Status.COMPLETED,
        )
        return Response({
            'completed_orders': queryset.count(),
            'total_sales': queryset.aggregate(
                total=Sum('total_amount')
            )['total'] or Decimal('0.00'),
        })

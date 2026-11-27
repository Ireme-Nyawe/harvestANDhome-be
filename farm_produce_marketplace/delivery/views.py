from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from accounts.permissions import IsDeliverer
from commerce.models import Order
from .models import Delivery
from .serializers import DeliverySerializer


class DeliveryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Delivery.objects.select_related(
        'order', 'deliverer', 'order__buyer',
    ).all()
    serializer_class = DeliverySerializer
    filter_backends = (DjangoFilterBackend, OrderingFilter)
    filterset_fields = ('status',)

    def get_permissions(self):
        return [IsDeliverer()]

    def get_queryset(self):
        return super().get_queryset().filter(deliverer=self.request.user)

    @extend_schema(request=None, responses=DeliverySerializer)
    @action(detail=True, methods=['post'])
    def on_way(self, request, pk=None):
        delivery = self.get_object()
        if delivery.status != Delivery.Status.ASSIGNED:
            return Response({'detail': 'Delivery is not assigned.'}, status=400)
        delivery.status = Delivery.Status.ON_WAY
        delivery.save(update_fields=['status'])
        return Response(DeliverySerializer(delivery).data)

    @extend_schema(request=None, responses=DeliverySerializer)
    @action(detail=True, methods=['post'])
    def delivered(self, request, pk=None):
        delivery = self.get_object()
        if delivery.status not in (
            Delivery.Status.ASSIGNED,
            Delivery.Status.ON_WAY,
        ):
            return Response({'detail': 'Delivery cannot be completed.'}, status=400)

        with transaction.atomic():
            delivery.status = Delivery.Status.DELIVERED
            delivery.save(update_fields=['status'])
            order = Order.objects.select_for_update().get(id=delivery.order_id)
            order.deliverer_confirmed = True
            if order.buyer_confirmed:
                order.status = Order.Status.COMPLETED
            order.save(update_fields=['deliverer_confirmed', 'status'])
        return Response(DeliverySerializer(delivery).data)

    @extend_schema(request=None, responses=DeliverySerializer)
    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        delivery = self.get_object()
        if delivery.status not in (
            Delivery.Status.ASSIGNED,
            Delivery.Status.ON_WAY,
        ):
            return Response({'detail': 'Delivery cannot be rejected.'}, status=400)

        with transaction.atomic():
            order = Order.objects.select_for_update().get(id=delivery.order_id)
            for item in order.cart_items.select_for_update():
                product = item.product
                product.stock += item.quantity
                product.save(update_fields=['stock'])
            delivery.status = Delivery.Status.REJECTED
            delivery.save(update_fields=['status'])
            order.status = Order.Status.REJECTED
            order.save(update_fields=['status'])
        return Response(DeliverySerializer(delivery).data)

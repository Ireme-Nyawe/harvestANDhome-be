from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .models import Cart, Order


class CartSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)

    class Meta:
        model = Cart
        fields = (
            'id', 'product', 'product_name', 'quantity',
            'unit_price', 'subtotal',
        )
        read_only_fields = ('id', 'unit_price', 'subtotal')


class OrderDelivererSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    email = serializers.EmailField()
    phone = serializers.CharField()
    status = serializers.CharField()


class OrderSerializer(serializers.ModelSerializer):
    cart_items = CartSerializer(many=True, read_only=True)
    deliverer = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = (
            'id', 'buyer', 'seller', 'address', 'phone', 'date',
            'status', 'total_amount', 'buyer_confirmed',
            'deliverer_confirmed', 'cart_items', 'deliverer',
        )
        read_only_fields = (
            'id', 'buyer', 'seller', 'date', 'status', 'total_amount',
            'buyer_confirmed', 'deliverer_confirmed',
        )

    @extend_schema_field(OrderDelivererSerializer(allow_null=True))
    def get_deliverer(self, obj):
        delivery = getattr(obj, 'delivery', None)
        if not delivery:
            return None
        return {
            'id': delivery.deliverer.id,
            'first_name': delivery.deliverer.first_name,
            'last_name': delivery.deliverer.last_name,
            'email': delivery.deliverer.email,
            'phone': delivery.deliverer.phone,
            'status': delivery.status,
        }


class CheckoutItemSerializer(serializers.Serializer):
    product = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1)


class CheckoutSerializer(serializers.Serializer):
    seller = serializers.UUIDField()
    address = serializers.CharField()
    phone = serializers.CharField(required=False, max_length=30)
    items = serializers.ListField(
        child=CheckoutItemSerializer(),
        allow_empty=False,
    )


class AssignOrderSerializer(serializers.Serializer):
    deliverer = serializers.UUIDField()


class SalesSummarySerializer(serializers.Serializer):
    completed_orders = serializers.IntegerField()
    total_sales = serializers.DecimalField(max_digits=12, decimal_places=2)

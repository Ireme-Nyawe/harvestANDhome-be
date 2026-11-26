from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from accounts.models import User
from .models import Category, Harvest, Product


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ('id', 'name', 'description')
        read_only_fields = ('id',)


class ProductSerializer(serializers.ModelSerializer):
    seller = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role=User.Role.SELLER),
        required=True,
    )
    seller_name = serializers.SerializerMethodField()
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model = Product
        fields = (
            'id', 'seller', 'seller_name', 'category', 'category_name', 'name',
            'description', 'price', 'stock', 'images',
            'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'images', 'created_at', 'updated_at')

    @extend_schema_field(serializers.CharField())
    def get_seller_name(self, product):
        return f'{product.seller.first_name} {product.seller.last_name}'.strip()

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        if (
            not request
            or not request.user.is_authenticated
            or request.user.role != User.Role.ADMIN
        ):
            fields['seller'].read_only = True
        return fields

    def validate_seller(self, seller):
        if seller.status != User.Status.ACTIVE:
            raise serializers.ValidationError(
                'Choose an active seller.'
            )
        return seller


class ProductImageUploadSerializer(serializers.Serializer):
    image = serializers.FileField()


class ProductImageRemovalSerializer(serializers.Serializer):
    index = serializers.IntegerField(min_value=0, required=False)
    url = serializers.URLField(required=False)

    def validate(self, attrs):
        if ('index' in attrs) == ('url' in attrs):
            raise serializers.ValidationError(
                'Provide exactly one of index or url.'
            )
        return attrs


class HarvestSerializer(serializers.ModelSerializer):
    class Meta:
        model = Harvest
        fields = ('id', 'product', 'quantity', 'date')
        read_only_fields = ('id', 'date')

    def validate_product(self, product):
        request = self.context.get('request')
        if not request or product.seller != request.user:
            raise serializers.ValidationError(
                'You can record harvests only for your own products.'
            )
        return product

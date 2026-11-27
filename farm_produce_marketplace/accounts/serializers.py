from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            'id', 'first_name', 'last_name', 'phone', 'email',
            'role', 'status', 'seller',
        )
        read_only_fields = ('id', 'role', 'status', 'seller')


class SellerWithDeliverersSerializer(UserSerializer):
    deliverers = UserSerializer(many=True, read_only=True)

    class Meta(UserSerializer.Meta):
        fields = (*UserSerializer.Meta.fields, 'deliverers')


class AdminUsersByRoleSerializer(serializers.Serializer):
    sellers = SellerWithDeliverersSerializer(many=True)
    buyers = UserSerializer(many=True)


class PasswordPairSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate_new_password(self, value):
        validate_password(value, user=self.context.get('user'))
        return value

    def validate(self, attrs):
        if attrs['new_password'] != attrs['confirm_new_password']:
            raise serializers.ValidationError({
                'confirm_new_password': 'Passwords do not match.',
            })
        return attrs


class SelfPasswordChangeSerializer(PasswordPairSerializer):
    current_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate_current_password(self, value):
        if not self.context['user'].check_password(value):
            raise serializers.ValidationError('Current password is incorrect.')
        return value


class DelivererCreateSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    phone = serializers.CharField(max_length=30)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate_password(self, value):
        validate_password(value)
        return value


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = (
            'id', 'first_name', 'last_name', 'phone', 'email',
            'password', 'role',
        )
        read_only_fields = ('id',)

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_role(self, value):
        if value not in (User.Role.BUYER, User.Role.SELLER):
            raise serializers.ValidationError(
                'Public registration is available only to buyers and sellers.'
            )
        return value

    def create(self, validated_data):
        role = validated_data['role']
        account_status = (
            User.Status.INACTIVE
            if role == User.Role.SELLER
            else User.Status.ACTIVE
        )
        password = validated_data.pop('password')
        return User.objects.create_user(
            password=password,
            status=account_status,
            is_active=account_status == User.Status.ACTIVE,
            **validated_data,
        )

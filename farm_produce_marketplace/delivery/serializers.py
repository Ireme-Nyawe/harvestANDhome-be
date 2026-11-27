from rest_framework import serializers

from .models import Delivery


class DeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = Delivery
        fields = ('id', 'order', 'deliverer', 'assigned_time', 'status')
        read_only_fields = ('id', 'deliverer', 'assigned_time')

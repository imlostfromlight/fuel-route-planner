from django.conf import settings
from rest_framework import serializers


class TripQuerySerializer(serializers.Serializer):
    start = serializers.CharField(max_length=200)
    finish = serializers.CharField(max_length=200)
    initial_range = serializers.FloatField(
        required=False, min_value=0, max_value=settings.VEHICLE_RANGE_MILES
    )
    min_saving = serializers.FloatField(required=False, min_value=0, max_value=1000)

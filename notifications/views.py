from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import PushSubscription
from .services import is_push_endpoint


class SubscriptionSerializer(serializers.Serializer):
    """Формат PushSubscription.toJSON() из браузера."""

    class KeysSerializer(serializers.Serializer):
        p256dh = serializers.CharField(max_length=200)
        auth = serializers.CharField(max_length=100)

    endpoint = serializers.CharField(max_length=1000)
    keys = KeysSerializer()

    def validate_endpoint(self, value):
        if not is_push_endpoint(value):
            raise serializers.ValidationError("Неизвестный сервер уведомлений.")
        return value


class PushSubscriptionView(APIView):
    """Включить (POST) или выключить (DELETE) уведомления на этом устройстве."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = SubscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        # Устройство одно, а войти на нём мог другой человек: уведомления получает последний вошедший
        PushSubscription.objects.update_or_create(
            endpoint=data["endpoint"],
            defaults={"volunteer": request.user, **data["keys"]},
        )
        return Response({"status": "ok"})

    def delete(self, request):
        PushSubscription.objects.filter(volunteer=request.user, endpoint=request.data.get("endpoint", "")).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

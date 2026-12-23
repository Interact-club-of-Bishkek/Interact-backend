from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from directions.models import VolunteerDirection
from interact.permissions import IsManagement

from .models import Notification, PushSubscription
from .services import club_members, is_push_endpoint, send


SHOWN = 50


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "title", "text", "url", "is_read", "created_at"]


class NotificationsView(APIView):
    """Свои последние уведомления (GET) и отметка, что они прочитаны (POST {"up_to": id})."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        mine = Notification.objects.filter(volunteer=request.user)
        return Response({
            "unread": mine.filter(is_read=False).count(),
            "items": NotificationSerializer(mine[:SHOWN], many=True).data,
        })

    def post(self, request):
        # Только до показанного: уведомление, пришедшее в эту секунду, останется новым
        up_to = serializers.IntegerField(min_value=0, max_value=2**63 - 1).run_validation(request.data.get("up_to"))
        Notification.objects.filter(volunteer=request.user, is_read=False, pk__lte=up_to).update(is_read=True)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AnnouncementSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=100)
    text = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    direction = serializers.PrimaryKeyRelatedField(queryset=VolunteerDirection.objects.all(), allow_null=True,
                                                   required=False, default=None)


class AnnouncementView(APIView):
    """Президент пишет уведомление всему клубу или одному направлению."""

    permission_classes = [IsManagement]

    def post(self, request):
        serializer = AnnouncementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        count = send(club_members(data["direction"] and data["direction"].pk), data["title"], data["text"])
        return Response({"sent": count}, status=status.HTTP_201_CREATED)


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

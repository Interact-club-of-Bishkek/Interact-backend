from django.utils import timezone
from rest_framework import serializers

from .models import Meeting


class MeetingSerializer(serializers.ModelSerializer):
    direction_name = serializers.CharField(source="direction.name", default=None, read_only=True)
    is_open = serializers.BooleanField(read_only=True)

    class Meta:
        model = Meeting
        fields = ("id", "title", "place", "description", "starts_at", "respond_until", "direction", "direction_name",
                  "is_cancelled", "is_open")
        read_only_fields = ("is_cancelled",)

    def validate(self, data):
        if data["respond_until"] <= timezone.now():
            raise serializers.ValidationError({"respond_until": "Дедлайн ответа уже прошёл."})
        if data["respond_until"] > data["starts_at"]:
            raise serializers.ValidationError({"respond_until": "Дедлайн ответа должен быть до начала собрания."})
        return data


class RespondSerializer(serializers.Serializer):
    will_attend = serializers.BooleanField()
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def validate(self, data):
        if data["will_attend"]:
            data["reason"] = ""
        elif not data["reason"]:
            raise serializers.ValidationError({"reason": "Напишите причину."})
        return data

from rest_framework import serializers

from .models import Appeal


class AppealSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="public_author", read_only=True)

    class Meta:
        model = Appeal
        fields = ("id", "kind", "title", "text", "author", "is_anonymous", "status", "reply", "created_at")
        read_only_fields = ("status", "reply")


class ReplySerializer(serializers.ModelSerializer):
    class Meta:
        model = Appeal
        fields = ("status", "reply")

from rest_framework import serializers

from .models import Appeal


class AppealSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="public_author", read_only=True)

    votes = serializers.IntegerField(source="vote_count", read_only=True)
    voted = serializers.BooleanField(read_only=True)
    mine = serializers.SerializerMethodField()

    class Meta:
        model = Appeal
        fields = ("id", "kind", "title", "text", "author", "is_anonymous", "is_public", "status", "reply", "created_at",
                  "votes", "voted", "mine")
        read_only_fields = ("status", "reply")

    def validate(self, data):
        if data["kind"] == "complaint" and data.get("is_public"):
            raise serializers.ValidationError({"is_public": "Жалобу нельзя сделать публичной, её видит только президент."})
        return data

    def get_mine(self, appeal):
        return appeal.author_id == self.context["request"].user.pk


class ReplySerializer(serializers.ModelSerializer):
    class Meta:
        model = Appeal
        fields = ("status", "reply", "is_public")

    def validate_is_public(self, value):
        """Президент может скрыть публичное обращение, но не раскрыть написанное только ему."""
        return value and self.instance.is_public


class VoteSerializer(serializers.Serializer):
    voted = serializers.BooleanField()

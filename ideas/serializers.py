from rest_framework import serializers

from .models import Idea


class IdeaSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="public_author", read_only=True)
    votes = serializers.IntegerField(source="vote_count", read_only=True)
    voted = serializers.BooleanField(read_only=True)
    mine = serializers.SerializerMethodField()

    class Meta:
        model = Idea
        fields = ("id", "title", "text", "author", "is_anonymous", "is_private", "status", "reply", "created_at",
                  "votes", "voted", "mine")
        read_only_fields = ("status", "reply")

    def get_mine(self, idea):
        return idea.author_id == self.context["request"].user.pk


class ReplySerializer(serializers.ModelSerializer):
    class Meta:
        model = Idea
        fields = ("status", "reply")


class VoteSerializer(serializers.Serializer):
    voted = serializers.BooleanField()

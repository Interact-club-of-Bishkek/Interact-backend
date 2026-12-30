from rest_framework import serializers

from .models import LeavingForm


class LeavingFormSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeavingForm
        fields = ("id", "reason", "text", "status", "created_at")
        read_only_fields = ("status",)


class ManagedLeavingFormSerializer(serializers.ModelSerializer):
    """Для президента: с именем и контактами, чтобы можно было поговорить с человеком."""

    name = serializers.SerializerMethodField()
    phone = serializers.CharField(source="volunteer.phone_number", default="")
    directions = serializers.SerializerMethodField()

    class Meta:
        model = LeavingForm
        fields = ("id", "name", "phone", "directions", "reason", "text", "status", "created_at", "closed_at")

    def get_name(self, form):
        return form.volunteer.name or form.volunteer.login

    def get_directions(self, form):
        return [direction.name for direction in form.volunteer.direction.all()]


class DecisionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["left", "stayed"])

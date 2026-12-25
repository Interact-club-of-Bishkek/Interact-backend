from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from directions.models import VolunteerDirection
from interact.permissions import IsManagement
from users.models import Volunteer

from . import services


class OverviewView(APIView):
    """Сводка клуба. ?period=30|year|all&direction=<id>"""

    permission_classes = [IsManagement]

    def get(self, request):
        period = request.query_params.get("period", "year")
        if period not in services.PERIODS:
            raise ValidationError({"period": "Период: 30, year или all."})
        direction = request.query_params.get("direction")
        if direction:
            if not direction.isdecimal():
                raise ValidationError({"direction": "Нужен номер направления."})
            direction = get_object_or_404(VolunteerDirection, pk=direction)
        return Response(services.overview(period, direction or None))


class VolunteerCardView(APIView):
    """Карточка волонтёра: где состоит, баллы, посещаемость, последние отчёты."""

    permission_classes = [IsManagement]

    def get(self, request, pk):
        return Response(services.volunteer_card(get_object_or_404(Volunteer, pk=pk)))


class MyStreakView(APIView):
    """Серия активности того, кто вошёл."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(services.streak(request.user))


class MyYearView(APIView):
    """Итоги года того, кто вошёл."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(services.my_year(request.user))

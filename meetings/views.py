from datetime import timedelta

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from directions.models import VolunteerDirection
from interact.permissions import IsManagement, is_management
from notifications.models import PushSubscription
from notifications.services import send

from .models import Meeting, MeetingResponse
from .serializers import MeetingSerializer, RespondSerializer

MEETING_URL = "/cabinet/"
VISIBLE_AFTER_START = timedelta(hours=3)    # волонтёру собрание видно ещё немного после начала
HISTORY = timedelta(days=60)                # президенту и куратору видны и прошедшие


def _notify(meeting, title, text):
    send(PushSubscription.objects.filter(volunteer__in=meeting.invited()), title, text, MEETING_URL)


def _when(value):
    return f"{timezone.localtime(value):%d.%m в %H:%M}"


class MeetingViewSet(viewsets.GenericViewSet):
    """
    Собрания.

    Волонтёр видит свои ближайшие собрания и отвечает на них. Президент объявляет, отменяет
    и видит ответы всех. Куратор направления видит ответы волонтёров своих направлений.
    """

    queryset = Meeting.objects.select_related("direction")
    serializer_class = MeetingSerializer
    permission_classes = [IsAuthenticated]

    def list(self, request):
        meetings = self.get_queryset().filter(starts_at__gt=timezone.now() - VISIBLE_AFTER_START)
        mine = [m for m in meetings if m.invited().filter(pk=request.user.pk).exists()]
        answers = {r.meeting_id: r for r in MeetingResponse.objects.filter(volunteer=request.user, meeting__in=mine)}
        result = []
        for meeting in mine:
            answer = answers.get(meeting.pk)
            result.append({
                **self.get_serializer(meeting).data,
                "my_answer": answer and {"will_attend": answer.will_attend, "reason": answer.reason},
            })
        return Response(result)

    def create(self, request):
        if not is_management(request.user):
            raise PermissionDenied(IsManagement.message)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        meeting = serializer.save(created_by=request.user)
        _notify(meeting, f"Собрание: {meeting.title}",
                f"{_when(meeting.starts_at)}, {meeting.place}. Ответьте до {_when(meeting.respond_until)}, будете ли вы")
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], permission_classes=[IsManagement])
    def cancel(self, request, pk=None):
        meeting = self.get_object()
        if not meeting.is_cancelled:
            meeting.is_cancelled = True
            meeting.save(update_fields=["is_cancelled"])
            if meeting.starts_at > timezone.now():
                _notify(meeting, f"Собрание отменено: {meeting.title}", f"Было назначено на {_when(meeting.starts_at)}")
        return Response(self.get_serializer(meeting).data)

    @action(detail=True, methods=["post"])
    def respond(self, request, pk=None):
        meeting = self.get_object()
        if not meeting.invited().filter(pk=request.user.pk).exists():
            raise PermissionDenied("Вас нет в списке этого собрания.")
        if meeting.is_cancelled:
            raise ValidationError({"detail": "Собрание отменено."})
        if not meeting.is_open:
            raise ValidationError({"detail": "Срок ответа прошёл."})
        serializer = RespondSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        MeetingResponse.objects.update_or_create(meeting=meeting, volunteer=request.user,
                                                 defaults=serializer.validated_data)
        return Response(serializer.validated_data)

    # ---------- списки для президента и кураторов ----------

    def _my_people(self, meeting):
        """Приглашённые, чьи ответы может видеть текущий пользователь."""
        people = meeting.invited()
        if is_management(self.request.user):
            return people
        directions = VolunteerDirection.objects.filter(responsible=self.request.user)
        return people.filter(Q(direction__in=directions) | Q(responsible_for_directions__in=directions)).distinct()

    def _check_manager(self):
        user = self.request.user
        if not is_management(user) and not VolunteerDirection.objects.filter(responsible=user).exists():
            raise PermissionDenied("Ответы видят президент и кураторы направлений.")

    @action(detail=False, methods=["get"])
    def manage(self, request):
        self._check_manager()
        result = []
        for meeting in self.get_queryset().filter(starts_at__gt=timezone.now() - HISTORY).order_by("-starts_at"):
            people = set(self._my_people(meeting).values_list("pk", flat=True))
            if not people and not is_management(request.user):
                continue  # собрание чужого направления
            answers = dict(meeting.responses.filter(volunteer__in=people).values_list("volunteer", "will_attend"))
            going = sum(answers.values())
            result.append({**self.get_serializer(meeting).data, "going": going, "not_going": len(answers) - going,
                           "silent": len(people) - len(answers)})
        return Response(result)

    @action(detail=True, methods=["get"])
    def responses(self, request, pk=None):
        self._check_manager()
        meeting = get_object_or_404(self.get_queryset(), pk=pk)
        answers = {r.volunteer_id: r for r in meeting.responses.all()}

        directions = VolunteerDirection.objects.order_by("name")
        if meeting.direction_id:
            directions = directions.filter(pk=meeting.direction_id)
        if not is_management(request.user):
            directions = directions.filter(responsible=request.user)
        groups = {d.pk: {"direction": d.name, "going": [], "not_going": [], "silent": []} for d in directions}
        no_direction = {"direction": "Без направления", "going": [], "not_going": [], "silent": []}

        people = self._my_people(meeting).prefetch_related("direction", "responsible_for_directions")
        for person in people.order_by("name", "login"):
            answer = answers.get(person.pk)
            column = "silent" if answer is None else "going" if answer.will_attend else "not_going"
            row = {"name": person.name or person.login, "reason": answer.reason if answer else ""}
            # Кто состоит в нескольких направлениях, виден в каждом. Куратор — в том, за которое отвечает
            ids = {d.pk for d in (*person.direction.all(), *person.responsible_for_directions.all())}
            own = [groups[pk] for pk in groups if pk in ids]
            for group in own or [no_direction]:
                group[column].append(row)

        return Response([g for g in (*groups.values(), no_direction) if g["going"] or g["not_going"] or g["silent"]])

import json
import logging
import re
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.shortcuts import render, get_object_or_404
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated

from .models import (
    Command, Question, Application, Attachment,
)

from .serializers import (
    CommandSerializer, ApplicationSerializer,
)

from interact.permissions import IsManagement
from applications_archive.models import ArchivedCommandApplication
from applications_archive.requests import parse_bulk_archive
from users.models import Volunteer

logger = logging.getLogger(__name__)


# ==========================================
# ПРОВЕРКИ ПРАВ ДОСТУПА
# ==========================================
def has_command_management_rights(user, command):
    if user.is_superuser:
        return True
    user_role = getattr(user, 'role', '')
    if user_role in ['admin', 'president']:
        return True
    if command.leader == user:
        return True
    return False

def has_board_management_rights(user, board_position):
    if user.is_superuser:
        return True
    user_role = getattr(user, 'role', '')
    if user_role in ['admin', 'president']:
        return True
    if getattr(board_position, 'leader', None) == user:
        return True
    return False


# ==========================================
# API ДЛЯ ОБЫЧНЫХ КОМАНД
# ==========================================
class CommandListView(generics.ListAPIView):
    queryset = Command.objects.all()
    serializer_class = CommandSerializer
    permission_classes = [AllowAny]

class CommandDetailView(generics.RetrieveAPIView):
    queryset = Command.objects.all()
    serializer_class = CommandSerializer
    lookup_field = 'slug'
    permission_classes = [AllowAny]

class ApplicationListCreateView(generics.ListCreateAPIView):
    serializer_class = ApplicationSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [AllowAny()]
        return [IsAuthenticated()]

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Application.objects.none()

        # Обычный список без архива, ?archived=true отдаёт только архив
        show_archived = self.request.query_params.get("archived") == "true"
        queryset = Application.objects.filter(
            archive_entry__isnull=not show_archived
        ).select_related("command", "archive_entry").order_by("-created_at")
        is_management = user.is_superuser or getattr(user, "role", "") in ["admin", "president"]

        if not is_management:
            queryset = queryset.filter(command__leader=user)

        slug = self.request.query_params.get("slug")
        if slug:
            queryset = queryset.filter(command__slug=slug)

        return queryset

    def post(self, request, *args, **kwargs):
        try:
            command_slug = request.data.get('command_slug')
            if not command_slug:
                return Response({"error": "Не передан command_slug"}, status=status.HTTP_400_BAD_REQUEST)

            command = get_object_or_404(Command, slug=command_slug)
            now = timezone.now()

            # Проверка сроков набора
            if command.start_date and now < command.start_date:
                return Response({"error": "Набор ещё не открыт."}, status=status.HTTP_400_BAD_REQUEST)
            if command.end_date and now > command.end_date:
                return Response({"error": "Набор завершён."}, status=status.HTTP_400_BAD_REQUEST)

            # Безопасный парсинг JSON-ответов
            answers_raw = request.data.get('answers', '{}')
            if isinstance(answers_raw, str):
                try:
                    answers = json.loads(answers_raw)
                except json.JSONDecodeError:
                    answers = {}
            else:
                answers = answers_raw or {}

            # Привязка волонтера при наличии авторизации
            volunteer = None
            if request.user and request.user.is_authenticated:
                volunteer = getattr(request.user, 'volunteer', None) or request.user

            # Создание заявки
            app = Application.objects.create(
                command=command,
                volunteer=volunteer,
                answers=answers
            )

            # Обработка файлов
            for key in request.FILES:
                files = request.FILES.getlist(key)
                
                # Поиск любых цифр в ключе (работает с "q_12", "q_12[]", "question_12")
                match = re.search(r'(\d+)', key)
                question_obj = None
                
                if match:
                    q_id = match.group(1)
                    question_obj = Question.objects.filter(id=q_id, command=command).first()

                label_text = question_obj.label if question_obj else key.replace('TEXT__', '').replace('[]', '')

                for f in files:
                    Attachment.objects.create(
                        application=app,
                        question=question_obj,
                        file=f,
                        label=label_text
                    )

            return Response({"status": "success", "id": app.id}, status=status.HTTP_201_CREATED)

        except Http404:
            raise
        except Exception:
            logger.exception("Не удалось сохранить заявку в команду")
            return Response({"error": "Не удалось сохранить заявку"}, status=status.HTTP_400_BAD_REQUEST)


class ApplicationUpdateStatusView(generics.UpdateAPIView):
    queryset = Application.objects.all()
    serializer_class = ApplicationSerializer
    permission_classes = [IsAuthenticated]

    def patch(self, request, *args, **kwargs):
        instance = self.get_object()
        if not has_command_management_rights(request.user, instance.command):
            return Response({"error": "Нет прав для принятия заявки"}, status=status.HTTP_403_FORBIDDEN)

        instance.status = 'accepted'
        instance.save()
        return Response(self.get_serializer(instance).data)


class ApplicationArchiveView(APIView):
    """Отправить заявку в архив или вернуть обратно: PATCH {"is_archived": true/false}."""
    permission_classes = [IsManagement]

    def patch(self, request, pk):
        application = get_object_or_404(Application, pk=pk)
        is_archived = request.data.get("is_archived")
        if not isinstance(is_archived, bool):
            return Response({"error": "Передайте is_archived: true или false"}, status=status.HTTP_400_BAD_REQUEST)

        if is_archived:
            ArchivedCommandApplication.objects.get_or_create(
                application=application, defaults={"archived_by": request.user}
            )
        else:
            ArchivedCommandApplication.objects.filter(application=application).delete()
        return Response({"id": application.id, "is_archived": is_archived})


class ApplicationBulkArchiveView(APIView):
    """Сразу несколько заявок: POST {"ids": [1, 2], "is_archived": true/false}."""
    permission_classes = [IsManagement]

    @transaction.atomic
    def post(self, request):
        ids, is_archived = parse_bulk_archive(request.data)
        if is_archived:
            # По одной, а не bulk_create(): иначе действие не попадёт в журнал изменений
            for application in Application.objects.filter(id__in=ids, archive_entry__isnull=True):
                ArchivedCommandApplication.objects.create(application=application, archived_by=request.user)
        else:
            ArchivedCommandApplication.objects.filter(application_id__in=ids).delete()
        return Response({"is_archived": is_archived})


class AddVolunteerToCommandView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, pk):
        command = get_object_or_404(Command, pk=pk)
        if not has_command_management_rights(request.user, command):
            return Response({"error": "Нет прав"}, status=status.HTTP_403_FORBIDDEN)
        
        vol_ids = request.data.get('volunteer_ids', [])
        if not vol_ids:
            single_id = request.data.get('volunteer_id')
            if single_id: vol_ids = [single_id]
        if not vol_ids:
            return Response({"error": "Не выбраны волонтеры"}, status=status.HTTP_400_BAD_REQUEST)

        volunteers = Volunteer.objects.filter(id__in=vol_ids)
        command.volunteers.add(*volunteers)
        return Response({"status": "success", "message": f"Добавлено участников: {len(volunteers)}"})


class RemoveVolunteerFromCommandView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, pk):
        command = get_object_or_404(Command, pk=pk)
        if not has_command_management_rights(request.user, command):
            return Response({"error": "Нет прав"}, status=status.HTTP_403_FORBIDDEN)

        volunteer_id = request.data.get('volunteer_id')
        if not volunteer_id:
            return Response({"error": "Не передан volunteer_id"}, status=status.HTTP_400_BAD_REQUEST)

        volunteer = get_object_or_404(Volunteer, id=volunteer_id)
        command.volunteers.remove(volunteer)
        return Response({"status": "success", "message": "Участник успешно исключен из команды"})


# ==========================================
# ЗАГЛУШКИ HTML СТРАНИЦ
# ==========================================
def volunteer_page(request):
    return render(request, 'commands/applications.html')


def president_page(request):
    return render(request, 'volunteers/president_dashboard.html')

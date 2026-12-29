from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from interact.images import to_jpeg
from interact.permissions import IsManagement

from .excel import workbook
from .models import CashEntry
from .services import projects_with_totals, totals

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class CashEntrySerializer(serializers.ModelSerializer):
    receipt = serializers.FileField(write_only=True, required=False)
    remove_receipt = serializers.BooleanField(write_only=True, required=False, default=False)
    has_receipt = serializers.SerializerMethodField()
    author = serializers.SerializerMethodField()

    class Meta:
        model = CashEntry
        fields = ("id", "project", "kind", "amount", "title", "date", "receipt", "remove_receipt", "has_receipt",
                  "author")

    def get_has_receipt(self, entry):
        return bool(entry.receipt)

    def get_author(self, entry):
        return (entry.created_by.name or entry.created_by.login) if entry.created_by else ""

    def validate_project(self, project):
        if self.instance and self.instance.project_id != project.pk:
            raise serializers.ValidationError("Запись нельзя перенести в другой проект.")
        return project

    def validate_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("Дата ещё не наступила.")
        return value

    def validate_receipt(self, upload):
        try:
            return to_jpeg(upload)
        except ValueError:
            raise serializers.ValidationError("Не получилось открыть фото чека. Выберите другое, лучше JPG или PNG.")

    def validate(self, data):
        # Новое фото важнее галочки «убрать»
        if data.pop("remove_receipt", False) and "receipt" not in data:
            data["receipt"] = ""
        return data


class CashView(APIView):
    """Список проектов с итогами."""

    permission_classes = [IsManagement]

    def get(self, request):
        return Response([totals(project) for project in projects_with_totals()])


class CashExcelView(APIView):
    """Касса всех проектов или одного (?project=)."""

    permission_classes = [IsManagement]

    def get(self, request):
        projects = projects_with_totals().filter(entries_count__gt=0)
        if (project := request.query_params.get("project")) is not None:
            projects = projects.filter(pk=project) if project.isdecimal() else projects.none()
        response = HttpResponse(workbook(projects.prefetch_related("cash_entries__created_by")), content_type=XLSX)
        response["Content-Disposition"] = f'attachment; filename="cash-{timezone.localdate():%Y-%m-%d}.xlsx"'
        return response


class CashEntryViewSet(viewsets.ModelViewSet):
    permission_classes = [IsManagement]
    serializer_class = CashEntrySerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    queryset = CashEntry.objects.select_related("created_by")

    def get_queryset(self):
        found = super().get_queryset()
        if self.action == "list":
            project = self.request.query_params.get("project", "")
            return found.filter(project=project) if project.isdecimal() else found.none()
        return found

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        old = serializer.instance.receipt.name
        entry = serializer.save()
        if old and entry.receipt.name != old:
            self._delete_photo(old)

    @transaction.atomic
    def perform_destroy(self, entry):
        old = entry.receipt.name
        entry.delete()
        if old:
            self._delete_photo(old)

    @staticmethod
    def _delete_photo(name):
        """Стираем фото, только когда изменение точно сохранилось."""
        storage = CashEntry._meta.get_field("receipt").storage
        transaction.on_commit(lambda: storage.delete(name))

    @action(detail=True, methods=["get"])
    def receipt(self, request, pk=None):
        entry = self.get_object()
        if not entry.receipt:
            raise Http404
        try:
            file = entry.receipt.open("rb")
        except FileNotFoundError:
            raise Http404
        response = FileResponse(file, content_type="image/jpeg")
        response["Cache-Control"] = "private, no-store"
        return response

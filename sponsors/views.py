from django.core.validators import MinValueValidator
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from directions.models import ProjectDirection
from notifications.services import send
from projects.models import Project
from users.models import MiniTeam, MiniTeamMembership, SponsorTask, Volunteer

from .access import Access, candidates
from .claims import allowed_tasks, claim_points, is_open, task_data
from .excel import workbook
from .models import EARLIEST_TIME, MiniTeamPlan, ProjectOwner, SponsorCheckin
from .reminders import BASE_URL
from .roles import NAMES, roles_display, roles_of, set_roles, with_roles
from .serializers import CheckinInputSerializer, ProjectFormSerializer, SponsorInputSerializer, team_data
from .services import FINAL, person_name, plan_of, teams_with_data

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class TeamInputSerializer(serializers.Serializer):
    """Мини-команда. project — готовый проект, project_name — новый черновик."""

    title = serializers.CharField(max_length=255)
    project = serializers.IntegerField(allow_null=True, required=False)
    project_name = serializers.CharField(max_length=100, allow_blank=True, required=False)
    deadline = serializers.TimeField(allow_null=True, required=False, validators=[
        MinValueValidator(EARLIEST_TIME, "Время дедлайна — не раньше 08:00.")])
    daily_task = serializers.IntegerField(allow_null=True, required=False)
    agreed_task = serializers.IntegerField(allow_null=True, required=False)


class BaseViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    swagger_schema = None

    @property
    def access(self):
        if not hasattr(self, "_access"):
            self._access = Access(self.request.user)
        return self._access

    def allow(self, allowed, message="Недостаточно прав для этого действия."):
        if not allowed:
            raise PermissionDenied(message)


def _managed(access):
    """Мини-команды и проекты направлений и команд, которыми человек руководит."""
    return Q(direction__in=access.directions) | Q(command__in=access.commands)


def _projects(access):
    """Проекты, которые человек может вести, даже если мини-команды у них уже нет. У администрации все."""
    if access.is_management:
        return Project.objects.all()
    own = _managed(access)
    return Project.objects.filter(Q(plans__miniteam__in=MiniTeam.objects.filter(own))
                                  | Q(owners__in=ProjectOwner.objects.filter(own))).distinct()


class TeamViewSet(BaseViewSet):
    """Мини-команды: состав, проект, дедлайн, таблица спонсоров и отчёт."""

    def get_queryset(self):
        return self.access.teams()

    def _team_response(self, pk, code=status.HTTP_200_OK):
        team = teams_with_data(MiniTeam.objects.filter(pk=pk)).get()
        return Response(team_data(team, self.access, timezone.localdate()), status=code)

    def list(self, request):
        today = timezone.localdate()
        parents = [{"key": f"direction:{d.pk}", "name": d.name} for d in self.access.directions]
        parents += [{"key": f"command:{c.pk}", "name": f"Команда «{c.title}»"} for c in self.access.commands]
        return Response({
            "parents": parents,
            "can_create": self.access.can_create,
            "points_open": is_open(),
            "export": self.access.export_scope,
            "teams": [team_data(t, self.access, today) for t in teams_with_data(self.get_queryset())],
        })

    def _set_project(self, plan, data):
        name = data.get("project_name", "").strip()
        if name:
            plan.project = Project.objects.create(name=name, is_published=False)
        elif "project" in data:
            pk = data["project"]
            if pk != plan.project_id:
                plan.project = get_object_or_404(_projects(self.access), pk=pk) if pk else None

    @staticmethod
    def _set_tasks(plan, team, data):
        for field in ("daily_task", "agreed_task"):
            if field in data and data[field] != getattr(plan, f"{field}_id"):
                task = next((t for t in allowed_tasks(team) if t.pk == data[field]), None)
                if data[field] and task is None:
                    raise ValidationError({field: "Выберите задание из списка."})
                setattr(plan, field, task)

    @staticmethod
    def _announce_deadline(team, plan):
        send(Volunteer.objects.filter(miniteam_roles__in=with_roles(team.memberships, ("member", "basist"))),
             f"Дедлайн каждый день в {plan.deadline:%H:%M}: {team.title}",
             "До этого времени отмечайте, что ответил спонсор, пока не будет согласия или отказа.", BASE_URL)

    @transaction.atomic
    def create(self, request):
        self.allow(self.access.can_create, "Мини-команды создают кураторы направлений и лидеры команд.")
        serializer = TeamInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not data.get("project") and not data.get("project_name", "").strip():
            raise ValidationError({"project_name": "Укажите проект мини-команды."})

        kind, _, parent_id = str(request.data.get("parent") or "").partition(":")
        options = {"direction": self.access.directions, "command": self.access.commands}.get(kind, [])
        parent = next((item for item in options if str(item.pk) == parent_id), None)
        if parent is None:
            raise ValidationError({"parent": "Выберите своё направление или команду."})
        team = MiniTeam(title=data["title"], **{kind: parent})
        leader = candidates(team).filter(pk=_int(request.data.get("leader"))).first()
        if leader is None:
            raise ValidationError({"leader": "Выберите ответственного волонтёра из этого направления или команды."})
        team.save()
        plan = MiniTeamPlan(miniteam=team, deadline=data.get("deadline"))
        self._set_project(plan, data)
        plan.save()
        MiniTeamMembership.objects.create(miniteam=team, volunteer=leader, role="mini_curator",
                                          assigned_by=request.user)
        send(Volunteer.objects.filter(pk=leader.pk), f"Вы ответственный за мини-команду «{team.title}»",
             "Соберите команду и поставьте дедлайн.", BASE_URL)
        return self._team_response(team.pk, status.HTTP_201_CREATED)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        team = self.get_object()
        self.allow(self.access.lead(team))
        if set(request.data) - {"deadline", "daily_task", "agreed_task"}:
            self.allow(self.access.manage(team), "Название и проект меняет куратор.")
        plan = plan_of(team) or MiniTeamPlan(miniteam=team)
        serializer = TeamInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "title" in data:
            team.title = data["title"]
            team.save()
        self._set_project(plan, data)
        self._set_tasks(plan, team, data)
        moved = "deadline" in data and data["deadline"] != plan.deadline
        if moved:
            plan.deadline = data["deadline"]
        plan.save()
        if moved and plan.deadline:
            self._announce_deadline(team, plan)
        return self._team_response(team.pk)

    def destroy(self, request, pk=None):
        team = self.get_object()
        self.allow(self.access.manage(team), "Удалить мини-команду может куратор, тимлидер или президент.")
        team.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"], url_path="candidates")
    def new_team_candidates(self, request):
        """Из кого выбрать ответственного для новой мини-команды: ?parent=direction:3"""
        kind, _, parent_id = request.query_params.get("parent", "").partition(":")
        own = {"direction": self.access.directions, "command": self.access.commands}.get(kind, [])
        parent = next((item for item in own if str(item.pk) == parent_id), None)
        self.allow(parent is not None)
        return Response(_people(candidates(MiniTeam(**{kind: parent}))))

    @action(detail=True, methods=["get"])
    def tasks(self, request, pk=None):
        """Задания клуба, из которых мини-куратор выбирает, за что давать баллы."""
        team = self.get_object()
        self.allow(self.access.lead(team))
        return Response([task_data(task) for task in allowed_tasks(team)])

    @action(detail=True, methods=["get"], url_path="candidates")
    def member_candidates(self, request, pk=None):
        team = self.get_object()
        self.allow(self.access.lead(team))
        return Response(_people(candidates(team).exclude(miniteam_roles__miniteam=team)))

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def members(self, request, pk=None):
        """Добавить волонтёра или поменять его должности."""
        team = self.get_object()
        self.allow(self.access.lead(team), "Состав собирает мини-куратор.")
        roles = request.data.get("roles", ["member"])
        if not isinstance(roles, list) or not roles or any(role not in NAMES for role in roles):
            raise ValidationError({"roles": "Выберите хотя бы одну должность."})
        volunteer_id = _int(request.data.get("volunteer"))
        current = team.memberships.filter(volunteer=volunteer_id).first()
        if ("mini_curator" in roles) != bool(current and "mini_curator" in roles_of(current)):
            self._allow_leader_change(team)
        if current:
            set_roles(current, roles)
        else:
            volunteer = candidates(team).filter(pk=volunteer_id).first()
            if volunteer is None:
                raise ValidationError({"volunteer": "Выберите волонтёра из этого направления или команды."})
            membership = MiniTeamMembership(miniteam=team, volunteer=volunteer, assigned_by=request.user)
            set_roles(membership, roles)
            send(Volunteer.objects.filter(pk=volunteer.pk), f"Вас добавили в мини-команду «{team.title}»",
                 roles_display(membership), BASE_URL)
        return self._team_response(team.pk)

    def _allow_leader_change(self, team):
        self.allow(self.access.manage(team), "Мини-куратора назначает и снимает куратор.")

    @action(detail=True, methods=["post"], url_path="remove-member")
    def remove_member(self, request, pk=None):
        team = self.get_object()
        self.allow(self.access.lead(team), "Состав собирает мини-куратор.")
        membership = get_object_or_404(team.memberships, volunteer=_int(request.data.get("volunteer")))
        if "mini_curator" in roles_of(membership):
            self._allow_leader_change(team)
        with transaction.atomic():
            # Его спонсоры без вердикта освобождаются, чтобы их взял кто-то другой
            for sponsor in team.sponsors.filter(assigned_volunteer=membership.volunteer,
                                                status__in=("pending", "review")):
                sponsor.assigned_volunteer = None
                sponsor.save()
            membership.delete()
        return self._team_response(team.pk)

    @action(detail=True, methods=["post"])
    def sponsors(self, request, pk=None):
        team = self.get_object()
        self.allow(self.access.fill(team), "Базу заполняют базист, мини-куратор и куратор.")
        serializer = SponsorInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _check_assignee(team, serializer.validated_data)
        serializer.save(miniteam=team)
        return self._team_response(team.pk, status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def excel(self, request):
        """База, которую человек может скачать, или одна мини-команда из неё (?team=)."""
        found = self.access.exports()
        if team := request.query_params.get("team"):
            found = found.filter(pk=team) if team.isdigit() else found.none()
            self.allow(found.exists(), "Эту таблицу скачивают президент, куратор, базист и мини-куратор.")
        self.allow(self.access.export_scope, "Базу скачивают президент, кураторы, мини-кураторы и базисты.")
        teams = list(teams_with_data(found))
        response = HttpResponse(workbook(teams), content_type=XLSX)
        response["Content-Disposition"] = f'attachment; filename="sponsors-{timezone.localdate():%Y-%m-%d}.xlsx"'
        return response


class SponsorViewSet(BaseViewSet):
    """Одна строка таблицы: правка, ежедневная отметка, история."""

    def get_queryset(self):
        return SponsorTask.objects.filter(miniteam__in=self.access.teams()).select_related("miniteam")

    def _respond(self, sponsor):
        view = TeamViewSet(request=self.request)
        return view._team_response(sponsor.miniteam_id)

    def partial_update(self, request, pk=None):
        sponsor = self.get_object()
        self.allow(self.access.fill(sponsor.miniteam), "Базу заполняют базист, мини-куратор и куратор.")
        serializer = SponsorInputSerializer(sponsor, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        _check_assignee(sponsor.miniteam, serializer.validated_data, sponsor.assigned_volunteer_id)
        serializer.save()
        return self._respond(sponsor)

    def destroy(self, request, pk=None):
        sponsor = self.get_object()
        self.allow(self.access.fill(sponsor.miniteam), "Удалить спонсора может базист, мини-куратор или куратор.")
        sponsor.delete()
        return self._respond(sponsor)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def check(self, request, pk=None):
        """Отметка за сегодня. Волонтёр отмечает только закреплённых за ним спонсоров и получает за это заявку на баллы."""
        sponsor = get_object_or_404(self.get_queryset().select_for_update(of=("self",)), pk=pk)
        fill = self.access.fill(sponsor.miniteam)
        self.allow(fill or sponsor.assigned_volunteer_id == request.user.pk, "Этот спонсор закреплён не за вами.")
        previous = sponsor.status
        self.allow(fill or previous not in FINAL,
                   "Вердикт уже есть. Исправить его может базист, мини-куратор или куратор.")
        serializer = CheckinInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sponsor.status = data["status"]
        if "comment" in data:
            sponsor.comment = data["comment"]
        sponsor.save()
        checkin, _ = SponsorCheckin.objects.update_or_create(
            sponsor=sponsor, date=timezone.localdate(),
            defaults={"volunteer": request.user, "status": sponsor.status, "comment": sponsor.comment or ""})
        claim_points(checkin, previous, request.user)
        return self._respond(sponsor)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        checkins = self.get_object().checkins.select_related("volunteer")
        return Response([{"date": c.date, "status": c.status, "comment": c.comment,
                          "volunteer": person_name(c.volunteer)} for c in checkins])


class ProjectViewSet(BaseViewSet):
    """Проекты мини-команд: куратор дополняет черновик и публикует его на сайте."""

    serializer_class = ProjectFormSerializer

    def get_queryset(self):
        return _projects(self.access)

    def list(self, request):
        projects = self.get_queryset().order_by("is_published", "is_archived", "-time_start", "name")
        return Response({
            "projects": self.get_serializer(projects, many=True).data,
            "directions": [{"id": d.pk, "name": d.name} for d in ProjectDirection.objects.order_by("name")],
            "categories": [{"id": key, "name": name} for key, name in Project.CATEGORY_CHOICES],
        })

    def partial_update(self, request, pk=None):
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def destroy(self, request, pk=None):
        """Мини-команды проекта и их базы спонсоров остаются, но уже без проекта."""
        project = self.get_object()
        own = _managed(self.access)
        shared = (project.plans.exclude(miniteam__in=MiniTeam.objects.filter(own)).exists()
                  or project.owners.exclude(own).exists())
        self.allow(self.access.is_management or not shared,
                   "Проект общий с другим направлением или командой. Удалить его может президент.")
        try:
            project.delete()
        except ProtectedError:
            raise ValidationError({"detail": "В кассе проекта есть записи о деньгах. Сначала их должен убрать тот, кто внёс, или президент."})
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        project = self.get_object()
        if missing := project.missing_fields():
            raise ValidationError({"detail": f"Сначала заполните: {', '.join(missing).lower()}."})
        if not project.is_published:
            project.is_published = True
            project.save()
        return Response(self.get_serializer(project).data)


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _people(people):
    return [{"id": p.pk, "name": person_name(p)} for p in people]


def _check_assignee(team, data, current_id=None):
    """Спонсора ведёт участник мини-команды."""
    volunteer = data.get("assigned_volunteer")
    if volunteer and volunteer.pk != current_id and not team.memberships.filter(volunteer=volunteer).exists():
        raise ValidationError({"assigned_volunteer": "Сначала добавьте волонтёра в мини-команду."})

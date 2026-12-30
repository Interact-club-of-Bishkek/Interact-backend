from rest_framework import serializers

from projects.models import Project
from teamtasks.services import board
from users.models import SponsorTask

from .claims import task_data
from .roles import ORDER, roles_display, roles_of
from .services import FINAL, needs_checkin, parent_of, person_name, plan_of, report


class SponsorInputSerializer(serializers.ModelSerializer):
    """Строка таблицы, которую заполняет базист."""

    class Meta:
        model = SponsorTask
        fields = ["sponsor_name", "contact_info", "comment", "assigned_volunteer"]
        extra_kwargs = {"contact_info": {"max_length": 1000}, "comment": {"max_length": 1000}}


class CheckinInputSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=SponsorTask.STATUS_CHOICES)
    comment = serializers.CharField(max_length=1000, allow_blank=True, required=False)


class ProjectFormSerializer(serializers.ModelSerializer):
    """Проект в кабинете куратора: черновику достаточно названия, остальное дополняют потом."""

    class Meta:
        model = Project
        fields = ["id", "name", "title", "image", "direction", "category", "price", "phone_number", "address",
                  "time_start", "time_end", "slug", "is_published", "is_archived"]
        read_only_fields = ["slug", "is_published", "is_archived"]
        extra_kwargs = {"price": {"min_value": 0}}

    def validate(self, data):
        def value(name):
            return data[name] if name in data else getattr(self.instance, name, None)

        if value("time_start") and value("time_end") and value("time_start") >= value("time_end"):
            raise serializers.ValidationError({"time_end": "Время конца должно быть позже начала."})
        if self.instance and self.instance.is_published:
            emptied = [name for name in data if name in ("title", "image", "category", "phone_number", "address",
                                                         "time_start", "time_end") and not data[name]]
            if emptied:
                raise serializers.ValidationError({emptied[0]: "Проект уже на сайте, это поле нельзя оставить пустым."})
        return data

    def to_representation(self, project):
        return {**super().to_representation(project), "missing": project.missing_fields()}


def team_data(team, access, today):
    plan = plan_of(team)
    key, name = parent_of(team)
    project = plan.project if plan else None
    fill = access.fill(team)
    user_id = access.user.pk
    return {
        "id": team.pk,
        "title": team.title,
        "parent": {"key": key, "name": name},
        "project": project and {"id": project.pk, "name": project.name, "is_published": project.is_published},
        "deadline": f"{plan.deadline:%H:%M}" if plan and plan.deadline else None,
        "daily_task": task_data(plan.daily_task) if plan else None,
        "agreed_task": task_data(plan.agreed_task) if plan else None,
        "rights": {"manage": access.manage(team), "lead": access.lead(team), "fill": fill,
                   "export": access.export(team)},
        "members": [{"id": m.volunteer_id, "name": person_name(m.volunteer), "roles": roles_of(m),
                     "role_display": roles_display(m)}
                    for m in sorted(team.memberships.all(),
                                    key=lambda m: (ORDER.index(roles_of(m)[0]), person_name(m.volunteer)))],
        "sponsors": [sponsor_data(s, plan, today,
                                  can_check=fill or s.assigned_volunteer_id == user_id and s.status not in FINAL,
                                  mine=s.assigned_volunteer_id == user_id)
                     for s in sorted(team.sponsors.all(), key=lambda s: (s.created_at, s.pk))],
        "tasks": board(team, access),
        "report": report(team, today),
    }


def sponsor_data(sponsor, plan, today, can_check, mine):
    last = max(sponsor.checkins.all(), key=lambda c: c.date, default=None)
    return {
        "id": sponsor.pk,
        "name": sponsor.sponsor_name,
        "contact": sponsor.contact_info,
        "status": sponsor.status,
        "comment": sponsor.comment or "",
        "volunteer": sponsor.assigned_volunteer_id and {"id": sponsor.assigned_volunteer_id,
                                                        "name": person_name(sponsor.assigned_volunteer)},
        "last_checkin": last and last.date,
        "claimed": bool(last and last.date == today and (last.submission_id or last.agreed_submission_id)),
        "needs_checkin": needs_checkin(sponsor, plan, today),
        "can_check": can_check,
        "mine": mine,
    }

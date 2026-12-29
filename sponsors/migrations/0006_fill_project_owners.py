"""
Записывает, чьи проекты у нынешних мини-команд, и возвращает кураторам проекты,
которые пропали из их списка после удаления мини-команды. Чьими они были, известно из журнала изменений.
"""
import json
import re

from django.db import migrations


def _linked_id(log, name):
    """Номер из записи журнала вида «Турнир (#12)»."""
    try:
        value = json.loads(log.changes or "{}")[name]["old"]
    except (ValueError, KeyError, TypeError):
        return None
    found = re.search(r"#(\d+)\)?$", value or "")
    return int(found[1]) if found else None


def fill(apps, schema_editor):
    from users.models import MiniTeam

    Owner = apps.get_model("sponsors", "ProjectOwner")
    Plan = apps.get_model("sponsors", "MiniTeamPlan")
    Project = apps.get_model("projects", "Project")
    Direction = apps.get_model("directions", "VolunteerDirection")
    Command = apps.get_model("commands", "Command")
    Log = apps.get_model("logs", "ActionLog")

    # Настоящая модель: у users нет миграций в репозитории, и в истории на сервере её поля могут отставать
    parents = {pk: parent for pk, *parent in MiniTeam.objects.values_list("pk", "direction_id", "command_id")}
    owners = {(project, *parents[team]) for project, team in
              Plan.objects.filter(project__isnull=False).values_list("project_id", "miniteam_id")}

    deleted = Log.objects.filter(action="delete")
    teams = {log.object_id: (_linked_id(log, "direction"), _linked_id(log, "command"))
             for log in deleted.filter(model_label="users.miniteam")}
    for log in deleted.filter(model_label="sponsors.miniteamplan"):
        project, team = _linked_id(log, "project"), _linked_id(log, "miniteam")
        if project and team in teams:
            owners.add((project, *teams[team]))

    projects = set(Project.objects.values_list("pk", flat=True))
    directions = set(Direction.objects.values_list("pk", flat=True)) | {None}
    commands = set(Command.objects.values_list("pk", flat=True)) | {None}
    for project, direction, command in owners:
        if project in projects and direction in directions and command in commands and (direction or command):
            Owner.objects.get_or_create(project_id=project, direction_id=direction, command_id=command)


class Migration(migrations.Migration):

    dependencies = [("sponsors", "0005_projectowner"), ("logs", "0003_audit_fields")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]

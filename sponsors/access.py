"""Кто что может в мини-командах."""
from functools import cached_property

from django.db.models import Q

from commands.models import Command
from directions.models import VolunteerDirection
from interact.permissions import is_management
from users.models import MiniTeam, MiniTeamMembership, Volunteer

from .roles import roles_of


class Access:
    """
    Права одного человека. Каждый следующий уровень включает предыдущие:

    view    видит таблицу мини-команды и доску задач — любой её участник (member);
    fill    заполняет спонсоров и назначает волонтёров — базист (своей мини-команды или с ролью «Базист»);
    lead    собирает состав, ставит дедлайн и задачи на доске — мини-куратор;
    manage  создаёт и удаляет мини-команду, ведёт её проект — куратор направления, лидер команды, администрация.

    Excel (exports) отдельно от уровней: администрация скачивает всё, куратор и базист — своё направление,
    мини-куратор — свои мини-команды. Базист с ролью на весь клуб заполняет все базы, но скачивает только
    направления из своего профиля.
    """

    def __init__(self, user):
        self.user = user
        self.is_management = is_management(user)
        self.is_basist = getattr(user, "role", "") == "basist"

    @cached_property
    def _roles(self):
        """{id мини-команды: должности в ней}"""
        own = MiniTeamMembership.objects.filter(volunteer=self.user).prefetch_related("extra_roles")
        return {m.miniteam_id: roles_of(m) for m in own}

    @cached_property
    def directions(self):
        """Направления, которыми человек руководит."""
        found = VolunteerDirection.objects.order_by("name")
        return list(found if self.is_management else found.filter(responsible=self.user))

    @cached_property
    def commands(self):
        """Команды: свои и команды своих направлений."""
        found = Command.objects.order_by("title")
        if not self.is_management:
            found = found.filter(Q(leader=self.user) | Q(direction__responsible=self.user)).distinct()
        return list(found)

    @cached_property
    def _direction_ids(self):
        return {d.pk for d in self.directions}

    @cached_property
    def _command_ids(self):
        return {c.pk for c in self.commands}

    @property
    def can_create(self):
        return bool(self.directions or self.commands)

    def manage(self, team):
        return (self.is_management or team.direction_id in self._direction_ids
                or team.command_id in self._command_ids)

    def lead(self, team):
        return self.manage(team) or "mini_curator" in self._roles.get(team.pk, ())

    def member(self, team):
        return team.pk in self._roles

    def fill(self, team):
        return self.lead(team) or self.is_basist or "basist" in self._roles.get(team.pk, ())

    def teams(self):
        found = MiniTeam.objects.all()
        if self.is_management or self.is_basist:
            return found
        return found.filter(Q(pk__in=list(self._roles)) | Q(direction__in=self._direction_ids)
                            | Q(command__in=self._command_ids))

    @cached_property
    def _basist_parents(self):
        """(направления, команды без направления), где человек базист."""
        own = MiniTeam.objects.filter(pk__in=[pk for pk, roles in self._roles.items() if "basist" in roles])
        directions, commands = set(), set()
        for direction, command, command_direction in own.values_list("direction", "command", "command__direction"):
            if direction or command_direction:
                directions.add(direction or command_direction)
            elif command:
                commands.add(command)
        if self.is_basist:
            directions.update(self.user.direction.values_list("pk", flat=True))
        return directions, commands

    def exports(self):
        """Мини-команды, базу которых человек может скачать."""
        if self.is_management:
            return MiniTeam.objects.all()
        directions, commands = self._basist_parents
        directions = directions | self._direction_ids
        return MiniTeam.objects.filter(
            Q(direction__in=directions) | Q(command__direction__in=directions)
            | Q(command__in=commands | self._command_ids)
            | Q(pk__in=[pk for pk, roles in self._roles.items() if "mini_curator" in roles]))

    @cached_property
    def _export_ids(self):
        return set(self.exports().values_list("pk", flat=True))

    def export(self, team):
        return self.is_management or team.pk in self._export_ids

    @property
    def export_scope(self):
        """Что скачивает общая кнопка: всё, направление или только отдельные мини-команды."""
        if self.is_management:
            return "all"
        if self._direction_ids or self._basist_parents[0]:
            return "direction"
        return "team" if self._export_ids else None


def candidates(team):
    """Кого можно взять в мини-команду: волонтёры её направления или команды."""
    people = Volunteer.objects.filter(is_active=True)
    own = Q()
    if team.direction_id:
        own |= Q(direction=team.direction_id)
    if team.command_id:
        own |= Q(volunteer_commands=team.command_id)
    return people.filter(own).distinct().order_by("name", "login") if own else people.none()

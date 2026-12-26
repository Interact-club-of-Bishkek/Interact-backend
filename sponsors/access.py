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

    view    видит таблицу мини-команды — любой её участник;
    fill    заполняет спонсоров и назначает волонтёров — базист (своей мини-команды или с ролью «Базист»);
    lead    собирает состав и ставит дедлайн — мини-куратор;
    manage  создаёт и удаляет мини-команду, ведёт её проект — куратор направления, лидер команды, администрация.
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

    def fill(self, team):
        return self.lead(team) or self.is_basist or "basist" in self._roles.get(team.pk, ())

    def teams(self):
        found = MiniTeam.objects.all()
        if self.is_management or self.is_basist:
            return found
        return found.filter(Q(pk__in=list(self._roles)) | Q(direction__in=self._direction_ids)
                            | Q(command__in=self._command_ids))


def candidates(team):
    """Кого можно взять в мини-команду: волонтёры её направления или команды."""
    people = Volunteer.objects.filter(is_active=True)
    own = Q()
    if team.direction_id:
        own |= Q(direction=team.direction_id)
    if team.command_id:
        own |= Q(volunteer_commands=team.command_id)
    return people.filter(own).distinct().order_by("name", "login") if own else people.none()

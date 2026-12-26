"""
Должности в мини-команде. У одного человека их может быть несколько.

Главная лежит в MiniTeamMembership.role, остальные — в ExtraRole.
"""
from django.db.models import Q

from users.models import MiniTeamMembership

NAMES = dict(MiniTeamMembership.ROLE_CHOICES)
ORDER = ("mini_curator", "basist", "member")


def roles_of(membership):
    """Все должности участника, главная первой."""
    own = {membership.role, *(extra.role for extra in membership.extra_roles.all())}
    return [role for role in ORDER if role in own]


def roles_display(membership):
    return ", ".join(NAMES[role] for role in roles_of(membership))


def set_roles(membership, roles):
    """Сохраняет участника с этими должностями."""
    main, *extras = [role for role in ORDER if role in roles]
    if membership.pk is None or membership.role != main:
        membership.role = main
        membership.save()
    for extra in membership.extra_roles.all():
        if extra.role in extras:
            extras.remove(extra.role)
        else:
            extra.delete()
    for role in extras:
        membership.extra_roles.create(role=role)


def with_roles(memberships, roles):
    """Участники, у которых есть хотя бы одна из должностей."""
    return memberships.filter(Q(role__in=roles) | Q(extra_roles__role__in=roles)).distinct()

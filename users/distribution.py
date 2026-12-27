"""Распределение волонтёров по направлениям: поровну и с учётом порядка желаний."""
import random
from collections import defaultdict

from django.db import transaction

from .models import Volunteer

MAX_WISHES = 4


def save_wishes(volunteer, direction_ids):
    """
    Сохраняет желания в том порядке, в котором их выбрали (первое самое желанное).

    Порядок держится на id строк связующей таблицы, поэтому старые строки удаляем,
    а новые добавляем по одной: add(1, 2, 3) порядок не гарантирует.
    """
    with transaction.atomic():
        Volunteer.objects.select_for_update().get(pk=volunteer.pk)  # двойное нажатие «Сохранить»
        volunteer.preferred_directions.clear()
        for direction_id in direction_ids:
            volunteer.preferred_directions.add(direction_id)


def wishes_of(volunteers):
    """{id волонтёра: [id направлений от самого желанного]}"""
    wishes = {v.pk: [] for v in volunteers}
    rows = Volunteer.preferred_directions.through.objects.filter(volunteer_id__in=list(wishes)).order_by("id")
    for volunteer_id, direction_id in rows.values_list("volunteer_id", "volunteerdirection_id"):
        wishes[volunteer_id].append(direction_id)
    return wishes


def distribute_evenly(wishes, direction_ids):
    """
    {id волонтёра: id направления}. Размеры направлений отличаются максимум на одного человека.
    При этом условии как можно меньше людей попадает мимо своих желаний, а среди таких
    вариантов выбирается тот, где желания исполняются по возможности первыми.

    Людей добавляем по одному. Если место занято, ищем самую выгодную цепочку перестановок:
    новый человек занимает место другого, тот переходит в следующее направление и так далее,
    пока не дойдём до свободного места (задача о назначениях, кратчайшие пути).
    """
    direction_ids = list(direction_ids)
    volunteers = list(wishes)
    # При равных условиях решает жребий, а не порядок в базе
    random.shuffle(direction_ids)
    random.shuffle(volunteers)

    base, extra = divmod(len(volunteers), len(direction_ids))
    outside = len(volunteers) * len(direction_ids) + 1  # дороже любой суммы номеров желаний
    keep_even = outside * (len(volunteers) + 1)  # дороже любого числа людей мимо желаний

    def cost(volunteer, direction):
        wished = wishes[volunteer]
        if direction in wished:
            return wished.index(direction)
        return outside if wished else 0

    costs = {v: {d: cost(v, d) for d in direction_ids} for v in volunteers}
    members = defaultdict(list)

    def seat_cost(direction):
        """Сначала заполняем обязательные места, потом по одному дополнительному; None — мест нет."""
        if len(members[direction]) < base:
            return -keep_even
        if len(members[direction]) == base and extra:
            return 0
        return None

    for newcomer in volunteers:
        # Самый дешёвый переход a -> b и кого для него пересадить
        moves = {
            (a, b): min(((costs[v][b] - costs[v][a], v) for v in members[a]), key=lambda move: move[0])
            for a in direction_ids if members[a] for b in direction_ids if a != b
        }
        best = dict(costs[newcomer])
        came_from = {}
        for _ in direction_ids:
            changed = False
            for (a, b), (price, volunteer) in moves.items():
                if best[a] + price < best[b]:
                    best[b] = best[a] + price
                    came_from[b] = (a, volunteer)
                    changed = True
            if not changed:
                break

        target = min((d for d in direction_ids if seat_cost(d) is not None), key=lambda d: best[d] + seat_cost(d))
        while target in came_from:
            source, volunteer = came_from[target]
            members[source].remove(volunteer)
            members[target].append(volunteer)
            target = source
        members[target].append(newcomer)

    return {v: d for d, people in members.items() for v in people}

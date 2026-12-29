from decimal import Decimal

from django.db.models import Count, DecimalField, Prefetch, Q, Sum, Value
from django.db.models.functions import Coalesce

from interact.permissions import is_management
from projects.models import Project

from .access import visible_entries
from .models import CashEntry


def _sum(kind, visible):
    return Coalesce(Sum("cash_entries__amount", filter=visible & Q(cash_entries__kind=kind)), Value(Decimal(0)),
                    output_field=DecimalField())


def projects_with_totals(user):
    """Все проекты, сначала новые. Суммы и записи только те, что видны человеку."""
    visible = Q(cash_entries__isnull=False) if is_management(user) else Q(cash_entries__created_by=user)
    return Project.objects.annotate(
        income=_sum(CashEntry.INCOME, visible),
        expense=_sum(CashEntry.EXPENSE, visible),
        entries_count=Count("cash_entries", filter=visible),
        # Чек нужен только к расходу
        no_receipt=Count("cash_entries",
                         filter=visible & Q(cash_entries__kind=CashEntry.EXPENSE, cash_entries__receipt="")),
    ).prefetch_related(Prefetch("cash_entries", visible_entries(user), to_attr="visible_entries")).order_by("-created_at", "-pk")


def totals(project):
    return {
        "id": project.pk,
        "name": project.name,
        "is_archived": project.is_archived,
        "income": project.income,
        "expense": project.expense,
        "balance": project.income - project.expense,
        "count": project.entries_count,
        "no_receipt": project.no_receipt,
    }

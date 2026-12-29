from decimal import Decimal

from django.db.models import Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce

from projects.models import Project

from .models import CashEntry


def _sum(kind):
    return Coalesce(Sum("cash_entries__amount", filter=Q(cash_entries__kind=kind)), Value(Decimal(0)),
                    output_field=DecimalField())


def projects_with_totals():
    """Все проекты с суммами, сначала новые."""
    return Project.objects.annotate(
        income=_sum(CashEntry.INCOME),
        expense=_sum(CashEntry.EXPENSE),
        entries_count=Count("cash_entries"),
        # Чек нужен только к расходу
        no_receipt=Count("cash_entries", filter=Q(cash_entries__kind=CashEntry.EXPENSE, cash_entries__receipt="")),
    ).order_by("-created_at", "-pk")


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

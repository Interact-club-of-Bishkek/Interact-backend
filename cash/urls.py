from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .views import CashEntryViewSet, CashExcelView, CashView

router = SimpleRouter()
router.register(r"entries", CashEntryViewSet, basename="cash-entry")

urlpatterns = [
    path("api/cash/", CashView.as_view(), name="cash"),
    path("api/cash/excel/", CashExcelView.as_view(), name="cash-excel"),
    path("api/cash/", include(router.urls)),
]

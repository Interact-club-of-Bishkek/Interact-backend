from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AppealViewSet

router = DefaultRouter()
router.register(r"feedback", AppealViewSet, basename="appeal")

urlpatterns = [
    path("api/", include(router.urls)),
]

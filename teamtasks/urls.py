from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import TaskViewSet

router = DefaultRouter()
router.register("board", TaskViewSet, basename="miniteam-board")

urlpatterns = [
    path("api/miniteams/", include(router.urls)),
]

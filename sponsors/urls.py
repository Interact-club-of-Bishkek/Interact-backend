from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ProjectViewSet, SponsorViewSet, TeamViewSet

router = DefaultRouter()
router.register("teams", TeamViewSet, basename="miniteam")
router.register("sponsors", SponsorViewSet, basename="miniteam-sponsor")
router.register("projects", ProjectViewSet, basename="miniteam-project")

urlpatterns = [
    path("api/miniteams/", include(router.urls)),
]

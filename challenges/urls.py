from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ChallengeViewSet

router = DefaultRouter()
router.register(r"challenges", ChallengeViewSet, basename="challenge")

urlpatterns = [
    path("api/", include(router.urls)),
]

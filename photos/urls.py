from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .views import ProjectPhotoViewSet, photos_page

router = SimpleRouter()
router.register(r"photos", ProjectPhotoViewSet, basename="photo")

urlpatterns = [
    path("photos/", photos_page, name="photos-html"),
    path("api/", include(router.urls)),
]

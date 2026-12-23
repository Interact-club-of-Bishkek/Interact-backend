from django.urls import path

from .views import NotificationsView, PushSubscriptionView

urlpatterns = [
    path("api/notifications/", NotificationsView.as_view(), name="notifications"),
    path("api/push/subscription/", PushSubscriptionView.as_view(), name="push-subscription"),
]

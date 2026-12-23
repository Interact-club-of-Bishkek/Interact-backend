from django.urls import path

from .views import AnnouncementView, NotificationsView, PushSubscriptionView

urlpatterns = [
    path("api/notifications/", NotificationsView.as_view(), name="notifications"),
    path("api/notifications/send/", AnnouncementView.as_view(), name="notifications-send"),
    path("api/push/subscription/", PushSubscriptionView.as_view(), name="push-subscription"),
]

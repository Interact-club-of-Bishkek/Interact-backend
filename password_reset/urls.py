from django.urls import path

from .views import PasswordResetConfirmView, PasswordResetRequestView

urlpatterns = [
    path("api/password-reset/request/", PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("api/password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
]

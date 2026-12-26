"""
Сброс пароля по коду из письма.

POST /api/password-reset/request/  {"identifier": "логин или email"}
POST /api/password-reset/confirm/  {"identifier": "...", "code": "123456", "new_password": "..."}
"""
import logging

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from . import services

logger = logging.getLogger(__name__)

GENERIC_SENT = ("Если такой аккаунт есть и у него указана почта, мы отправили на неё код. "
                f"Письма нет: проверьте «Спам» и адрес в профиле. За час приходит не больше "
                f"{services.MAX_CODES_PER_HOUR} писем. Если почта не указана или с ошибкой, обратитесь к куратору.")


class ResetRequestThrottle(AnonRateThrottle):
    scope = "password_reset"


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ResetRequestThrottle]

    def post(self, request):
        if not services.email_configured():
            # 400, а не 503: это не сбой сервера, и мониторинг не должен присылать ошибку
            return Response({"error": "Сброс пароля по почте пока не настроен. Обратитесь к куратору."},
                            status=status.HTTP_400_BAD_REQUEST)
        identifier = request.data.get("identifier", "")
        for volunteer in services.find_accounts(identifier):
            try:
                services.send_code(volunteer)
            except Exception:
                logger.exception("Не удалось отправить код сброса пароля волонтёру %s", volunteer.pk)
                return Response({"error": "Не получилось отправить письмо. Попробуйте позже."},
                                status=status.HTTP_502_BAD_GATEWAY)
        # Один и тот же ответ, есть аккаунт или нет: так нельзя проверить, чья почта зарегистрирована
        return Response({"detail": GENERIC_SENT})


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ResetRequestThrottle]

    def post(self, request):
        identifier = request.data.get("identifier", "")
        code = str(request.data.get("code", ""))
        new_password = request.data.get("new_password", "")
        if not new_password:
            return Response({"error": "Введите новый пароль"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(new_password)
        except ValidationError as e:
            return Response({"error": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)

        volunteer = services.confirm_code(identifier, code, new_password)
        if not volunteer:
            return Response({"error": "Неверный или просроченный код. Запросите новый."},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Пароль изменён. Войдите с новым паролем.", "login": volunteer.login})

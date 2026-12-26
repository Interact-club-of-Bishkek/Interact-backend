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

from users.serializers import suggest_email_domain

from . import services

logger = logging.getLogger(__name__)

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
        # Отвечаем прямо, что не так: регистрация и так сообщает, занят ли логин или email,
        # а общий ответ оставлял людей ждать письмо, которого не будет.
        identifier = request.data.get("identifier", "")
        matched = services.match_accounts(identifier)
        if not matched:
            domain = suggest_email_domain(str(identifier or "").strip().lower())
            hint = f"Может быть, @{domain}?" if domain else "Введите логин или ту же почту, что в профиле."
            return Response({"error": f"Аккаунт с таким логином или почтой не найден. {hint}"},
                            status=status.HTTP_400_BAD_REQUEST)
        accounts = [v for v in matched if v.email]
        if not accounts:
            return Response({"error": "В этом аккаунте не указана почта, код отправить некуда. "
                                      "Обратитесь к куратору."},
                            status=status.HTTP_400_BAD_REQUEST)
        sent_to = None
        for volunteer in accounts:
            try:
                if services.send_code(volunteer):
                    sent_to = volunteer.email
            except Exception:
                logger.exception("Не удалось отправить код сброса пароля волонтёру %s", volunteer.pk)
                return Response({"error": "Не получилось отправить письмо. Попробуйте позже."},
                                status=status.HTTP_502_BAD_GATEWAY)
        if sent_to is None:
            return Response({"error": f"Уже отправили {services.MAX_CODES_PER_HOUR} письма за час. "
                                      "Проверьте «Спам» или попробуйте через час."},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        return Response({"detail": f"Код отправлен на {services.mask_email(sent_to)}. "
                                   "Если письма нет, проверьте «Спам»."})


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

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.utils import timezone


class PasswordResetCode(models.Model):
    """Одноразовый код сброса пароля. Сам код не хранится, только его хэш."""

    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="password_reset_codes", verbose_name="Волонтер")
    code_hash = models.CharField(max_length=128)
    email = models.EmailField("Куда отправлен")
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    expires_at = models.DateTimeField("Действует до")
    attempts = models.PositiveSmallIntegerField("Неверных попыток", default=0)
    used_at = models.DateTimeField("Использован", null=True, blank=True)

    class Meta:
        verbose_name = "Код сброса пароля"
        verbose_name_plural = "Коды сброса пароля"
        ordering = ["-created_at"]

    def set_code(self, code):
        self.code_hash = make_password(code)

    def check_code(self, code):
        return check_password(code, self.code_hash)

    @property
    def is_usable(self):
        from .services import MAX_ATTEMPTS
        return self.used_at is None and self.expires_at > timezone.now() and self.attempts < MAX_ATTEMPTS

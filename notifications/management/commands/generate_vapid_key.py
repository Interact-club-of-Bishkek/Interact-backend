import base64

from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Создаёт ключ для push-уведомлений (строка для .env). Меняйте его, только если он утёк: подписки сбросятся."

    def handle(self, *args, **options):
        secret = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big")
        self.stdout.write("VAPID_PRIVATE_KEY=" + base64.urlsafe_b64encode(secret).rstrip(b"=").decode())

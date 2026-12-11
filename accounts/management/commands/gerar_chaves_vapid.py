"""Gera um par de chaves VAPID para a notificação push.

Imprime as duas linhas prontas para o .env, no formato que os settings leem
(base64url; a privada como os 32 bytes "raw"). Não grava nada em disco nem no
banco: quem roda copia para o .env de produção, e o par some com o terminal.
"""

import base64

from cryptography.hazmat.primitives import serialization
from django.core.management.base import BaseCommand
from py_vapid import Vapid


def _base64url(dados):
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


class Command(BaseCommand):
    help = "Gera um par VAPID (VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY) para o .env."

    def handle(self, *args, **options):
        vapid = Vapid()
        vapid.generate_keys()
        publica = vapid.public_key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        privada = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
        self.stdout.write(f"VAPID_PUBLIC_KEY={_base64url(publica)}")
        self.stdout.write(f"VAPID_PRIVATE_KEY={_base64url(privada)}")

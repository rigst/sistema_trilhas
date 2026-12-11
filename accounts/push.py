"""Notificação push via Web Push padrão (VAPID), sem serviço intermediário.

O servidor assina cada envio com a chave privada VAPID e cifra o conteúdo com
as chaves da inscrição; quem entrega é o push service do próprio navegador
(FCM no Chrome, Mozilla no Firefox, Apple no Safari). O que chega ao service
worker (templates/sw.js, evento "push") é o JSON montado em `enviar_push`.

Aqui fica só a infraestrutura. Quem decide QUANDO mandar (lembrete de
ofensiva etc.) chama `enviar_push` de uma task.
"""

import json
import logging
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.templatetags.static import static
from pywebpush import WebPushException, webpush

from .models import PushSubscription

logger = logging.getLogger(__name__)

# O push service apaga a inscrição e passa a responder isto: 404 (Chrome) ou
# 410 Gone (padrão). Não adianta tentar de novo — o navegador desinscreveu.
STATUS_INSCRICAO_MORTA = (404, 410)

# Quanto tempo o push service guarda a mensagem se o aparelho estiver
# desligado. Sem TTL (o padrão do pywebpush é 0) ela some se não entregar na
# hora; mais que um dia e o lembrete de "hoje" chegaria velho.
TTL_PADRAO_S = 12 * 3600
TIMEOUT_S = 10


def push_configurado():
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


def endpoint_permitido(endpoint):
    """Só HTTPS e só para os push services conhecidos (ver
    PUSH_HOSTS_PERMITIDOS): o servidor faz POST nessa URL, que vem do cliente."""
    try:
        partes = urlsplit(endpoint)
    except ValueError:
        return False
    host = (partes.hostname or "").lower()
    if partes.scheme != "https" or not host:
        return False
    return any(host == h or host.endswith("." + h) for h in settings.PUSH_HOSTS_PERMITIDOS)


def _claims():
    contato = settings.VAPID_CLAIMS_EMAIL
    return {"sub": f"mailto:{contato}" if contato else settings.SITE_URL}


def enviar_push(subscription, titulo, corpo, url=None, ttl=TTL_PADRAO_S):
    """Manda uma notificação para UM dispositivo. Devolve True se o push
    service aceitou.

    Nunca levanta exceção por falha de entrega: quem chama é um laço sobre
    muitos usuários, e um aparelho com problema não pode parar os outros.
    Inscrição expirada (404/410) é apagada do banco aqui mesmo.
    """
    if not push_configurado():
        logger.warning("push: VAPID_PUBLIC_KEY/VAPID_PRIVATE_KEY ausentes; nada enviado")
        return False
    if not endpoint_permitido(subscription.endpoint):
        # Não deveria existir (a view recusa), mas o envio não confia no banco.
        logger.warning("push: endpoint fora dos push services conhecidos (id=%s)", subscription.pk)
        return False

    dados = {
        "titulo": titulo,
        "corpo": corpo,
        "url": url or "/",
        "icone": static("img/icon-192.png"),
    }
    try:
        webpush(
            subscription_info=subscription.como_subscription_info(),
            data=json.dumps(dados),
            vapid_private_key=settings.VAPID_PRIVATE_KEY,
            vapid_claims=_claims(),
            ttl=ttl,
            timeout=TIMEOUT_S,
        )
    except WebPushException as exc:
        if exc.status_code in STATUS_INSCRICAO_MORTA:
            PushSubscription.objects.filter(pk=subscription.pk).delete()
            logger.info("push: inscrição expirada removida (id=%s)", subscription.pk)
        else:
            logger.warning("push: falha ao enviar (id=%s): %s", subscription.pk, exc)
        return False
    except requests.RequestException as exc:
        logger.warning("push: push service inacessível (id=%s): %s", subscription.pk, exc)
        return False
    return True

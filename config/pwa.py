"""Apoio do servidor ao cache de páginas do service worker (templates/sw.js).

O SW guarda HTML por usuário, e o que impede uma página de um usuário de
aparecer para outro no mesmo navegador é saber de quem ela é. Este middleware
dá essa informação e protege o aquecimento em segundo plano:

- `X-Trilhas-Usuario` em toda resposta logada: um marcador opaco do usuário
  (HMAC do pk com o hash de sessão — muda também quando a senha muda). O SW
  só guarda páginas que o tragam, e apaga o cache inteiro quando ele muda ou
  some (logout, sessão expirada).
- Pedido com `X-Trilhas-SW: aquecer` é o SW buscando uma tela que ninguém está
  olhando. Se houver aviso (messages) ou diamante ainda não mostrado, responde
  204 sem renderizar: renderizar consumiria o aviso e marcaria o diamante como
  visto numa cópia que vai direto para o cache.
"""

from django.contrib import messages
from django.http import HttpResponse
from django.utils.crypto import salted_hmac

CABECALHO_DONO = "X-Trilhas-Usuario"
CABECALHO_SW = "X-Trilhas-SW"


def marcador_do_usuario(user) -> str:
    valor = f"{user.pk}:{user.get_session_auth_hash()}"
    return salted_hmac("config.pwa.dono", valor).hexdigest()[:32]


def _tem_pendencia(request) -> bool:
    # len() não marca as mensagens como lidas (só iterar marca).
    if len(messages.get_messages(request)):
        return True
    profile = getattr(request.user, "profile", None)
    vistos = request.session.get("diamantes_vistos")
    return profile is not None and vistos is not None and profile.diamantes > vistos


class DonoDaPaginaMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        logado = request.user.is_authenticated
        if logado and request.headers.get(CABECALHO_SW) == "aquecer" and _tem_pendencia(request):
            return HttpResponse(status=204)
        response = self.get_response(request)
        # request.user de novo: a view pode ter feito login ou logout.
        if request.user.is_authenticated:
            response[CABECALHO_DONO] = marcador_do_usuario(request.user)
        return response

"""Cliente mínimo da geração de imagem do Gemini (generateContent).

Sem SDK do Google: é um POST só, e urllib já atende (é o que o Pexels usa em
ai/services.py). `requests` existe no ambiente só como dependência transitiva,
e apoiar código nosso nela seria uma dependência nova não declarada.

A chave vai no cabeçalho `x-goog-api-key`, nunca na query string: a URL
aparece em log de proxy, em traceback do Sentry e na mensagem do HTTPError.
Nenhum log daqui inclui cabeçalhos.
"""

from __future__ import annotations

import base64
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

URL_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
TIMEOUT_S = 90
TENTATIVAS = 3
# Espera antes da 2ª e da 3ª tentativa. Curto de propósito: quem insiste mais
# é a task Celery, com o backoff dela.
ESPERAS_S = (2, 5)
# Uma imagem vem com ~1 MB em base64; 25 MB é folga sem deixar a memória solta.
TETO_RESPOSTA = 25 * 1024 * 1024
_STATUS_TRANSITORIOS = {408, 429, 500, 502, 503, 504}

# Ponto de troca para os testes não dormirem de verdade.
_dormir = time.sleep


class GeminiErro(Exception):
    """Falha da geração. `transitorio` diz se vale tentar de novo mais tarde."""

    def __init__(self, mensagem, *, transitorio=False):
        super().__init__(mensagem)
        self.transitorio = transitorio


def ligado():
    """A feature inteira depende da chave: sem ela, nada é gerado nem cobrado."""
    return bool(getattr(settings, "GEMINI_API_KEY", ""))


def _url():
    modelo = getattr(settings, "AI_MODEL_IMAGEM", "gemini-3.1-flash-image")
    return f"{URL_BASE}/{urllib.parse.quote(modelo, safe='-._')}:generateContent"


def _corpo(prompt, aspect):
    return json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["IMAGE"],
                "imageConfig": {"aspectRatio": aspect},
            },
        }
    ).encode()


def _extrair_imagem(dados):
    """Os bytes da primeira parte com imagem; GeminiErro definitivo se não houver
    (bloqueio de segurança, resposta só com texto)."""
    candidatos = dados.get("candidates") or []
    partes = ((candidatos[0] if candidatos else {}).get("content") or {}).get("parts") or []
    for parte in partes:
        inline = parte.get("inlineData") or parte.get("inline_data") or {}
        if inline.get("data"):
            uso = dados.get("usageMetadata") or {}
            logger.info(
                "gemini: imagem gerada (%s tokens de saída)", uso.get("candidatesTokenCount")
            )
            return base64.b64decode(inline["data"])
    motivo = (candidatos[0].get("finishReason") if candidatos else None) or (
        (dados.get("promptFeedback") or {}).get("blockReason")
    )
    raise GeminiErro(f"resposta sem imagem (motivo: {motivo or 'não informado'})")


def _uma_chamada(prompt, aspect):
    req = urllib.request.Request(
        _url(),
        data=_corpo(prompt, aspect),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": getattr(settings, "GEMINI_API_KEY", ""),
            "User-Agent": "sistema_trilhas/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read(TETO_RESPOSTA))


def _classificar(exc):
    """GeminiErro a partir da exceção de rede, sem levar a URL nem cabeçalhos."""
    if isinstance(exc, urllib.error.HTTPError):
        transitorio = exc.code in _STATUS_TRANSITORIOS
        return GeminiErro(f"HTTP {exc.code} do Gemini", transitorio=transitorio)
    if isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return GeminiErro(f"falha de rede: {type(exc).__name__}", transitorio=True)
    return GeminiErro(f"resposta inválida: {type(exc).__name__}")


def gerar_imagem(prompt: str, aspect: str = "4:5") -> bytes:
    """Gera uma imagem e devolve os bytes (PNG, como o Gemini entrega).

    429, 5xx e timeout: até TENTATIVAS chamadas, com espera curta entre elas.
    Qualquer outro 4xx é definitivo e não repete (repetir um 400 só gasta cota
    de requisição). Esgotadas as tentativas, GeminiErro com transitorio=True.
    """
    if not ligado():
        raise GeminiErro("GEMINI_API_KEY não configurada")
    ultimo = GeminiErro("nenhuma tentativa feita", transitorio=True)
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            return _extrair_imagem(_uma_chamada(prompt, aspect))
        except GeminiErro:
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as exc:
            ultimo = _classificar(exc)
        logger.warning("gemini: tentativa %s/%s falhou: %s", tentativa, TENTATIVAS, ultimo)
        if not ultimo.transitorio:
            raise ultimo
        if tentativa < TENTATIVAS:
            _dormir(ESPERAS_S[tentativa - 1])
    raise ultimo

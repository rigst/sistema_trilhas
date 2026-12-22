"""Auditoria por visão: o Claude olha a imagem gerada antes de ela aparecer.

Diferente das fotos do Pexels (ai/services.py:_auditar_fotos), aqui a falha da
chamada NÃO aprova às cegas: uma foto de banco ao menos é uma foto real, mas
uma imagem gerada pode ensinar errado (azul + amarelo dando marrom, palavra
com erro de grafia). Sem auditoria, a imagem não aparece.
"""

from __future__ import annotations

import base64
import logging

from ai import services as ia

logger = logging.getLogger(__name__)


class AuditoriaIndisponivel(Exception):
    """A chamada de auditoria falhou: a imagem fica guardada sem veredito."""


SCHEMA = {
    "type": "object",
    "properties": {
        "aprovada": {"type": "boolean"},
        "problemas": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["aprovada", "problemas"],
    "additionalProperties": False,
}

SYSTEM = (
    "Você revisa ilustrações geradas por IA para material didático, antes de elas "
    "chegarem ao aluno. Imagem errada ensina errado, então seja rigoroso. Aprove "
    "SOMENTE se tudo abaixo estiver certo:\n"
    "1. A imagem mostra de fato o que a descrição e a legenda dizem.\n"
    "2. Os fatos visuais estão corretos (ex.: em mistura de tintas, azul + amarelo "
    "dá verde, não marrom; a ordem das etapas faz sentido; proporções e cores "
    "plausíveis).\n"
    "3. Todo texto dentro da imagem é legível, curto, em português do Brasil e sem "
    "erro de grafia ou acentuação. Letras deformadas ou palavras inventadas reprovam.\n"
    "4. Em passo a passo e comparações, os painéis são coerentes entre si (mesmo "
    "assunto, mesmo enquadramento, progressão visível) e na ordem certa.\n"
    "5. Não há marca d'água, logotipo, assinatura nem moldura.\n"
    'Em "problemas", liste cada defeito encontrado numa frase objetiva que sirva '
    "de instrução de correção para quem vai gerar de novo (vazio se aprovada). "
    "Responda em português."
)


def auditar(descricao: str, legenda: str, imagem: bytes, media_type: str, profile=None):
    """Devolve (aprovada, problemas). Levanta AuditoriaIndisponivel se a chamada
    falhar ou vier fora do formato; os tokens são debitados do balde geral."""
    conteudo = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": media_type,
                "data": base64.b64encode(imagem).decode(),
            },
        },
        {
            "type": "text",
            "text": (
                f"Descrição pedida ao gerador: {descricao}\n"
                f"Legenda que vai embaixo da imagem: {legenda or '(sem legenda)'}\n\n"
                "Revise a imagem acima pelos critérios do sistema."
            ),
        },
    ]
    try:
        data = ia._gerar_json(
            SYSTEM,
            conteudo,
            SCHEMA,
            profile,
            model=ia._model_geral(),
            effort="low",
            max_tokens=2000,
        )
    except Exception as exc:
        logger.warning("auditoria de ilustração indisponível", exc_info=True)
        raise AuditoriaIndisponivel(str(exc)[:300]) from exc
    aprovada = data.get("aprovada")
    if not isinstance(aprovada, bool):
        raise AuditoriaIndisponivel("veredito fora do formato")
    problemas = [str(p).strip() for p in data.get("problemas") or [] if str(p).strip()]
    return aprovada, problemas

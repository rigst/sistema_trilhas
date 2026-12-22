"""Perfil visual da trilha: quantas ilustrações o conteúdo pode pedir.

A IA decide o perfil no sumário (Trilha.perfil_visual). Daqui saem o limite
por tópico, a instrução anexada ao pedido do subtópico e a poda do texto
gerado: em trilha conceitual o prompt nem fala de ilustração, e um marcador
que apareça mesmo assim é removido antes de o texto ser salvo.
"""

from __future__ import annotations

import re

from ai import prompts

from .marcador import MARCADOR_RE, MAX_POR_SUBTOPICO

CONCEITUAL = "conceitual"
MISTO = "misto"
PRATICO = "pratico"

LIMITES = {CONCEITUAL: 0, MISTO: 2, PRATICO: MAX_POR_SUBTOPICO}

# O marcador ocupa uma linha própria: ao remover, a linha vai junto, para não
# sobrar parágrafo vazio no card.
_LINHA_RE = re.compile(r"[ \t]*" + MARCADOR_RE.pattern + r"[ \t]*\n?")


def normalizar(valor):
    """Perfil válido; qualquer outra coisa vira conceitual (não gasta imagem)."""
    return valor if valor in LIMITES else CONCEITUAL


def limite(perfil):
    return LIMITES[normalizar(perfil)]


def instrucao(perfil, maximo=None):
    """Trecho do pedido de ilustrações; vazio em trilha conceitual.

    `maximo` encolhe o limite do perfil (o botão retroativo usa a cota que
    sobrou no mês)."""
    perfil = normalizar(perfil)
    n = limite(perfil) if maximo is None else min(limite(perfil), maximo)
    if not n:
        return ""
    quantidade = prompts.QUANTIDADE_ILUSTRACOES[perfil].format(limite=n)
    if n < 2:
        quantidade = "No MÁXIMO 1 ilustração"
    return prompts.INSTRUCAO_ILUSTRACAO.format(limite=n, quantidade=quantidade)


def podar(texto, maximo):
    """Mantém os `maximo` primeiros marcadores de ilustração e remove o resto."""
    if not texto or "{{" not in texto:
        return texto
    vistos = 0

    def _rep(m):
        nonlocal vistos
        vistos += 1
        return m.group(0) if vistos <= maximo else ""

    return _LINHA_RE.sub(_rep, texto)


def ajustar(texto, perfil):
    """Poda o texto recém-gerado ao limite do perfil da trilha."""
    return podar(texto, limite(perfil))


def tem_marcador(texto):
    return bool(texto) and MARCADOR_RE.search(texto) is not None

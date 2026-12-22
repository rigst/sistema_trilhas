"""Marcador {{ilustracao: descrição | legenda}} no Markdown do conteúdo.

A IA que escreve o texto só marca ONDE uma imagem explicativa ajuda e O QUE
ela deve mostrar; a geração acontece depois, fora do caminho do texto. Aqui
ficam o parser (usado no registro dos pedidos) e a troca do marcador pelo HTML
do estado atual de cada ilustração (usada na leitura).
"""

from __future__ import annotations

import html
import re

from . import gemini
from .prompt import MAX_DESCRICAO, MAX_LEGENDA, hash_prompt, montar_prompt, normalizar

# Mesmo desenho do _FOTO_MARCADOR_RE (ai/services.py): os grupos trazem os
# espaços das pontas e quem usa faz o strip. Um `\s*` colado a um grupo que
# também aceita espaço dava backtracking quadrático; e como nenhum grupo aceita
# `{` ou `}`, uma tentativa que falha para no próximo `{`, então texto
# adversarial (marcador aberto sem fechar, repetido) continua linear.
MARCADOR_RE = re.compile(r"\{\{\s*ilustra(?:ção|cao):([^|{}]+)(?:\|([^{}]*))?\}\}")

MAX_POR_SUBTOPICO = 4
SELO = "Ilustração gerada por IA"


def extrair(texto):
    """[(descrição, legenda)] dos primeiros MAX_POR_SUBTOPICO marcadores."""
    if not texto or "{{" not in texto:
        return []
    itens: list[tuple[str, str]] = []
    for m in MARCADOR_RE.finditer(texto):
        if len(itens) == MAX_POR_SUBTOPICO:
            break
        descricao = normalizar(m.group(1), MAX_DESCRICAO)
        if descricao:
            itens.append((descricao, normalizar(m.group(2) or "", MAX_LEGENDA).rstrip(".")))
    return itens


def _figura(ilu):
    legenda = html.escape(ilu.legenda or ilu.descricao[:120])
    return (
        '\n\n<figure class="ilustracao-ia">'
        f'<img src="{html.escape(ilu.imagem.url)}" alt="{legenda}" loading="lazy" '
        f'width="{ilu.largura or ""}" height="{ilu.altura or ""}">'
        f'<figcaption>{legenda} <small class="ilustracao-ia__selo">{SELO}</small>'
        "</figcaption></figure>\n\n"
    )


def _carregando(legenda):
    texto = html.escape(legenda) if legenda else "Ilustração"
    return (
        '\n\n<div class="ilustracao-ia ilustracao-ia--carregando">'
        f"<p>{texto}: gerando a imagem…</p></div>\n\n"
    )


def substituir_ilustracoes(texto: str) -> str:
    """Troca cada marcador pelo estado atual da ilustração correspondente.

    Pronta: <figure> com a imagem, legenda e o selo de IA. Pendente ou gerando:
    um aviso de carregamento. Reprovada, erro, sem pedido registrado (cota
    esgotada, além do limite de 4) ou feature desligada: o marcador some. A
    saída é Markdown com blocos HTML e passa pela allowlist do mdrender.

    A busca é pelo hash do prompt, não pelo subtópico: é o mesmo cache da
    geração, e ilustração não é dado de ninguém (a mesma imagem pode servir a
    dois textos que pedem a mesma coisa).
    """
    if not texto or "{{" not in texto:
        return texto
    itens = extrair(texto) if gemini.ligado() else []
    hashes = [hash_prompt(montar_prompt(d, legenda)) for d, legenda in itens]
    from .models import Ilustracao

    por_hash = {i.prompt_hash: i for i in Ilustracao.objects.filter(prompt_hash__in=hashes)}
    fila = iter(zip(itens, hashes, strict=True))

    def _rep(m):
        if not normalizar(m.group(1), MAX_DESCRICAO):
            return ""
        proximo = next(fila, None)
        if proximo is None:
            return ""
        (_descricao, legenda), h = proximo
        ilu = por_hash.get(h)
        if ilu is None:
            return ""
        if ilu.status == Ilustracao.Status.PRONTA and ilu.imagem:
            return _figura(ilu)
        if ilu.status in (Ilustracao.Status.PENDENTE, Ilustracao.Status.GERANDO):
            return _carregando(legenda)
        return ""

    return MARCADOR_RE.sub(_rep, texto)

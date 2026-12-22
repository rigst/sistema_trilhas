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
# O fechamento aceita uma chave só: na validação real o modelo escreveu
# "{{ilustracao: ... | legenda}", e o marcador não reconhecido aparecia cru
# na leitura e não virava pedido.
MARCADOR_RE = re.compile(r"\{\{\s*ilustra(?:ção|cao):([^|{}]+)(?:\|([^{}]*))?\}\}?")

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


def chave(prompt_hash):
    """Identificador público da ilustração no HTML (data-ilustracao)."""
    return prompt_hash[:16]


def figura_html(ilu):
    legenda = html.escape(ilu.legenda or ilu.descricao[:120])
    return (
        f'<figure class="ilustracao-ia" data-ilustracao="{chave(ilu.prompt_hash)}">'
        f'<img src="{html.escape(ilu.imagem.url)}" alt="{legenda}" loading="lazy" '
        f'width="{ilu.largura or ""}" height="{ilu.altura or ""}">'
        f'<figcaption>{legenda} <small class="ilustracao-ia__selo">{SELO}</small>'
        "</figcaption></figure>"
    )


def _carregando(legenda, prompt_hash):
    texto = html.escape(legenda) if legenda else "Ilustração"
    return (
        '<div class="ilustracao-ia ilustracao-ia--carregando" '
        f'data-ilustracao="{chave(prompt_hash)}">'
        '<div class="ilustracao-ia__quadro"></div>'
        f'<p class="ilustracao-ia__aviso">{texto}'
        ' <small class="ilustracao-ia__selo">Gerando a ilustração…</small></p></div>'
    )


# Os status são os de Ilustracao.Status. O model é importado só dentro de
# estados(): este módulo é carregado pelo ai.services (via perfil) antes de o
# registro de apps estar pronto.
_EM_ANDAMENTO = ("pendente", "gerando")


def esta_pronta(ilu):
    return ilu is not None and ilu.status == "pronta" and bool(ilu.imagem)


def em_andamento(ilu):
    return ilu is not None and ilu.status in _EM_ANDAMENTO


def estados(texto):
    """[(hash, legenda, Ilustracao ou None)] dos marcadores válidos, em ordem.

    A busca é pelo hash do prompt, não pelo subtópico: é o mesmo cache da
    geração, e ilustração não é dado de ninguém (a mesma imagem pode servir a
    dois textos que pedem a mesma coisa). Feature desligada: lista vazia.
    """
    if not gemini.ligado():
        return []
    from .models import Ilustracao

    itens = extrair(texto)
    hashes = [hash_prompt(montar_prompt(d, legenda)) for d, legenda in itens]
    por_hash = {i.prompt_hash: i for i in Ilustracao.objects.filter(prompt_hash__in=hashes)}
    return [(h, legenda, por_hash.get(h)) for (_d, legenda), h in zip(itens, hashes, strict=True)]


def assinatura(texto):
    """Resumo do estado das ilustrações do texto, para a chave do cache do
    render: a troca de pendente para pronta muda o HTML sem mudar o texto."""
    if not texto or "{{" not in texto:
        return "-"
    partes = [f"{h[:12]}:{ilu.status if ilu else '-'}" for h, _l, ilu in estados(texto)]
    return ",".join(partes) or "-"


def substituir_ilustracoes(texto: str) -> str:
    """Troca cada marcador pelo estado atual da ilustração correspondente.

    Pronta: <figure> com a imagem, legenda e o selo de IA. Pendente ou gerando:
    um lugar reservado que o leitor troca pela imagem quando ela fica pronta.
    Reprovada, erro, sem pedido registrado (cota esgotada, além do limite de 4)
    ou feature desligada: o marcador some. A saída é Markdown com blocos HTML
    e passa pela allowlist do mdrender.
    """
    if not texto or "{{" not in texto:
        return texto
    fila = iter(estados(texto))

    def _rep(m):
        if not normalizar(m.group(1), MAX_DESCRICAO):
            return ""
        proximo = next(fila, None)
        if proximo is None:
            return ""
        h, legenda, ilu = proximo
        if esta_pronta(ilu):
            return f"\n\n{figura_html(ilu)}\n\n"
        if em_andamento(ilu):
            return f"\n\n{_carregando(legenda, h)}\n\n"
        return ""

    return MARCADOR_RE.sub(_rep, texto)

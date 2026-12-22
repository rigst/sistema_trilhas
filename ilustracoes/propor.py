"""Ilustrações para um subtópico que já foi escrito sem elas.

Uma chamada curta à IA lê o começo de cada seção e devolve onde uma
ilustração ensinaria mais (seção + descrição + legenda); os marcadores entram
no fim das seções escolhidas, com as mesmas regras do texto novo
(ai/prompts.py:INSTRUCAO_ILUSTRACAO).
"""

from __future__ import annotations

from ai import prompts
from ai import services as ia
from trilhas.management.commands.fotos_conteudo import _dividir_secoes

from . import perfil
from .prompt import MAX_DESCRICAO, MAX_LEGENDA, normalizar

SCHEMA = {
    "type": "object",
    "properties": {
        "ilustracoes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "secao": {"type": "integer"},
                    "descricao": {"type": "string"},
                    "legenda": {"type": "string"},
                },
                "required": ["secao", "descricao", "legenda"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["ilustracoes"],
    "additionalProperties": False,
}

SYSTEM = (
    "Você escolhe onde ilustrações didáticas geradas por IA ensinariam mais num "
    "material de estudo já escrito, dividido em seções numeradas. Responda em "
    "português." + prompts.DEFESA_INJECAO
)

# Caracteres de cada seção mostrados à IA: o bastante para entender do que a
# seção trata, sem mandar o texto inteiro (a chamada tem de ser curta).
_TRECHO = 400


def _resumo(secoes):
    linhas = []
    for i, sec in enumerate(secoes, start=1):
        trecho = " ".join(linha.strip().lstrip("#").strip() for linha in sec if linha.strip())
        linhas.append(f"{i}. {trecho[:_TRECHO]}")
    return "\n".join(linhas)


def pedir(subtopico, maximo, profile=None):
    """[(índice da seção, descrição, legenda)] propostos pela IA, já validados."""
    trilha = subtopico.nivel.trilha
    secoes = _dividir_secoes(subtopico.conteudo_md)
    user = (
        f"Trilha: {trilha.titulo}\nTópico: {subtopico.titulo}\n\n"
        f"Seções do texto (número + começo do conteúdo):\n{_resumo(secoes)}\n\n"
        f"Proponha até {maximo} ilustrações, cada uma numa seção diferente, só onde "
        'VER a técnica ensina mais que o texto. Para cada uma: "secao" (número), '
        '"descricao" e "legenda", seguindo estas regras:'
        + perfil.instrucao(trilha.perfil_visual, maximo)
        + "\n\nResponda só com o JSON; o marcador será montado pelo sistema. Se "
        'nenhuma seção precisar, devolva "ilustracoes" vazio.'
    )
    data = ia._gerar_json(
        SYSTEM, user, SCHEMA, profile, model=ia._model_geral(), effort="low", max_tokens=3000
    )
    itens = data.get("ilustracoes") if isinstance(data, dict) else None
    propostas: list[tuple[int, str, str]] = []
    usadas: set[int] = set()
    for item in itens if isinstance(itens, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            idx = int(str(item.get("secao"))) - 1
        except (TypeError, ValueError):
            continue
        descricao = _limpar(item.get("descricao"), MAX_DESCRICAO)
        if not (0 <= idx < len(secoes)) or idx in usadas or not descricao:
            continue
        usadas.add(idx)
        propostas.append((idx, descricao, _limpar(item.get("legenda"), MAX_LEGENDA)))
        if len(propostas) == maximo:
            break
    return propostas


def _limpar(valor, limite):
    """Texto da IA pronto para o marcador: sem chaves nem barra vertical, que
    quebrariam o {{ilustracao: descrição | legenda}}."""
    texto = valor if isinstance(valor, str) else ""
    for ch in "{}|":
        texto = texto.replace(ch, " ")
    return normalizar(texto, limite)


def inserir(texto, propostas):
    """O texto com um marcador no fim de cada seção proposta."""
    secoes = _dividir_secoes(texto)
    for idx, descricao, legenda in propostas:
        sec = secoes[idx]
        while sec and not sec[-1].strip():
            sec.pop()
        sec.extend(["", f"{{{{ilustracao: {descricao} | {legenda}}}}}", ""])
    return "\n---\n".join("\n".join(s) for s in secoes)

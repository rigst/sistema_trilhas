"""Leitura das ilustrações no subtópico: estado para o polling e o botão
"Gerar ilustrações" de um texto escrito antes delas.

A trilha só é visível ao dono (como em trilhas/views.py): para qualquer outro
usuário as duas rotas respondem 404, sem revelar se o subtópico existe.
"""

from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST

from trilhas.models import Subtopico

from . import fluxo, gemini, marcador, perfil, propor

logger = logging.getLogger(__name__)


def _subtopico_do_dono(request, pk):
    return get_object_or_404(
        Subtopico.objects.select_related("nivel__trilha"),
        pk=pk,
        nivel__trilha__user=request.user,
    )


def _estado(ilu):
    if marcador.esta_pronta(ilu):
        return "pronta"
    if marcador.em_andamento(ilu):
        return "gerando"
    # Reprovada, erro ou sem pedido: o leitor tira o lugar reservado.
    return "ausente"


@login_required
@require_GET
def estado(request, pk):
    """Estado de cada ilustração do subtópico, na ordem do texto.

    As prontas trazem os dados da <figure> (o leitor monta o elemento pela API
    do DOM, sem innerHTML). `pendentes` diz se ainda vale perguntar de novo.
    """
    sub = _subtopico_do_dono(request, pk)
    itens = []
    for h, _legenda, ilu in marcador.estados(sub.conteudo_md):
        item = {"id": marcador.chave(h), "status": _estado(ilu)}
        if item["status"] == "pronta":
            item.update(
                src=ilu.imagem.url,
                legenda=ilu.legenda or ilu.descricao[:120],
                largura=ilu.largura,
                altura=ilu.altura,
                selo=marcador.SELO,
            )
        itens.append(item)
    pendentes = sum(1 for i in itens if i["status"] == "gerando")
    resp = JsonResponse({"ilustracoes": itens, "pendentes": pendentes})
    resp["Cache-Control"] = "no-store"
    return resp


def pode_gerar(subtopico):
    """O botão aparece: feature ligada, trilha prática ou mista, texto pronto
    e ainda sem nenhum marcador de ilustração."""
    return (
        gemini.ligado()
        and subtopico.status == Subtopico.Status.PRONTO
        and bool(perfil.limite(subtopico.nivel.trilha.perfil_visual))
        and bool(subtopico.conteudo_md)
        and not perfil.tem_marcador(subtopico.conteudo_md)
    )


def _propor_e_agendar(request, sub, profile):
    """Pede as propostas à IA, grava os marcadores e agenda a geração.
    Devolve quantas ilustrações foram propostas (alguma pode já estar pronta
    no cache por hash e nem entrar na fila)."""
    maximo = min(perfil.limite(sub.nivel.trilha.perfil_visual), profile.imagens_restantes)
    try:
        propostas = propor.pedir(sub, maximo, profile)
    except Exception:
        logger.warning("proposta de ilustrações falhou (subtópico %s)", sub.pk, exc_info=True)
        messages.error(request, "Não consegui propor ilustrações agora. Tente de novo mais tarde.")
        return 0
    if not propostas:
        messages.info(
            request,
            "A IA não encontrou neste tópico um ponto em que uma imagem ensine mais que o texto.",
        )
        return 0
    # update() e não save(): o gerado_em fica, então o vídeo do nível não
    # passa a constar como desatualizado só por causa dos marcadores (a chave
    # do cache do render leva o hash do texto).
    sub.conteudo_md = propor.inserir(sub.conteudo_md, propostas)
    Subtopico.objects.filter(pk=sub.pk).update(conteudo_md=sub.conteudo_md)
    fluxo.agendar(sub)
    return len(propostas)


@login_required
@require_POST
def gerar(request, pk):
    """Botão "Gerar ilustrações" (só o dono): a IA propõe e a geração entra
    na fila. Respeita a cota do mês e avisa quando ela acabou."""
    sub = _subtopico_do_dono(request, pk)
    destino = redirect("trilhas:topico", nivel_pk=sub.nivel_id, ordem=sub.ordem)
    profile = getattr(request.user, "profile", None)
    if not pode_gerar(sub) or profile is None or profile.is_visitor:
        messages.info(request, "Este tópico não recebe ilustrações.")
        return destino
    if profile.imagens_restantes <= 0:
        messages.warning(
            request,
            "Sua cota de ilustrações deste mês acabou. Ela renova no começo do próximo mês.",
        )
        return destino
    if _propor_e_agendar(request, sub, profile):
        messages.success(
            request, "Gerando as ilustrações. Elas aparecem aqui assim que ficarem prontas."
        )
    return destino

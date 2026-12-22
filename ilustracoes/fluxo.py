"""Ligação entre o texto salvo do subtópico e a geração das ilustrações.

O texto fica disponível na hora: aqui só nascem os pedidos PENDENTES (que o
leitor mostra como lugar reservado) e as tasks são enfileiradas depois do
commit, para a worker nunca procurar um pedido que a transação ainda não
gravou.
"""

from __future__ import annotations

import logging

from django.db import transaction

from . import gemini, geracao, perfil

logger = logging.getLogger(__name__)


def _disparar(pks):
    from . import tasks

    for pk in pks:
        try:
            tasks.gerar_ilustracao.delay(pk)
        except Exception:
            # Broker fora do ar não derruba quem salvou o texto: o pedido
            # fica pendente e é retomado no próximo agendamento.
            logger.warning("não consegui enfileirar a ilustração %s", pk, exc_info=True)


def agendar(subtopico):
    """Registra os marcadores do texto (cobrando a cota do dono) e enfileira a
    geração depois do commit. Devolve os pks enfileirados.

    Trilha conceitual não gera nada, mesmo que um marcador tenha escapado da
    poda; nas outras, o que passar do limite do perfil não vira pedido (o
    texto gerado já vem podado, isto cobre edição manual e perfil trocado).
    """
    trilha = subtopico.nivel.trilha
    maximo = perfil.limite(trilha.perfil_visual)
    if not gemini.ligado() or not maximo or not perfil.tem_marcador(subtopico.conteudo_md):
        return []
    profile = getattr(trilha.user, "profile", None)
    texto = perfil.podar(subtopico.conteudo_md, maximo)
    pks = geracao.registrar(texto, subtopico=subtopico, profile=profile)
    if pks:
        transaction.on_commit(lambda: _disparar(pks))
    return pks


def agendar_sem_derrubar(subtopico):
    """agendar() para quem acabou de salvar o texto: uma falha aqui é só
    registrada, porque o texto já está pronto e não pode voltar a erro."""
    try:
        return agendar(subtopico)
    except Exception:
        logger.warning("ilustrações do subtópico %s não agendadas", subtopico.pk, exc_info=True)
        return []

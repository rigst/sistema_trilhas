"""Tasks Celery das ilustrações. Rodam depois do texto, nunca no caminho dele:
o subtópico fica pronto e legível enquanto as imagens são geradas."""

from celery import shared_task

from ai.tasks import TASK_KW

from . import gemini, geracao

# Uma geração leva ~7 s e a auditoria outros tantos; com a regeração e os
# retries internos do cliente, 300 s de teto ainda sobram. O backoff da task é
# o "tenta de novo depois" da auditoria que caiu.
TASK_KW_ILUSTRACAO = {**TASK_KW, "retry_backoff": 30, "retry_backoff_max": 600}


@shared_task(**TASK_KW_ILUSTRACAO)
def gerar_ilustracao(self, pk):
    """Idempotente: pedido já pronto, reprovado ou em outra worker sai sem nada."""
    status = geracao.executar(pk)
    return f"ilustração {pk}: {status or 'não estava livre'}"


@shared_task(**TASK_KW)
def gerar_ilustracoes_do_subtopico(self, subtopico_pk):
    """Registra os marcadores do subtópico (cobrando a cota do dono) e dispara
    uma task por pedido pendente."""
    from trilhas.models import Subtopico

    if not gemini.ligado():
        return "ilustrações desligadas"
    try:
        sub = Subtopico.objects.select_related("nivel__trilha__user__profile").get(pk=subtopico_pk)
    except Subtopico.DoesNotExist:
        return "subtópico inexistente"
    profile = getattr(sub.nivel.trilha.user, "profile", None)
    pks = geracao.registrar(sub.conteudo_md, subtopico=sub, profile=profile)
    for pk in pks:
        gerar_ilustracao.delay(pk)
    return f"{len(pks)} ilustração(ões) disparada(s) para o subtópico {subtopico_pk}"

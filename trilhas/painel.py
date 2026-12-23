"""Contexto do painel (01 a 03): o que continuar, as trilhas, o que lembrar
hoje, o ritmo e os títulos.

Saiu de `views.dashboard` para a view caber numa tela. Os números (XP por
tarefa, regra dos diamantes) vêm das constantes do `Profile`.
"""

from typing import Any

from django.utils import timezone

from accounts.models import Profile

from .models import Nivel, Trilha

# Status em que a trilha ainda está sendo criada: a linha leva às perguntas.
EM_CRIACAO = (
    Trilha.Status.RASCUNHO,
    Trilha.Status.GERANDO_PERGUNTAS,
    Trilha.Status.AGUARDANDO_RESPOSTAS,
)
OBTIDO_EM = "obtido_em"


def continuar(ativas: list[Trilha]) -> dict[str, Any] | None:
    """O próximo tópico da trilha mexida por último."""
    for t in sorted(ativas, key=lambda t: t.atualizada_em, reverse=True):
        alvo = t.proximo_topico
        if alvo:
            nivel, sub = alvo
            return {"trilha": t, "nivel": nivel, "sub": sub}
    return None


def titulos(ativas: list[Trilha]) -> list[dict[str, Any]]:
    """ "Seus títulos": o título mais alto de cada trilha, do mais recente ao mais antigo.

    É o mesmo dado da antiga sala de troféus (título, patamar e níveis).
    """
    lista = []
    for t in ativas:
        m = t.medalha
        if not m:
            continue
        tit = t.titulo_atual
        lista.append({**m, "trilha": t, OBTIDO_EM: tit.concedido_em if tit else None})
    lista.sort(key=lambda m: (m[OBTIDO_EM] is not None, m[OBTIDO_EM]), reverse=True)
    return lista


def ritmo(profile: Profile | None) -> dict[str, Any]:
    """XP que falta para o próximo nível de jogador e a tabela de como ganhar."""
    return {
        "xp_falta_nivel": max(0, profile.xp_prox_nivel - profile.xp_no_nivel) if profile else 0,
        "xp_tabela": [
            ("Ler um tópico", Profile.XP_TOPICO),
            ("Responder uma questão", Profile.XP_EXERCICIO),
            ("Enviar uma avaliação", Profile.XP_AVALIACAO),
            ("Ser aprovado num nível", Profile.XP_APROVACAO),
            ("Concluir uma trilha", Profile.XP_TRILHA_CONCLUIDA),
        ],
        "diamante_xp_regra": Profile.XP_POR_DIAMANTE,
        "diamante_niveis_regra": Profile.DIAMANTE_A_CADA_N_NIVEIS,
    }


def revisao(user, hoje) -> dict[str, Any]:
    """Níveis com revisão espaçada devida, para o "Para lembrar hoje"."""
    from .views import _questao_do_dia

    devidos = list(
        Nivel.objects.filter(
            trilha__user=user,
            trilha__ativa=True,
            status=Nivel.Status.APROVADO,
            revisao_proxima__lte=hoje,
        )
        .select_related("trilha")
        .prefetch_related("subtopicos")
        .order_by("revisao_proxima")[:3]
    )
    aprovados = Nivel.objects.filter(
        trilha__user=user, trilha__ativa=True, status=Nivel.Status.APROVADO
    )
    return {
        "feed_revisao": [{"nivel": n, "questao": _questao_do_dia(n, hoje)} for n in devidos],
        "quiz_feito_hoje": user.revisoes.filter(criada_em__date=hoje).exists(),
        "pode_revisar": aprovados.exists(),
        "revisoes_devidas": aprovados.filter(revisao_proxima__lte=hoje).count(),
    }


def contexto(user, quota: dict[str, Any] | None) -> dict[str, Any]:
    trilhas = list(user.trilhas.prefetch_related("niveis__subtopicos", "titulos__nivel").all())
    ativas = [t for t in trilhas if t.ativa]
    return {
        "trilhas": trilhas,
        "ativas_sorted": sorted(ativas, key=lambda t: -t.progresso_pct),
        "desativadas": [t for t in trilhas if not t.ativa],
        "continuar": continuar(ativas),
        "pode_estudar": any(t.proximo_topico for t in ativas),
        "titulos": titulos(ativas),
        "em_criacao": EM_CRIACAO,
        "quota": quota,
        **revisao(user, timezone.localdate()),
        **ritmo(getattr(user, "profile", None)),
    }

"""Contexto do menu lateral: qual item está aberto e os números que o app define.

Os números (horas da conta de visitante) vêm do settings, nunca escritos à
mão no template: se o valor mudar no .env, a tela muda junto.
"""

from django.conf import settings

from accounts.models import Profile

from .models import Trilha

# Item do menu -> prefixos de rota (view_name) que pertencem a ele.
_SECOES = {
    "mentor": ("trilhas:mentor", "trilhas:percurso"),
    "sugestoes": ("trilhas:sugest",),
    "salvos": ("trilhas:salvos",),
    "trilhas": ("dashboard", "trilhas:", "avaliacoes:"),
}


def secao_do_menu(view_name: str) -> str:
    for secao, prefixos in _SECOES.items():
        if view_name.startswith(prefixos):
            return secao
    return ""


def regra_dos_diamantes() -> str:
    return (
        f"a cada {Profile.XP_POR_DIAMANTE} XP ou {Profile.DIAMANTE_A_CADA_N_NIVEIS} "
        "níveis de jogador você recebe um novo diamante"
    )


def mensagem_sem_diamantes() -> str:
    """O aviso de quem tentou criar trilha sem diamante, com os números do Profile."""
    return f"Você está sem diamantes. Ganhe mais estudando: {regra_dos_diamantes()}."


def navegacao(request):
    match = getattr(request, "resolver_match", None)
    view_name = match.view_name if match else ""
    return {
        "menu_ativo": secao_do_menu(view_name or ""),
        "visitante_horas": getattr(settings, "VISITOR_EXPIRY_HOURS", 48),
        "janela_reembolso_horas": Trilha.JANELA_REEMBOLSO_HORAS,
        "regra_dos_diamantes": regra_dos_diamantes(),
    }

from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

User = get_user_model()


@shared_task
def cleanup_expired_visitors():
    """Remove visitantes expirados e todos os seus dados (cascade)."""
    agora = timezone.now()
    expirados = User.objects.filter(
        profile__is_visitor=True,
        profile__expires_at__lt=agora,
    )
    total = expirados.count()
    expirados.delete()
    return f"{total} visitante(s) expirado(s) removido(s)."


# Marcos redondos: no dia em que a sequência bate um deles, o lembrete comemora
# antes de avisar do risco.
MARCOS_STREAK = frozenset({7, 14, 30, 60, 100, 365})

# Variações de (título, corpo) por faixa. Placeholders: {n} (número), {dias}
# ("1 dia"/"N dias") e {prox} (o dia que o tópico de hoje garante).
_MSGS_MARCO = (
    (
        "🎉 {dias} de ofensiva!",
        "Você bateu {n} dias seguidos estudando. Faça um tópico hoje para a "
        "sequência não parar aqui.",
    ),
    (
        "🎉 Você chegou a {dias} seguidos",
        "Marco batido! Agora falta o tópico de hoje para manter a ofensiva viva.",
    ),
    (
        "🎉 {dias} seguidos — que marca!",
        "Comemore do melhor jeito: um tópico hoje e a sequência continua.",
    ),
)
_MSGS_COMECO = (  # 1-2 dias: pouca pressão, quem está começando desiste fácil
    (
        "🔥 Sua sequência começou",
        "{dias} de estudo até aqui. Que tal um tópico rápido hoje para manter o ritmo?",
    ),
    (
        "🔥 Bora para o dia {prox}?",
        "Um tópico já conta. Sua sequência está em {dias}.",
    ),
    (
        "🔥 Que tal mais um dia?",
        "Você estudou ontem. Um tópico hoje e a sequência continua.",
    ),
)
_MSGS_HABITO = (  # 3-6 dias: o hábito está se formando
    (
        "🔥 {dias} seguidos — virando hábito",
        "Um tópico hoje mantém a sequência viva.",
    ),
    (
        "🔥 {dias} seguidos estudando",
        "O hábito está se formando. Não deixe a sequência parar hoje.",
    ),
    (
        "🔥 Sua ofensiva está em {dias}",
        "Falta só o tópico de hoje para chegar a {prox} dias.",
    ),
)
_MSGS_FIRME = (  # 8-99 dias fora dos marcos: sequência já consolidada
    (
        "🔥 {dias} de ofensiva",
        "Uma sequência dessas dá trabalho para construir. Um tópico hoje e ela segue firme.",
    ),
    (
        "🔥 Sua ofensiva de {dias} está em risco",
        "Ainda dá tempo: um tópico hoje e ela continua.",
    ),
    (
        "🔥 {dias} seguidos — não pare agora",
        "Você ainda não estudou hoje. Um tópico basta para manter a sequência.",
    ),
)
_MSGS_VETERANO = (  # 100+ dias fora dos marcos: muito investido para perder
    (
        "🔥 {dias} de ofensiva em jogo",
        "Foi muito trabalho para chegar até aqui. Não deixe isso escapar hoje — um tópico resolve.",
    ),
    (
        "🔥 Sua ofensiva de {dias} está em risco",
        "Pouca gente chega tão longe. Um tópico hoje e ela continua.",
    ),
    (
        "🔥 {dias} seguidos. Não vai parar agora, né?",
        "Um tópico hoje e a sequência ganha o dia {prox}.",
    ),
)


def _faixa_streak(n):
    if n in MARCOS_STREAK:
        return _MSGS_MARCO
    if n <= 2:
        return _MSGS_COMECO
    if n <= 6:
        return _MSGS_HABITO
    if n < 100:
        return _MSGS_FIRME
    return _MSGS_VETERANO


def mensagem_streak(n, *, user_id, dia):
    """(título, corpo) do lembrete de ofensiva para uma sequência de `n` dias.

    A variação dentro da faixa é escolhida por (dia + usuário), não por
    random: o mesmo usuário no mesmo dia sempre recebe a mesma frase (push e
    e-mail batem, e uma segunda passada da task não troca o texto), e como o
    índice anda um por dia, dois dias seguidos na mesma faixa nunca repetem.
    O `user_id` desloca o ponto de partida, para que nem todo mundo receba a
    mesma frase no mesmo dia."""
    variacoes = _faixa_streak(n)
    titulo, corpo = variacoes[(dia.toordinal() + user_id) % len(variacoes)]
    campos = {"n": n, "dias": f"{n} dia" if n == 1 else f"{n} dias", "prox": n + 1}
    return titulo.format(**campos), corpo.format(**campos)


def _push_streak(subscriptions, titulo, corpo):
    """Manda o lembrete para todos os dispositivos do usuário. Devolve True se
    pelo menos um push service aceitou."""
    from accounts.push import enviar_push

    url = reverse("trilhas:estudar_agora")
    # Sem curto-circuito: o aviso vai para todos os aparelhos, não só o primeiro.
    resultados = [enviar_push(s, titulo, corpo, url=url) for s in subscriptions]
    return any(resultados)


def _email_streak(profile, titulo, corpo):
    if not profile.user.email:
        return False
    site = getattr(settings, "SITE_URL", "")
    return bool(
        send_mail(
            subject=titulo,
            message=f"Olá!\n\n{corpo}\n\n{site}",
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
            recipient_list=[profile.user.email],
            fail_silently=True,
        )
    )


@shared_task
def enviar_lembretes_streak():
    """Avisa quem estudou ontem e ainda não hoje que a ofensiva está em risco.

    Quem tem notificação push ativa recebe só o push; o e-mail fica para quem
    não tem inscrição ou cujos dispositivos falharam todos (fallback).

    No-op enquanto STREAK_REMINDERS_ENABLED não for ligado (precisa de SMTP)."""
    if not getattr(settings, "STREAK_REMINDERS_ENABLED", False):
        return "lembretes de ofensiva desativados"

    from accounts.models import Profile, PushSubscription
    from accounts.push import push_configurado

    hoje = timezone.localdate()
    ontem = hoje - timedelta(days=1)
    com_push = push_configurado()
    tem_inscricao = Exists(PushSubscription.objects.filter(user=OuterRef("user")))
    alvos = (
        Profile.objects.filter(ultimo_estudo=ontem, streak_dias__gte=1, is_visitor=False)
        .exclude(lembrete_streak_em=hoje)
        .select_related("user")
    )
    # Sem e-mail só entra quem pode receber push.
    alvos = (
        alvos.filter(~Q(user__email="") | tem_inscricao)
        if com_push
        else alvos.exclude(user__email="")
    )

    enviados_push = enviados_email = 0
    for p in alvos:
        subscriptions = list(p.user.push_subscriptions.all()) if com_push else []
        titulo, corpo = mensagem_streak(p.streak_dias, user_id=p.user_id, dia=hoje)
        if subscriptions and _push_streak(subscriptions, titulo, corpo):
            enviados_push += 1
        elif _email_streak(p, titulo, corpo):
            enviados_email += 1
        else:
            continue
        p.lembrete_streak_em = hoje
        p.save(update_fields=["lembrete_streak_em", "atualizado_em"])
    return (
        f"{enviados_push + enviados_email} lembrete(s) de ofensiva enviado(s) "
        f"({enviados_push} push, {enviados_email} e-mail)."
    )

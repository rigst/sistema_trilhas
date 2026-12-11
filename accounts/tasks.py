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


def _push_streak(profile, subscriptions):
    """Manda o lembrete para todos os dispositivos do usuário. Devolve True se
    pelo menos um push service aceitou."""
    from accounts.push import enviar_push

    titulo = f"🔥 Sua ofensiva de {profile.streak_dias} dia(s) está em risco"
    corpo = "Faça um tópico hoje para não perder a sequência."
    url = reverse("trilhas:estudar_agora")
    # Sem curto-circuito: o aviso vai para todos os aparelhos, não só o primeiro.
    resultados = [enviar_push(s, titulo, corpo, url=url) for s in subscriptions]
    return any(resultados)


def _email_streak(profile):
    if not profile.user.email:
        return False
    site = getattr(settings, "SITE_URL", "")
    return bool(
        send_mail(
            subject=f"🔥 Sua ofensiva de {profile.streak_dias} dia(s) está em risco",
            message=(
                f"Olá! Você estudou ontem e está com uma sequência de "
                f"{profile.streak_dias} dia(s). Faça um tópico hoje para não perdê-la.\n\n"
                f"{site}"
            ),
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
        if subscriptions and _push_streak(p, subscriptions):
            enviados_push += 1
        elif _email_streak(p):
            enviados_email += 1
        else:
            continue
        p.lembrete_streak_em = hoje
        p.save(update_fields=["lembrete_streak_em", "atualizado_em"])
    return (
        f"{enviados_push + enviados_email} lembrete(s) de ofensiva enviado(s) "
        f"({enviados_push} push, {enviados_email} e-mail)."
    )

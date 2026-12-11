"""Testes do lembrete de ofensiva (streak) por e-mail e push."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import PushSubscription
from accounts.tasks import enviar_lembretes_streak

User = get_user_model()


@override_settings(
    STREAK_REMINDERS_ENABLED=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class StreakReminderTests(TestCase):
    def _user(self, nome, email, *, estudo_offset_dias, streak):
        u = User.objects.create_user(nome, email=email, password="x")
        p = u.profile
        p.streak_dias = streak
        p.ultimo_estudo = timezone.localdate() - timezone.timedelta(days=estudo_offset_dias)
        p.save(update_fields=["streak_dias", "ultimo_estudo"])
        return u

    def test_avisa_quem_estudou_ontem(self):
        u = self._user("ana", "ana@example.com", estudo_offset_dias=1, streak=3)
        enviar_lembretes_streak()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("ana@example.com", mail.outbox[0].to)
        u.profile.refresh_from_db()
        self.assertEqual(u.profile.lembrete_streak_em, timezone.localdate())

    def test_nao_avisa_quem_estudou_hoje(self):
        self._user("bob", "bob@example.com", estudo_offset_dias=0, streak=5)
        enviar_lembretes_streak()
        self.assertEqual(len(mail.outbox), 0)

    def test_nao_reenvia_no_mesmo_dia(self):
        self._user("cid", "cid@example.com", estudo_offset_dias=1, streak=2)
        enviar_lembretes_streak()
        enviar_lembretes_streak()  # segunda passada no mesmo dia
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(STREAK_REMINDERS_ENABLED=False)
    def test_desligado_nao_envia(self):
        self._user("dan", "dan@example.com", estudo_offset_dias=1, streak=2)
        enviar_lembretes_streak()
        self.assertEqual(len(mail.outbox), 0)


@override_settings(
    STREAK_REMINDERS_ENABLED=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    VAPID_PUBLIC_KEY="publica-de-teste",
    VAPID_PRIVATE_KEY="privada-de-teste",
)
@mock.patch("accounts.push.enviar_push")
class StreakReminderPushTests(TestCase):
    """Push no lugar do e-mail para quem tem inscrição; e-mail como fallback."""

    def _user(self, nome, email="", *, streak=4, dispositivos=0):
        u = User.objects.create_user(nome, email=email, password="x")
        p = u.profile
        p.streak_dias = streak
        p.ultimo_estudo = timezone.localdate() - timezone.timedelta(days=1)
        p.save(update_fields=["streak_dias", "ultimo_estudo"])
        for i in range(dispositivos):
            PushSubscription.objects.create(
                user=u,
                endpoint=f"https://fcm.googleapis.com/fcm/send/{nome}-{i}",
                p256dh="BChave",
                auth="segredo",
            )
        return u

    def _lembrado_hoje(self, u):
        u.profile.refresh_from_db()
        return u.profile.lembrete_streak_em == timezone.localdate()

    def test_com_push_recebe_so_o_push(self, enviar_push):
        enviar_push.return_value = True
        u = self._user("eva", "eva@example.com", streak=4, dispositivos=2)
        enviar_lembretes_streak()

        self.assertEqual(enviar_push.call_count, 2)  # todos os dispositivos
        _, titulo, corpo = enviar_push.call_args.args
        self.assertIn("4 dia(s)", titulo)
        self.assertTrue(corpo)
        self.assertEqual(enviar_push.call_args.kwargs["url"], reverse("trilhas:estudar_agora"))
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(self._lembrado_hoje(u))

    def test_sem_inscricao_recebe_e_mail(self, enviar_push):
        u = self._user("fil", "fil@example.com")
        enviar_lembretes_streak()

        enviar_push.assert_not_called()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("fil@example.com", mail.outbox[0].to)
        self.assertTrue(self._lembrado_hoje(u))

    def test_push_que_falha_em_todos_cai_para_o_e_mail(self, enviar_push):
        enviar_push.return_value = False
        u = self._user("gil", "gil@example.com", dispositivos=2)
        enviar_lembretes_streak()

        self.assertEqual(enviar_push.call_count, 2)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("gil@example.com", mail.outbox[0].to)
        self.assertTrue(self._lembrado_hoje(u))

    def test_basta_um_dispositivo_aceitar_para_nao_mandar_e_mail(self, enviar_push):
        enviar_push.side_effect = [False, True]
        self._user("hal", "hal@example.com", dispositivos=2)
        enviar_lembretes_streak()

        self.assertEqual(enviar_push.call_count, 2)
        self.assertEqual(len(mail.outbox), 0)

    def test_sem_e_mail_mas_com_push_tambem_e_avisado(self, enviar_push):
        enviar_push.return_value = True
        u = self._user("ivo", "", dispositivos=1)
        enviar_lembretes_streak()

        enviar_push.assert_called_once()
        self.assertTrue(self._lembrado_hoje(u))

    def test_sem_e_mail_e_push_falhando_fica_para_a_proxima(self, enviar_push):
        enviar_push.return_value = False
        u = self._user("jo", "", dispositivos=1)
        enviar_lembretes_streak()

        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(self._lembrado_hoje(u))

    def test_nao_repete_push_no_mesmo_dia(self, enviar_push):
        enviar_push.return_value = True
        self._user("kai", "kai@example.com", dispositivos=1)
        enviar_lembretes_streak()
        enviar_lembretes_streak()

        enviar_push.assert_called_once()

    @override_settings(VAPID_PUBLIC_KEY="", VAPID_PRIVATE_KEY="")
    def test_push_desconfigurado_usa_e_mail(self, enviar_push):
        self._user("lia", "lia@example.com", dispositivos=1)
        sem_email = self._user("max", "", dispositivos=1)
        enviar_lembretes_streak()

        enviar_push.assert_not_called()
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(self._lembrado_hoje(sem_email))

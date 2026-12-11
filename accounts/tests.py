"""Testes do lembrete de ofensiva (streak) por e-mail e push."""

from datetime import date, timedelta
from itertools import pairwise
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts import tasks
from accounts.models import PushSubscription
from accounts.tasks import enviar_lembretes_streak, mensagem_streak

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
        self.assertEqual(
            (titulo, corpo), mensagem_streak(4, user_id=u.pk, dia=timezone.localdate())
        )
        self.assertIn("4 dias", titulo)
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

    def test_e_mail_de_fallback_leva_a_mesma_mensagem_do_push(self, enviar_push):
        enviar_push.return_value = False
        self._user("nina", "nina@example.com", streak=30, dispositivos=1)
        enviar_lembretes_streak()

        _, titulo, corpo = enviar_push.call_args.args
        self.assertEqual(mail.outbox[0].subject, titulo)
        self.assertIn(corpo, mail.outbox[0].body)
        self.assertIn("30 dias", titulo)


class MensagemStreakTests(SimpleTestCase):
    """Conteúdo do lembrete: faixa certa para cada tamanho de sequência e
    variação entre os dias."""

    DIA = date(2026, 12, 11)

    def _faixa(self, variacoes, n):
        """Todas as mensagens possíveis de uma faixa, já formatadas para `n`."""
        return {mensagem_streak(n, user_id=uid, dia=self.DIA) for uid in range(len(variacoes))}

    def test_faixa_por_tamanho_da_sequencia(self):
        casos = [
            (1, tasks._MSGS_COMECO),
            (2, tasks._MSGS_COMECO),
            (3, tasks._MSGS_HABITO),
            (6, tasks._MSGS_HABITO),
            (8, tasks._MSGS_FIRME),
            (29, tasks._MSGS_FIRME),
            (99, tasks._MSGS_FIRME),
            (101, tasks._MSGS_VETERANO),
            (500, tasks._MSGS_VETERANO),
        ]
        for n, faixa in casos:
            with self.subTest(n=n):
                self.assertIs(tasks._faixa_streak(n), faixa)

    def test_marcos_exatos_comemoram(self):
        for n in (7, 14, 30, 60, 100, 365):
            with self.subTest(n=n):
                self.assertIs(tasks._faixa_streak(n), tasks._MSGS_MARCO)
                titulo, corpo = mensagem_streak(n, user_id=1, dia=self.DIA)
                self.assertTrue(titulo.startswith("🎉"))
                self.assertIn(f"{n} dias", titulo + corpo)
                # Comemora, mas ainda avisa que precisa estudar hoje.
                self.assertIn("hoje", corpo)
        # Vizinho de marco não comemora.
        for n in (6, 8, 13, 15, 99, 101, 364, 366):
            with self.subTest(n=n):
                self.assertIsNot(tasks._faixa_streak(n), tasks._MSGS_MARCO)

    def test_singular_para_um_dia(self):
        mensagens = self._faixa(tasks._MSGS_COMECO, 1)
        texto = " ".join(t + " " + c for t, c in mensagens)
        self.assertIn("1 dia", texto)
        self.assertNotIn("1 dias", texto)
        self.assertNotIn("dia(s)", texto)

    def test_varia_entre_os_dias(self):
        for n in (2, 5, 30, 42, 150):
            with self.subTest(n=n):
                faixa = tasks._faixa_streak(n)
                dias = [self.DIA + timedelta(days=i) for i in range(len(faixa) * 3)]
                msgs = [mensagem_streak(n, user_id=7, dia=d) for d in dias]
                # Percorre todas as variações da faixa...
                self.assertEqual(len(set(msgs)), len(faixa))
                # ...e nunca repete a frase em dias seguidos.
                for ontem, hoje in pairwise(msgs):
                    self.assertNotEqual(ontem, hoje)

    def test_estavel_para_o_mesmo_usuario_no_mesmo_dia(self):
        self.assertEqual(
            mensagem_streak(42, user_id=3, dia=self.DIA),
            mensagem_streak(42, user_id=3, dia=self.DIA),
        )

    def test_usuarios_diferentes_no_mesmo_dia_podem_receber_frases_diferentes(self):
        msgs = {mensagem_streak(42, user_id=uid, dia=self.DIA) for uid in range(3)}
        self.assertEqual(len(msgs), len(tasks._MSGS_FIRME))

    def test_nenhum_placeholder_sobra_sem_formatar(self):
        for n in (1, 2, 3, 6, 7, 8, 30, 99, 100, 101, 365, 1000):
            for uid in range(3):
                titulo, corpo = mensagem_streak(n, user_id=uid, dia=self.DIA)
                with self.subTest(n=n, uid=uid):
                    self.assertNotIn("{", titulo + corpo)
                    self.assertTrue(titulo and corpo)

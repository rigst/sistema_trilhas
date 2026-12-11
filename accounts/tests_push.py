"""Notificação push: model, endpoints de inscrição, envio e o convite na página."""

import json
from unittest import mock

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from pywebpush import WebPushException

from accounts.models import PushSubscription
from accounts.push import endpoint_permitido, enviar_push

User = get_user_model()

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"
OUTRO_ENDPOINT = "https://updates.push.services.mozilla.com/wpush/v2/xyz"


def inscricao_json(endpoint=ENDPOINT, p256dh="BChave-p256dh", auth="segredo-auth"):
    """O que o navegador devolve em PushSubscription.toJSON()."""
    return {"endpoint": endpoint, "expirationTime": None, "keys": {"p256dh": p256dh, "auth": auth}}


def erro_push(status):
    resposta = mock.Mock(status_code=status, reason="x", text="")
    return WebPushException("falhou", response=resposta)


class PushSubscriptionModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ana", password="x")

    def test_mesmo_endpoint_duas_vezes_para_o_mesmo_usuario_e_recusado(self):
        PushSubscription.objects.create(user=self.user, endpoint=ENDPOINT, p256dh="a", auth="b")
        with self.assertRaises(IntegrityError):
            PushSubscription.objects.create(user=self.user, endpoint=ENDPOINT, p256dh="c", auth="d")

    def test_usuario_pode_ter_varios_dispositivos(self):
        PushSubscription.objects.create(user=self.user, endpoint=ENDPOINT, p256dh="a", auth="b")
        PushSubscription.objects.create(
            user=self.user, endpoint=OUTRO_ENDPOINT, p256dh="a", auth="b"
        )
        self.assertEqual(self.user.push_subscriptions.count(), 2)

    def test_apagar_usuario_leva_as_inscricoes(self):
        PushSubscription.objects.create(user=self.user, endpoint=ENDPOINT, p256dh="a", auth="b")
        self.user.delete()
        self.assertFalse(PushSubscription.objects.exists())

    def test_formato_do_pywebpush(self):
        sub = PushSubscription(user=self.user, endpoint=ENDPOINT, p256dh="a", auth="b")
        self.assertEqual(
            sub.como_subscription_info(),
            {"endpoint": ENDPOINT, "keys": {"p256dh": "a", "auth": "b"}},
        )


class EndpointPermitidoTests(TestCase):
    def test_push_services_conhecidos(self):
        for url in (
            ENDPOINT,
            OUTRO_ENDPOINT,
            "https://web.push.apple.com/QGuQyavXut",
            "https://wns2-par02p.notify.windows.com/w/?token=x",
        ):
            self.assertTrue(endpoint_permitido(url), url)

    def test_recusa_o_que_viraria_ssrf(self):
        for url in (
            "http://fcm.googleapis.com/fcm/send/x",  # sem TLS
            "https://localhost/x",
            "https://127.0.0.1/x",
            "https://169.254.169.254/latest/meta-data/",
            "https://fcm.googleapis.com.evil.example/x",  # sufixo enganoso
            "https://evilfcm.googleapis.com.example/x",
            "https://[::1/x",  # URL malformada
            "",
        ):
            self.assertFalse(endpoint_permitido(url), url)


class InscreverTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ana", password="x")
        self.url = reverse("push:subscribe")

    def postar(self, dados, client=None):
        corpo = dados if isinstance(dados, str) else json.dumps(dados)
        return (client or self.client).post(self.url, corpo, content_type="application/json")

    def test_rota(self):
        self.assertEqual(self.url, "/push/subscribe/")

    def test_anonimo_vai_para_o_login_sem_gravar(self):
        resp = self.postar(inscricao_json())
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp["Location"])
        self.assertFalse(PushSubscription.objects.exists())

    def test_so_aceita_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_exige_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(self.postar(inscricao_json(), client=client).status_code, 403)
        self.assertFalse(PushSubscription.objects.exists())

    def test_grava_a_inscricao_do_navegador(self):
        self.client.force_login(self.user)
        resp = self.postar(inscricao_json())

        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json(), {"ok": True})
        sub = PushSubscription.objects.get()
        self.assertEqual(sub.user, self.user)
        self.assertEqual(sub.endpoint, ENDPOINT)
        self.assertEqual(sub.p256dh, "BChave-p256dh")
        self.assertEqual(sub.auth, "segredo-auth")

    def test_reenviar_o_mesmo_endpoint_atualiza_sem_duplicar(self):
        self.client.force_login(self.user)
        self.postar(inscricao_json())
        resp = self.postar(inscricao_json(p256dh="nova", auth="outra"))

        self.assertEqual(resp.status_code, 200)
        sub = PushSubscription.objects.get()
        self.assertEqual((sub.p256dh, sub.auth), ("nova", "outra"))

    def test_navegador_que_troca_de_conta_sai_da_conta_anterior(self):
        bia = User.objects.create_user("bia", password="x")
        PushSubscription.objects.create(user=bia, endpoint=ENDPOINT, p256dh="a", auth="b")
        PushSubscription.objects.create(user=bia, endpoint=OUTRO_ENDPOINT, p256dh="a", auth="b")
        self.client.force_login(self.user)

        self.postar(inscricao_json())

        self.assertEqual(PushSubscription.objects.get(endpoint=ENDPOINT).user, self.user)
        # O outro aparelho da bia fica com ela.
        self.assertEqual(PushSubscription.objects.get(endpoint=OUTRO_ENDPOINT).user, bia)

    @override_settings(PUSH_MAX_DISPOSITIVOS=2)
    def test_passado_o_teto_sai_o_dispositivo_mais_antigo(self):
        self.client.force_login(self.user)
        for i in range(3):
            self.postar(inscricao_json(endpoint=f"{ENDPOINT}{i}"))

        restantes = set(self.user.push_subscriptions.values_list("endpoint", flat=True))
        self.assertEqual(restantes, {f"{ENDPOINT}1", f"{ENDPOINT}2"})

    def test_recusa_corpo_invalido(self):
        self.client.force_login(self.user)
        invalidos = [
            "não é json",
            [],
            {},
            {"endpoint": ENDPOINT},
            {"endpoint": ENDPOINT, "keys": "x"},
            inscricao_json(p256dh=""),
            inscricao_json(auth=123),
            inscricao_json(auth="x" * 101),
            inscricao_json(endpoint=ENDPOINT + "x" * 1000),
        ]
        for corpo in invalidos:
            self.assertEqual(self.postar(corpo).status_code, 400, corpo)
        self.assertFalse(PushSubscription.objects.exists())

    def test_recusa_endpoint_fora_dos_push_services(self):
        self.client.force_login(self.user)
        resp = self.postar(inscricao_json(endpoint="https://127.0.0.1:6379/"))
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(PushSubscription.objects.exists())

    @override_settings(VAPID_PUBLIC_KEY="", VAPID_PRIVATE_KEY="")
    def test_push_desligado_responde_404(self):
        self.client.force_login(self.user)
        self.assertEqual(self.postar(inscricao_json()).status_code, 404)


class DesinscreverTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ana", password="x")
        self.url = reverse("push:unsubscribe")
        PushSubscription.objects.create(user=self.user, endpoint=ENDPOINT, p256dh="a", auth="b")

    def postar(self, dados):
        return self.client.post(self.url, json.dumps(dados), content_type="application/json")

    def test_rota(self):
        self.assertEqual(self.url, "/push/unsubscribe/")

    def test_anonimo_vai_para_o_login_sem_apagar(self):
        resp = self.postar({"endpoint": ENDPOINT})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(PushSubscription.objects.exists())

    def test_remove_a_inscricao_do_usuario(self):
        PushSubscription.objects.create(
            user=self.user, endpoint=OUTRO_ENDPOINT, p256dh="a", auth="b"
        )
        self.client.force_login(self.user)

        resp = self.postar({"endpoint": ENDPOINT})

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"ok": True, "removidas": 1})
        self.assertEqual(
            list(self.user.push_subscriptions.values_list("endpoint", flat=True)),
            [OUTRO_ENDPOINT],
        )

    def test_nao_remove_inscricao_de_outra_conta(self):
        bia = User.objects.create_user("bia", password="x")
        self.client.force_login(bia)

        resp = self.postar({"endpoint": ENDPOINT})

        self.assertEqual(resp.json(), {"ok": True, "removidas": 0})
        self.assertTrue(PushSubscription.objects.filter(user=self.user).exists())

    def test_sem_endpoint_e_400(self):
        self.client.force_login(self.user)
        self.assertEqual(self.postar({}).status_code, 400)


@mock.patch("accounts.push.webpush")
class EnviarPushTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ana", password="x")
        self.sub = PushSubscription.objects.create(
            user=self.user, endpoint=ENDPOINT, p256dh="p", auth="a"
        )

    def test_envia_assinado_com_o_conteudo_para_o_service_worker(self, webpush):
        ok = enviar_push(self.sub, "Sua ofensiva", "Estude hoje", url="/trilhas/")

        self.assertTrue(ok)
        kwargs = webpush.call_args.kwargs
        self.assertEqual(kwargs["subscription_info"], self.sub.como_subscription_info())
        self.assertEqual(kwargs["vapid_private_key"], settings.VAPID_PRIVATE_KEY)
        self.assertEqual(kwargs["vapid_claims"], {"sub": f"mailto:{settings.VAPID_CLAIMS_EMAIL}"})
        self.assertGreater(kwargs["ttl"], 0)
        self.assertTrue(kwargs["timeout"])
        dados = json.loads(kwargs["data"])
        self.assertEqual(dados["titulo"], "Sua ofensiva")
        self.assertEqual(dados["corpo"], "Estude hoje")
        self.assertEqual(dados["url"], "/trilhas/")
        self.assertTrue(dados["icone"].endswith("icon-192.png"))

    def test_sem_url_o_destino_e_a_raiz(self, webpush):
        enviar_push(self.sub, "t", "c")
        self.assertEqual(json.loads(webpush.call_args.kwargs["data"])["url"], "/")

    @override_settings(VAPID_CLAIMS_EMAIL="", SITE_URL="https://trilhas.example.com")
    def test_sem_email_de_contato_usa_o_site_no_claim(self, webpush):
        enviar_push(self.sub, "t", "c")
        self.assertEqual(
            webpush.call_args.kwargs["vapid_claims"], {"sub": "https://trilhas.example.com"}
        )

    def test_inscricao_expirada_e_apagada(self, webpush):
        for status in (404, 410):
            with self.subTest(status=status):
                sub = PushSubscription.objects.create(
                    user=self.user, endpoint=f"{ENDPOINT}/{status}", p256dh="p", auth="a"
                )
                webpush.side_effect = erro_push(status)

                self.assertFalse(enviar_push(sub, "t", "c"))
                self.assertFalse(PushSubscription.objects.filter(pk=sub.pk).exists())
        # A que não deu erro continua lá.
        self.assertTrue(PushSubscription.objects.filter(pk=self.sub.pk).exists())

    def test_outro_erro_do_push_service_mantem_a_inscricao(self, webpush):
        for erro in (erro_push(500), erro_push(429), requests.ConnectionError("fora do ar")):
            with self.subTest(erro=erro):
                webpush.side_effect = erro
                self.assertFalse(enviar_push(self.sub, "t", "c"))
                self.assertTrue(PushSubscription.objects.filter(pk=self.sub.pk).exists())

    @override_settings(VAPID_PRIVATE_KEY="")
    def test_sem_chaves_nao_envia(self, webpush):
        self.assertFalse(enviar_push(self.sub, "t", "c"))
        webpush.assert_not_called()

    def test_endpoint_fora_dos_push_services_nao_envia(self, webpush):
        self.sub.endpoint = "https://127.0.0.1/x"
        self.assertFalse(enviar_push(self.sub, "t", "c"))
        webpush.assert_not_called()


class ChavesVapidDeDesenvolvimentoTests(TestCase):
    def test_par_de_teste_e_valido_e_casado(self):
        """O par fixo dos settings de desenvolvimento precisa ser um par de
        verdade: a pública é a que o navegador recebe, a privada assina."""
        import base64

        from cryptography.hazmat.primitives import serialization
        from py_vapid import Vapid

        privada = Vapid.from_string(settings.VAPID_PRIVATE_KEY)
        publica = privada.public_key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        self.assertEqual(
            base64.urlsafe_b64encode(publica).rstrip(b"=").decode(), settings.VAPID_PUBLIC_KEY
        )


class ConviteNaPaginaTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ana", password="x")

    def html(self):
        return self.client.get(reverse("dashboard")).content.decode()

    def test_logado_recebe_o_convite_oculto_com_a_chave_publica(self):
        self.client.force_login(self.user)
        html = self.html()

        self.assertRegex(html, r'<aside class="pwa-banner push-convite"[^>]*\bhidden\b')
        self.assertIn(f'data-vapid-public-key="{settings.VAPID_PUBLIC_KEY}"', html)
        self.assertIn('data-url-subscribe="/push/subscribe/"', html)
        self.assertIn("js/push-notificacoes.js", html)
        self.assertNotIn(settings.VAPID_PRIVATE_KEY, html)

    def test_anonimo_nao_recebe(self):
        self.assertNotIn('id="push-convite"', self.client.get(reverse("login")).content.decode())

    def test_visitante_nao_recebe(self):
        self.user.profile.is_visitor = True
        self.user.profile.save()
        self.client.force_login(self.user)
        self.assertNotIn('id="push-convite"', self.html())

    @override_settings(VAPID_PUBLIC_KEY="")
    def test_push_desligado_nao_poe_o_convite(self):
        self.client.force_login(self.user)
        self.assertNotIn('id="push-convite"', self.html())


class ServiceWorkerPushTests(TestCase):
    def test_sw_trata_push_e_clique(self):
        corpo = self.client.get("/sw.js").content.decode()
        self.assertIn('addEventListener("push"', corpo)
        self.assertIn("showNotification", corpo)
        self.assertIn('addEventListener("notificationclick"', corpo)
        self.assertIn("openWindow", corpo)
        self.assertIn("/static/js/push-notificacoes.js", corpo)
        self.assertNotIn("{%", corpo)


class GerarChavesVapidTests(TestCase):
    def test_imprime_um_par_casado_no_formato_do_env(self):
        from io import StringIO

        from django.core.management import call_command
        from py_vapid import Vapid

        saida = StringIO()
        call_command("gerar_chaves_vapid", stdout=saida)
        linhas = dict(linha.split("=", 1) for linha in saida.getvalue().split())

        self.assertEqual(set(linhas), {"VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY"})
        self.assertEqual(len(linhas["VAPID_PRIVATE_KEY"]), 43)
        self.assertEqual(len(linhas["VAPID_PUBLIC_KEY"]), 87)
        # A privada carrega no pywebpush e deriva exatamente a pública impressa.
        privada = Vapid.from_string(linhas["VAPID_PRIVATE_KEY"])
        self.assertEqual(
            Vapid.from_raw_public(linhas["VAPID_PUBLIC_KEY"].encode()).public_key.public_numbers(),
            privada.public_key.public_numbers(),
        )

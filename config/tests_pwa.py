"""PWA instalável: manifest, service worker na raiz e tags do base.html."""

import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.views import serve
from django.test import RequestFactory, TestCase
from django.urls import reverse
from PIL import Image

User = get_user_model()


def _manifest():
    caminho = finders.find("manifest.webmanifest")
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


class ManifestTests(TestCase):
    def test_servido_com_content_type_de_manifest(self):
        # Em produção quem serve é o nginx; aqui vale a view de estáticos do
        # Django, que usa o mesmo mapeamento de extensão → tipo.
        req = RequestFactory().get("/static/manifest.webmanifest")
        resp = serve(req, "manifest.webmanifest", insecure=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/manifest+json")

    def test_campos_exigidos_para_instalar(self):
        m = _manifest()
        for campo in ("name", "short_name", "start_url", "display", "icons"):
            self.assertTrue(m.get(campo), f"manifest sem {campo}")
        self.assertEqual(m["start_url"], "/")
        self.assertEqual(m["scope"], "/")
        self.assertEqual(m["display"], "standalone")
        self.assertRegex(m["background_color"], r"^#[0-9A-Fa-f]{6}$")
        self.assertRegex(m["theme_color"], r"^#[0-9A-Fa-f]{6}$")

    def test_icones_192_e_512_existem_com_o_tamanho_declarado(self):
        tamanhos = set()
        for icone in _manifest()["icons"]:
            nome = icone["src"].removeprefix("/static/")
            caminho = finders.find(nome)
            self.assertIsNotNone(caminho, f"ícone ausente: {nome}")
            with Image.open(caminho) as im:
                self.assertEqual(f"{im.width}x{im.height}", icone["sizes"])
            tamanhos.add(icone["sizes"])
        self.assertLessEqual({"192x192", "512x512"}, tamanhos)


class ServiceWorkerTests(TestCase):
    def test_servido_da_raiz_como_javascript(self):
        resp = self.client.get("/sw.js")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/javascript")
        self.assertEqual(reverse("sw"), "/sw.js")

    def test_precache_resolve_urls_de_estaticos(self):
        corpo = self.client.get("/sw.js").content.decode()
        self.assertNotIn("{%", corpo)
        self.assertIn("trilhas-static", corpo)
        self.assertIn("/static/img/icon-192.png", corpo)
        self.assertIn("/static/js/pwa-instalar.js", corpo)


class BaseTemplateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("pwa", password="x")

    def test_head_tem_manifest_icones_e_registro_do_sw(self):
        self.client.force_login(self.user)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn('rel="manifest"', html)
        self.assertIn("manifest.webmanifest", html)
        self.assertIn("apple-touch-icon-180.png", html)
        self.assertIn(f'name="theme-color" content="{_manifest()["theme_color"]}"', html)
        # O registro do SW vive em base.js (sem script inline, por causa da CSP).
        self.assertIn("js/base.js", html)
        base_js = (settings.BASE_DIR / "static" / "js" / "base.js").read_text(encoding="utf-8")
        self.assertIn('navigator.serviceWorker.register("/sw.js")', base_js)

    def test_banner_de_instalacao_nasce_oculto(self):
        self.client.force_login(self.user)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn('id="pwa-banner"', html)
        self.assertRegex(html, r'<section class="bn" id="pwa-banner"[^>]*\bhidden\b')
        self.assertIn("js/pwa-instalar.js", html)
        self.assertIn("#ic-compartilhar-ios", html)

    def test_banner_tem_variante_do_firefox_android_oculta(self):
        self.client.force_login(self.user)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertRegex(html, r'data-pwa-variante="firefox"\s+hidden')
        self.assertIn("#ic-menu-firefox", html)
        self.assertIn("<b>Mais</b>", html)
        # Rótulo pt-BR do Fenix (string browser_menu_add_app_to_homescreen).
        self.assertIn("Adicionar aplicativo à tela inicial do dispositivo", html)

    def test_visitante_anonimo_nao_recebe_o_banner(self):
        html = self.client.get(reverse("login")).content.decode()
        self.assertIn("manifest.webmanifest", html)
        self.assertNotIn('id="pwa-banner"', html)


class CacheDeTelasComunsTests(TestCase):
    """O sw.js gerado: telas comuns fora do install, offline sem cookie."""

    def setUp(self):
        self.corpo = self.client.get("/sw.js").content.decode()

    def _lista(self, nome):
        inicio = self.corpo.index(f"const {nome} = [")
        return self.corpo[inicio : self.corpo.index("];", inicio)]

    def test_telas_comuns_resolvidas_pelo_url(self):
        telas = self._lista("TELAS_COMUNS")
        self.assertIn(f'"{reverse("dashboard")}"', telas)
        self.assertIn(f'"{reverse("trilhas:salvos")}"', telas)

    def test_telas_de_detalhe_ficam_de_fora(self):
        telas = self._lista("TELAS_COMUNS")
        self.assertEqual(telas.count('"/'), 2)
        self.assertNotIn("/trilhas/1/", self.corpo)

    def test_install_nao_pre_cacheia_html_logado(self):
        # O PRECACHE (install) só tem estáticos e a página offline.
        precache = self._lista("PRECACHE")
        self.assertIn("OFFLINE_URL", precache)
        self.assertNotIn("TELAS_COMUNS", precache)
        self.assertNotIn(f'"{reverse("trilhas:salvos")}"', precache)
        self.assertIn('credentials: "omit"', self.corpo)

    def test_ilustracoes_tem_cache_proprio_que_sobrevive_ao_activate(self):
        # Fora do CACHE_PAGINAS (limpo na troca de dono): ilustração não é dado
        # pessoal e o arquivo nunca é reescrito. Sem estar em `manter`, o
        # activate apagaria o cache a cada versão nova do SW.
        self.assertIn('const PREFIXO_ILUSTRACOES = "/media/ilustracoes/";', self.corpo)
        self.assertIn(
            "const manter = [CACHE_ESTATICO, CACHE_PAGINAS, CACHE_ILUSTRACOES];", self.corpo
        )
        self.assertIn("MAX_ILUSTRACOES", self.corpo)

    def test_rotas_de_sessao_limpam_o_cache(self):
        rotas = self._lista("ROTAS_DE_SESSAO")
        for nome in ("login", "logout", "accounts:entrar_visitante", "admin:login"):
            self.assertIn(f'"{reverse(nome)}"', rotas)

    def test_pagina_offline_anonima_nao_tem_dados_do_usuario(self):
        # É o que o install busca (sem cookie): nada de HUD nem token de logout.
        html = self.client.get(reverse("offline")).content.decode()
        self.assertNotIn('id="nav-hud"', html)
        self.assertNotIn("X-Trilhas-Usuario", self.client.get(reverse("offline")).headers)


class DonoDaPaginaTests(TestCase):
    """Cabeçalho que diz ao SW de quem é a página, e o guarda do aquecimento."""

    @classmethod
    def setUpTestData(cls):
        cls.ana = User.objects.create_user("ana", password="senha-ana-1")
        cls.bia = User.objects.create_user("bia", password="senha-bia-1")

    def _dono(self, user=None, url="/"):
        if user:
            self.client.force_login(user)
        return self.client.get(url).headers.get("X-Trilhas-Usuario")

    def test_anonimo_nao_tem_dono(self):
        self.assertIsNone(self._dono(url=reverse("login")))

    def test_cada_usuario_tem_um_marcador_e_ele_e_estavel(self):
        ana = self._dono(self.ana)
        self.assertTrue(ana)
        self.assertEqual(ana, self._dono(url=reverse("trilhas:salvos")))
        self.client.logout()
        bia = self._dono(self.bia)
        self.assertTrue(bia)
        self.assertNotEqual(ana, bia)

    def test_marcador_e_opaco(self):
        # HMAC truncado: não expõe o pk nem o nome de usuário no cabeçalho.
        self.assertRegex(self._dono(self.ana), r"^[0-9a-f]{32}$")

    def test_trocar_a_senha_troca_o_marcador(self):
        antes = self._dono(self.ana)
        self.ana.set_password("outra-senha-1")
        self.ana.save()
        self.assertNotEqual(antes, self._dono(self.ana))

    def test_logout_responde_sem_dono(self):
        self.client.force_login(self.ana)
        resp = self.client.post(reverse("logout"))
        self.assertIsNone(resp.headers.get("X-Trilhas-Usuario"))

    def test_aquecer_renderiza_quando_nao_ha_pendencia(self):
        self.client.force_login(self.ana)
        resp = self.client.get("/", headers={"X-Trilhas-SW": "aquecer"})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.headers.get("X-Trilhas-Usuario"))

    def test_aquecer_nao_consome_aviso_pendente(self):
        self.client.force_login(self.ana)
        # Sem tópico em andamento, "estudar agora" deixa um aviso e redireciona.
        self.client.get(reverse("trilhas:estudar_agora"))
        resp = self.client.get("/", headers={"X-Trilhas-SW": "aquecer"})
        self.assertEqual(resp.status_code, 204)
        # A navegação de verdade ainda mostra o aviso.
        self.assertContains(self.client.get("/"), "tópicos em andamento")

    def test_aquecer_nao_gasta_a_animacao_do_diamante(self):
        self.client.force_login(self.ana)
        self.client.get("/")  # grava diamantes_vistos na sessão
        self.ana.profile.diamantes += 1
        self.ana.profile.save()
        resp = self.client.get("/", headers={"X-Trilhas-SW": "aquecer"})
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(self.client.get("/").context["diamantes_ganhos"], 1)

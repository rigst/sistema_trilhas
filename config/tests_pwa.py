"""PWA instalável: manifest, service worker na raiz e tags do base.html."""

import json
from pathlib import Path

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
        self.assertIn('navigator.serviceWorker.register("/sw.js")', html)

    def test_banner_de_instalacao_nasce_oculto(self):
        self.client.force_login(self.user)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn('id="pwa-banner"', html)
        self.assertRegex(html, r'<aside class="pwa-banner"[^>]*\bhidden\b')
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

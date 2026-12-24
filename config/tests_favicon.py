"""Ícones da aba e da tela inicial: arquivos no tamanho certo e /favicon.ico no ar."""

from django.contrib.staticfiles import finders
from django.test import TestCase
from PIL import Image


class FaviconTests(TestCase):
    def test_favicon_da_raiz_leva_ao_arquivo_sem_login(self):
        resposta = self.client.get("/favicon.ico")
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(resposta["Location"].endswith("/static/favicon.ico"))

    def test_ico_tem_os_tres_tamanhos_da_aba(self):
        with Image.open(finders.find("favicon.ico")) as icone:
            self.assertEqual(icone.info["sizes"], {(16, 16), (32, 32), (48, 48)})

    def test_icone_de_celular_e_opaco_e_tem_180px(self):
        with Image.open(finders.find("img/apple-touch-icon-180.png")) as icone:
            self.assertEqual((icone.size, icone.mode), ((180, 180), "RGB"))

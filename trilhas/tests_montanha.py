"""A trilha na montanha (trilhas/montanha.py e o template tag da cena)."""

import itertools
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase

from trilhas import montanha
from trilhas.models import Nivel
from trilhas.templatetags.montanha import QUADROS
from trilhas.tests import criar_trilha

NIVEIS = range(3, 11)
TOPICOS = range(3, 9)


def _caminhada(niveis, topicos):
    """Todas as posições de quem lê tópico por tópico e é aprovado nível a nível."""
    for aprovados in range(niveis + 1):
        for lidos in range(topicos + 1):
            yield montanha.posicao(niveis, aprovados, lidos, topicos)


class PosicaoTests(SimpleTestCase):
    def test_fica_entre_zero_e_um(self):
        for n, t in itertools.product(NIVEIS, TOPICOS):
            for p in _caminhada(n, t):
                self.assertGreaterEqual(p, 0.0)
                self.assertLessEqual(p, 1.0)

    def test_nunca_diminui_ao_ler_topico_ou_ser_aprovado(self):
        for n, t in itertools.product(NIVEIS, TOPICOS):
            passos = list(_caminhada(n, t))
            for antes, depois in itertools.pairwise(passos):
                self.assertLessEqual(antes, depois, (n, t))

    def test_aprovacao_avanca_alem_de_ler_tudo(self):
        # Ler tudo deixa a um passo do fim do trecho: o último passo é a avaliação.
        for n, t in itertools.product(NIVEIS, TOPICOS):
            leu_tudo = montanha.posicao(n, 0, t, t)
            aprovado = montanha.posicao(n, 1, 0, t)
            self.assertLess(leu_tudo, aprovado)

    def test_extremos(self):
        self.assertEqual(montanha.posicao(6, 0, 0, 5), 0.0)
        self.assertEqual(montanha.posicao(6, 6, 0, 5), 1.0)
        self.assertEqual(montanha.posicao(0, 0), 0.0)
        self.assertAlmostEqual(montanha.posicao(6, 2, 2, 5), (2 + 2 / 6) / 6)

    def test_valores_fora_da_faixa_nao_escapam(self):
        self.assertEqual(montanha.posicao(4, 9, 0, 3), 1.0)
        self.assertEqual(montanha.posicao(4, -1, -2, 3), 0.0)
        self.assertEqual(montanha.posicao(4, 0, 99, 3), montanha.posicao(4, 0, 3, 3))


def _sem_colisao(caixas):
    for a, b in itertools.combinations(caixas, 2):
        separadas = a[2] + 8 <= b[0] or b[2] + 8 <= a[0] or a[3] + 4 <= b[1] or b[3] + 4 <= a[1]
        if not separadas:
            return False
    return True


class RotulosTests(SimpleTestCase):
    def test_rotulos_do_mapa_nao_colidem(self):
        titulos = ["Um título de nível bem comprido para testar"] * 10
        for n in NIVEIS:
            for k in range(n * 8 + 1):
                r = montanha.rotulos_do_mapa(titulos[:n], k / (n * 8), "Você está aqui")
                self.assertTrue(_sem_colisao(r.caixas), (n, k))
                for x0, y0, x1, _y1 in r.caixas:
                    self.assertGreaterEqual(x0, 8)
                    self.assertLessEqual(x1, montanha.LARGURA_D - 8)
                    self.assertGreaterEqual(y0, 8)

    def test_rotulos_do_trecho_nao_colidem(self):
        rota = montanha.rotas()["trecho"]
        for t in TOPICOS:
            for lidos in range(t + 1):
                tr = montanha.Trecho(
                    t, lidos, "Tópico atual com nome comprido", "O seguinte também longo"
                )
                r = montanha.rotulos_do_trecho(tr, rota)
                self.assertTrue(_sem_colisao(r.caixas), (t, lidos))
                self.assertGreaterEqual(len(r.caixas), 1)  # "você" sempre entra

    def test_no_celular_nao_ha_rotulo(self):
        self.assertNotIn("<text", montanha.mapa(["A", "B", "C"], 0.4, celular=True))
        self.assertNotIn("<text", montanha.trecho(montanha.Trecho(5, 2, "x", "y"), celular=True))

    def test_titulo_vindo_da_ia_sai_escapado(self):
        svg = montanha.mapa(["<script>alert(1)</script>", "B & C", "<b>Fim</b>"], 0.0)
        self.assertNotIn("<script>", svg)
        self.assertNotIn("<b>", svg)
        self.assertIn("&lt;b&gt;Fim&lt;/b&gt;", svg)

    def test_rotulo_longo_e_encurtado(self):
        self.assertEqual(montanha.curto("x" * 40), "x" * 25 + "…")


class QuadrosNoCssTests(SimpleTestCase):
    """O CSS que põe a foto no lugar do slice tem as mesmas medidas dos quadros."""

    def test_medidas_iguais(self):
        css = (Path(settings.BASE_DIR) / "static" / "css" / "montanha.css").read_text(
            encoding="utf-8"
        )
        desktop, celular = css.split("@media(max-width:760px)", 1)
        for nome, q in QUADROS.items():
            for bloco, caixa in ((desktop, q.d), (celular, q.m)):
                if caixa is None:
                    continue
                padrao = (
                    r"\.q-"
                    + nome
                    + r"\{--vx:([-\d.]+);--vy:([-\d.]+);--vw:([-\d.]+);--vh:([-\d.]+)"
                )
                m = re.search(padrao, bloco)
                self.assertIsNotNone(m, nome)
                self.assertEqual(
                    tuple(float(v) for v in m.groups()), tuple(float(v) for v in caixa), nome
                )


class CenaNoTemplateTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("monte")
        self.trilha = criar_trilha(user, "Título <b>da IA</b>")
        self.trilha.niveis.update(titulo="<img src=x onerror=alert(1)>")

    def render(self, codigo, **ctx):
        return Template("{% load montanha %}" + codigo).render(Context(ctx))

    def test_cena_da_trilha_usa_picture_webp_e_escapa_titulo(self):
        html = self.render("{% cena_trilha trilha %}", trilha=self.trilha)
        self.assertIn("<picture", html)
        self.assertIn('type="image/webp"', html)
        self.assertIn("srcset=", html)
        self.assertIn('media="(max-width: 760px)"', html)
        self.assertNotIn("<img src=x", html)
        self.assertIn('data-montanha="trilha-', html)

    def test_cena_do_nivel(self):
        nivel = self.trilha.niveis.get(ordem=1)
        nivel.subtopicos.filter(ordem=1).update(lido=True)
        html = self.render("{% cena_nivel nivel %}", nivel=nivel)
        self.assertIn("1 de 3 tópicos lidos", html)
        self.assertIn("trecho-1192.webp", html)

    def test_posicao_vem_dos_dados_reais(self):
        from trilhas.templatetags.montanha import dados_da_trilha

        n1 = self.trilha.niveis.get(ordem=1)
        _, antes = dados_da_trilha(self.trilha)
        n1.subtopicos.filter(ordem=1).update(lido=True)
        _, depois = dados_da_trilha(self.trilha)
        Nivel.objects.filter(pk=n1.pk).update(status=Nivel.Status.APROVADO)
        _, aprovado = dados_da_trilha(self.trilha)
        self.assertLess(antes, depois)
        self.assertLess(depois, aprovado)
        self.assertEqual(aprovado, 0.5)

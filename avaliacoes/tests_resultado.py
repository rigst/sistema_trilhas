"""Título do reprovado (24): a diferença até a nota mínima, em questões."""

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from ai.services import corrigir_avaliacao
from avaliacoes.resultado import Parcela, faltam, titulo_do_reprovado
from avaliacoes.tests import montar_avaliacao
from trilhas.models import Trilha


def notas(certas, total=10):
    return [Parcela(10.0 if i < certas else 0.0) for i in range(total)]


class FaltamTests(SimpleTestCase):
    def test_uma_questao(self):
        self.assertEqual(faltam(notas(6), 7.0), 1)
        self.assertEqual(titulo_do_reprovado(1), "Faltou uma questão")

    def test_varias_questoes(self):
        self.assertEqual(faltam(notas(4), 7.0), 3)
        self.assertEqual(titulo_do_reprovado(3), "Faltaram 3 questões")

    def test_nota_minima_vem_da_trilha(self):
        self.assertEqual(faltam(notas(6), 8.0), 2)
        self.assertEqual(faltam(notas(6), 6.0), 0)

    def test_pesos_diferentes_viram_primeiro_as_que_mais_pesam(self):
        parcelas = [Parcela(10, 1), Parcela(0, 3), Parcela(0, 1), Parcela(0, 1)]
        # nota 10/6 = 1,67; virar a de peso 3 leva a 6,67; falta mais uma.
        self.assertEqual(faltam(parcelas, 7.0), 2)

    def test_sem_respostas(self):
        self.assertEqual(faltam([], 7.0), 0)


class TelaDoResultadoTests(TestCase):
    """A tela usa a conta: título pela diferença, só as erradas abertas."""

    def setUp(self):
        self.user = get_user_model().objects.create_user("res")
        self.client.force_login(self.user)

    def _tela(self, respostas, minima=7.0):
        trilha, _n1, _n2, av = montar_avaliacao(self.user, respostas)
        Trilha.objects.filter(pk=trilha.pk).update(nota_minima_aprovacao=minima)
        av.nivel.trilha.refresh_from_db()
        corrigir_avaliacao(av, self.user.profile)
        return self.client.get(reverse("avaliacoes:resultado", args=[av.pk])).content.decode()

    def test_faltou_uma(self):
        html = self._tela(["A"] * 6 + ["B"] * 4)
        self.assertIn("Faltou uma questão", html)
        self.assertIn("As 4 que escaparam", html)

    def test_faltaram_n_com_a_minima_da_trilha(self):
        html = self._tela(["A"] * 6 + ["B"] * 4, minima=8.0)
        self.assertIn("Faltaram 2 questões", html)

    def test_aprovado_mostra_so_as_erradas_abertas(self):
        html = self._tela(["A"] * 9 + ["B"])
        self.assertIn("Seu novo título", html)
        self.assertIn("A que escapou", html)
        aberta, fechada = html.split('<details class="correcao">', 1)
        self.assertEqual(aberta.count('class="er"'), 1)
        self.assertEqual(fechada.count('class="er"'), 10)

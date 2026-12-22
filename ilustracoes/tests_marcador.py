"""Parser do marcador e troca pelo HTML de cada estado."""

import time

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from ilustracoes.geracao import para_webp
from ilustracoes.marcador import MARCADOR_RE, SELO, extrair, substituir_ilustracoes
from ilustracoes.models import Ilustracao
from ilustracoes.prompt import MAX_DESCRICAO, hash_prompt, montar_prompt
from ilustracoes.tests_geracao import png_fake
from trilhas.mdrender import render_md

TEXTO = "Antes.\n\n{{ilustracao: azul + amarelo = verde | Mistura <secundária>}}\n\nDepois."


def criar(status, descricao="azul + amarelo = verde", legenda="Mistura <secundária>"):
    prompt = montar_prompt(descricao, legenda)
    ilu = Ilustracao(
        descricao=descricao,
        legenda=legenda,
        prompt_final=prompt,
        prompt_hash=hash_prompt(prompt),
        status=status,
    )
    if status == Ilustracao.Status.PRONTA:
        webp, _, _ = para_webp(png_fake())
        ilu.imagem.save("teste.webp", ContentFile(webp), save=False)
    ilu.save()
    return ilu


class ExtrairTests(TestCase):
    def test_descricao_e_legenda_com_espacos_aparados(self):
        self.assertEqual(
            extrair("{{ ilustração:  céu escuro   primeiro  |  Passo 1. }}"),
            [("céu escuro primeiro", "Passo 1")],
        )

    def test_fechado_com_uma_chave_so_ainda_e_marcador(self):
        # Visto na validação real: "{{ilustracao: ... | legenda}" (uma chave).
        texto = "A {{ilustracao: azul + amarelo | Verde} B {{ilustracao: x}}"
        self.assertEqual(extrair(texto), [("azul + amarelo", "Verde"), ("x", "")])

    def test_sem_legenda(self):
        self.assertEqual(extrair("{{ilustracao: pincel chato}}"), [("pincel chato", "")])

    def test_limite_de_quatro_e_descricao_truncada(self):
        texto = "".join(f"{{{{ilustracao: {'x' * 900} {i}}}}}" for i in range(6))
        itens = extrair(texto)
        self.assertEqual(len(itens), 4)
        self.assertEqual(len(itens[0][0]), MAX_DESCRICAO)

    def test_foto_e_outros_marcadores_nao_entram(self):
        self.assertEqual(extrair("{{foto: brush | Pincel}} {{ilustracao:}}"), [])

    def test_entrada_adversarial_e_linear(self):
        casos = [
            "{{ilustracao:" + " " * 50_000,
            "{{ilustracao: " + "a" * 50_000 + "|" + "b" * 50_000,
            "{{ilustracao:a" * 20_000,
            "{{" * 50_000,
            "{{ ilustracao: " + "a |" * 30_000,
        ]
        for caso in casos:
            inicio = time.perf_counter()
            MARCADOR_RE.sub("", caso)
            extrair(caso)
            self.assertLess(time.perf_counter() - inicio, 0.5, caso[:30])


@override_settings(GEMINI_API_KEY="chave-teste")
class SubstituirTests(TestCase):
    def test_pronta_vira_figure_com_img_lazy_legenda_e_selo(self):
        ilu = criar(Ilustracao.Status.PRONTA)
        saida = substituir_ilustracoes(TEXTO)
        self.assertNotIn("{{", saida)
        self.assertIn('<figure class="ilustracao-ia" data-ilustracao=', saida)
        self.assertIn(f'src="{ilu.imagem.url}"', saida)
        self.assertIn('loading="lazy"', saida)
        self.assertIn('width="1080" height="1350"', saida)
        self.assertIn('alt="Mistura &lt;secundária&gt;"', saida)
        self.assertIn(SELO, saida)
        self.assertTrue(saida.startswith("Antes."))
        self.assertTrue(saida.endswith("Depois."))

    def test_pendente_e_gerando_viram_aviso_de_carregamento(self):
        for status in (Ilustracao.Status.PENDENTE, Ilustracao.Status.GERANDO):
            Ilustracao.objects.all().delete()
            criar(status)
            saida = substituir_ilustracoes(TEXTO)
            self.assertIn("ilustracao-ia--carregando", saida)
            self.assertNotIn("<img", saida)

    def test_reprovada_erro_e_sem_pedido_somem(self):
        for status in (Ilustracao.Status.REPROVADA, Ilustracao.Status.ERRO, None):
            Ilustracao.objects.all().delete()
            if status:
                criar(status)
            saida = substituir_ilustracoes(TEXTO)
            self.assertEqual(saida, "Antes.\n\n\n\nDepois.")

    @override_settings(GEMINI_API_KEY="")
    def test_feature_desligada_remove_ate_a_pronta(self):
        criar(Ilustracao.Status.PRONTA)
        self.assertEqual(substituir_ilustracoes(TEXTO), "Antes.\n\n\n\nDepois.")

    def test_quinto_marcador_some(self):
        texto = "".join(f"{{{{ilustracao: cena {i}}}}}" for i in range(5))
        for i in range(5):
            criar(Ilustracao.Status.PENDENTE, descricao=f"cena {i}", legenda="")
        self.assertEqual(substituir_ilustracoes(texto).count("--carregando"), 4)

    def test_html_sobrevive_ao_render_sanitizado(self):
        ilu = criar(Ilustracao.Status.PRONTA)
        html = str(render_md(substituir_ilustracoes(TEXTO)))
        self.assertIn('<figure class="ilustracao-ia" data-ilustracao=', html)
        self.assertIn(f'src="{ilu.imagem.url}"', html)
        self.assertIn('loading="lazy"', html)
        self.assertIn("<figcaption>", html)
        self.assertIn('<small class="ilustracao-ia__selo">', html)

    def test_legenda_maliciosa_nao_vira_html_ativo(self):
        legenda = '"><script>alert(1)</script>'
        criar(Ilustracao.Status.PRONTA, legenda=legenda)
        texto = f"{{{{ilustracao: azul + amarelo = verde | {legenda}}}}}"
        html = str(render_md(substituir_ilustracoes(texto)))
        self.assertNotIn("<script", html)

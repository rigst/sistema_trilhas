"""Ciclo do pedido: auditoria, regeração, cache, cota, task e WEBP.

Cortes: `gemini.gerar_imagem` (o POST, testado à parte em tests_gemini) e
`ai.services.get_client` (o cliente anthropic). O resto roda de verdade:
_gerar_json, _debitar, Pillow, storage e banco.
"""

import io
import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from PIL import Image

from accounts.services import criar_visitante
from ilustracoes import auditoria, gemini, geracao, tasks
from ilustracoes.models import Ilustracao
from ilustracoes.prompt import hash_prompt, montar_prompt
from trilhas.models import Nivel, Subtopico, Trilha

User = get_user_model()

MARCADOR = "{{ilustracao: azul + amarelo = verde, guache sobre papel | Mistura secundária}}"


def png_fake(largura=896, altura=1120, cor=(30, 120, 200)):
    saida = io.BytesIO()
    Image.new("RGB", (largura, altura), cor).save(saida, "PNG")
    return saida.getvalue()


def resposta_claude(aprovada, problemas=()):
    texto = json.dumps({"aprovada": aprovada, "problemas": list(problemas)})
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=texto)],
        stop_reason="end_turn",
        usage=SimpleNamespace(
            input_tokens=1500,
            output_tokens=200,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        ),
    )


class Base(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("pintora", password="x-senha-1")
        self.profile = self.user.profile
        trilha = Trilha.objects.create(user=self.user, tema_livre="guache", titulo="Guache")
        nivel = Nivel.objects.create(trilha=trilha, ordem=1, titulo="Cores")
        self.sub = Subtopico.objects.create(
            nivel=nivel, ordem=1, titulo="Misturas", conteudo_md=f"Texto.\n\n{MARCADOR}\n"
        )
        self.gerar = self._patch("ilustracoes.geracao.gemini.gerar_imagem", return_value=png_fake())
        self.client_ia = mock.MagicMock()
        self._patch("ai.services.get_client", return_value=self.client_ia)

    def _patch(self, alvo, **kw):
        p = mock.patch(alvo, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def vereditos(self, *respostas):
        self.client_ia.messages.create.side_effect = list(respostas)

    def pedido(self, descricao="azul + amarelo", legenda="Mistura", **kw):
        prompt = montar_prompt(descricao, legenda)
        return Ilustracao.objects.create(
            descricao=descricao,
            legenda=legenda,
            prompt_final=prompt,
            prompt_hash=hash_prompt(prompt),
            subtopico=kw.pop("subtopico", self.sub),
            **kw,
        )


@override_settings(GEMINI_API_KEY="chave-teste", CUSTO_IMAGEM_USD="0.07")
class AuditoriaTests(Base):
    def test_aprovada_na_primeira_fica_pronta_em_webp_de_1080(self):
        self.vereditos(resposta_claude(True))
        ilu = self.pedido()
        self.assertEqual(geracao.executar(ilu.pk), Ilustracao.Status.PRONTA)
        ilu.refresh_from_db()
        self.assertEqual(ilu.status, Ilustracao.Status.PRONTA)
        self.assertEqual(ilu.tentativas, 1)
        self.assertEqual(ilu.custo_estimado_usd, Decimal("0.0700"))
        self.assertTrue(ilu.imagem.name.startswith("ilustracoes/"))
        self.assertTrue(ilu.imagem.name.endswith(".webp"))
        with Image.open(ilu.imagem.path) as img:
            self.assertEqual(img.format, "WEBP")
            self.assertEqual(img.size, (1080, 1350))
        self.assertEqual((ilu.largura, ilu.altura), (1080, 1350))

    def test_auditoria_recebe_a_imagem_e_debita_os_tokens(self):
        self.vereditos(resposta_claude(True))
        ilu = self.pedido()
        geracao.executar(ilu.pk)
        kwargs = self.client_ia.messages.create.call_args.kwargs
        conteudo = kwargs["messages"][0]["content"]
        self.assertEqual(conteudo[0]["type"], "image")
        self.assertEqual(conteudo[0]["source"]["media_type"], "image/webp")
        self.assertIn("azul + amarelo", conteudo[1]["text"])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.tokens_usados_mes, 1700)
        # custo da auditoria + custo da imagem
        self.assertGreater(self.profile.custo_acumulado, Decimal("0.07"))

    def test_reprova_regera_com_os_problemas_e_aprova(self):
        self.vereditos(resposta_claude(False, ["O verde saiu marrom"]), resposta_claude(True))
        ilu = self.pedido()
        self.assertEqual(geracao.executar(ilu.pk), Ilustracao.Status.PRONTA)
        self.assertEqual(self.gerar.call_count, 2)
        segundo_prompt = self.gerar.call_args_list[1].args[0]
        self.assertIn("O verde saiu marrom", segundo_prompt)
        self.assertNotIn("marrom", self.gerar.call_args_list[0].args[0])
        ilu.refresh_from_db()
        self.assertEqual(ilu.tentativas, 2)
        self.assertEqual(ilu.custo_estimado_usd, Decimal("0.1400"))

    def test_reprova_duas_vezes_fica_reprovada_sem_terceira_geracao(self):
        self.vereditos(
            resposta_claude(False, ["verde saiu marrom"]),
            resposta_claude(False, ["texto com erro de grafia"]),
        )
        ilu = self.pedido()
        self.assertEqual(geracao.executar(ilu.pk), Ilustracao.Status.REPROVADA)
        self.assertEqual(self.gerar.call_count, 2)
        ilu.refresh_from_db()
        self.assertEqual(ilu.status, Ilustracao.Status.REPROVADA)
        # As duas rodadas ficam registradas para a revisão no admin.
        self.assertIn("verde saiu marrom", ilu.motivo_reprovacao)
        self.assertIn("erro de grafia", ilu.motivo_reprovacao)

    def test_falha_da_auditoria_nao_aprova_e_guarda_para_auditar_depois(self):
        self.client_ia.messages.create.side_effect = RuntimeError("overloaded")
        ilu = self.pedido()
        with self.assertRaises(auditoria.AuditoriaIndisponivel):
            geracao.executar(ilu.pk)
        ilu.refresh_from_db()
        self.assertEqual(ilu.status, Ilustracao.Status.ERRO)
        self.assertTrue(ilu.aguardando_auditoria)
        self.assertTrue(ilu.imagem)
        # Na volta, só audita a imagem já paga: nenhuma geração nova.
        self.client_ia.messages.create.side_effect = [resposta_claude(True)]
        self.assertEqual(geracao.executar(ilu.pk), Ilustracao.Status.PRONTA)
        self.assertEqual(self.gerar.call_count, 1)

    def test_veredito_fora_do_formato_nao_aprova(self):
        ruim = resposta_claude(True)
        ruim.content[0].text = json.dumps({"aprovada": "sim", "problemas": []})
        self.vereditos(ruim)
        ilu = self.pedido()
        with self.assertRaises(auditoria.AuditoriaIndisponivel):
            geracao.executar(ilu.pk)
        ilu.refresh_from_db()
        self.assertNotEqual(ilu.status, Ilustracao.Status.PRONTA)

    def test_erro_definitivo_do_gemini_grava_erro_sem_relancar(self):
        self.gerar.side_effect = gemini.GeminiErro("HTTP 400 do Gemini")
        ilu = self.pedido()
        self.assertEqual(geracao.executar(ilu.pk), Ilustracao.Status.ERRO)
        ilu.refresh_from_db()
        self.assertIn("400", ilu.erro)
        self.assertEqual(ilu.tentativas, 0)

    def test_erro_transitorio_do_gemini_relanca_para_o_retry(self):
        self.gerar.side_effect = gemini.GeminiErro("HTTP 503", transitorio=True)
        ilu = self.pedido()
        with self.assertRaises(gemini.GeminiErro):
            geracao.executar(ilu.pk)
        ilu.refresh_from_db()
        self.assertEqual(ilu.status, Ilustracao.Status.ERRO)

    def test_limite_de_geracoes_por_pedido(self):
        ilu = self.pedido(tentativas=geracao.MAX_GERACOES, status=Ilustracao.Status.ERRO)
        self.assertEqual(geracao.executar(ilu.pk), Ilustracao.Status.ERRO)
        self.gerar.assert_not_called()


@override_settings(GEMINI_API_KEY="chave-teste")
class TaskIdempotenteTests(Base):
    def test_pronta_nao_gera_de_novo(self):
        ilu = self.pedido(status=Ilustracao.Status.PRONTA)
        tasks.gerar_ilustracao.apply(args=[ilu.pk])
        self.gerar.assert_not_called()

    def test_outra_worker_gerando_sai_sem_fazer_nada(self):
        ilu = self.pedido(status=Ilustracao.Status.GERANDO)
        self.assertIsNone(geracao.executar(ilu.pk))
        self.gerar.assert_not_called()

    def test_gerando_travado_ha_muito_tempo_pode_ser_retomado(self):
        ilu = self.pedido(status=Ilustracao.Status.GERANDO)
        Ilustracao.objects.filter(pk=ilu.pk).update(
            atualizada_em=ilu.atualizada_em - geracao.TRAVA_GERANDO * 2
        )
        self.vereditos(resposta_claude(True))
        self.assertEqual(geracao.executar(ilu.pk), Ilustracao.Status.PRONTA)

    def test_reprovada_e_inexistente_saem(self):
        ilu = self.pedido(status=Ilustracao.Status.REPROVADA)
        self.assertIsNone(geracao.executar(ilu.pk))
        self.assertIsNone(geracao.executar(999_999))
        self.gerar.assert_not_called()

    def test_task_do_subtopico_registra_e_gera(self):
        self.vereditos(resposta_claude(True))
        tasks.gerar_ilustracoes_do_subtopico.apply(args=[self.sub.pk])
        ilu = Ilustracao.objects.get()
        self.assertEqual(ilu.status, Ilustracao.Status.PRONTA)
        self.assertEqual(ilu.subtopico, self.sub)
        self.assertEqual(ilu.legenda, "Mistura secundária")
        # Rodar de novo não paga nada.
        tasks.gerar_ilustracoes_do_subtopico.apply(args=[self.sub.pk])
        self.assertEqual(self.gerar.call_count, 1)


@override_settings(GEMINI_API_KEY="chave-teste", QUOTA_IMAGENS_MES=60)
class CotaECacheTests(Base):
    def test_perfil_novo_nasce_com_o_balde_do_env(self):
        self.assertEqual(self.profile.imagens_mes, 60)

    def test_registrar_consome_uma_imagem_por_pedido_novo(self):
        texto = MARCADOR + "\n{{ilustracao: vermelho + azul = roxo | Roxo}}"
        pks = geracao.registrar(texto, subtopico=self.sub, profile=self.profile)
        self.assertEqual(len(pks), 2)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.imagens_usadas_mes, 2)

    def test_cache_por_hash_nao_consome_cota_nem_cria_outro_pedido(self):
        geracao.registrar(MARCADOR, subtopico=self.sub, profile=self.profile)
        Ilustracao.objects.update(status=Ilustracao.Status.PRONTA)
        outro = User.objects.create_user("outra", password="x-senha-2").profile
        pks = geracao.registrar(MARCADOR, profile=outro)
        self.assertEqual(pks, [])
        outro.refresh_from_db()
        self.assertEqual(outro.imagens_usadas_mes, 0)
        self.assertEqual(Ilustracao.objects.count(), 1)

    def test_sem_cota_nao_registra(self):
        self.profile.imagens_mes = 1
        self.profile.imagens_usadas_mes = 1
        self.profile.save()
        self.assertEqual(geracao.registrar(MARCADOR, profile=self.profile), [])
        self.assertFalse(Ilustracao.objects.exists())

    def test_visitante_tem_zero_mesmo_com_limite_editado(self):
        visitante, _ = criar_visitante()
        p = visitante.profile
        self.assertEqual(p.imagens_mes, 0)
        p.imagens_mes = 10
        p.save()
        self.assertEqual(p.imagens_restantes, 0)
        self.assertFalse(p.consumir_imagem())
        self.assertEqual(geracao.registrar(MARCADOR, profile=p), [])

    def test_virada_do_mes_zera_o_uso(self):
        self.profile.imagens_usadas_mes = 60
        self.profile.quota_ref = date(2020, 1, 1)
        self.profile.save()
        self.assertEqual(self.profile.imagens_restantes, 60)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.imagens_usadas_mes, 0)

    def test_consumir_respeita_o_teto(self):
        self.profile.imagens_mes = 2
        self.profile.save()
        self.assertTrue(self.profile.consumir_imagem())
        self.assertTrue(self.profile.consumir_imagem())
        self.assertFalse(self.profile.consumir_imagem())
        self.assertEqual(self.profile.imagens_usadas_mes, 2)

    def test_limite_de_quatro_por_texto(self):
        texto = "\n".join(f"{{{{ilustracao: cena {i} | L{i}}}}}" for i in range(7))
        self.assertEqual(len(geracao.registrar(texto, profile=self.profile)), 4)


class DesligadaTests(Base):
    @override_settings(GEMINI_API_KEY="")
    def test_sem_chave_nada_e_registrado_nem_gerado(self):
        self.assertEqual(geracao.registrar(MARCADOR, profile=self.profile), [])
        resultado = tasks.gerar_ilustracoes_do_subtopico.apply(args=[self.sub.pk]).get()
        self.assertEqual(resultado, "ilustrações desligadas")
        self.assertFalse(Ilustracao.objects.exists())
        self.gerar.assert_not_called()
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.imagens_usadas_mes, 0)


class WebpTests(TestCase):
    def test_redimensiona_para_1080_mantendo_a_proporcao(self):
        webp, largura, altura = geracao.para_webp(png_fake(896, 1120))
        self.assertEqual((largura, altura), (1080, 1350))
        with Image.open(io.BytesIO(webp)) as img:
            self.assertEqual(img.format, "WEBP")
            self.assertEqual(img.size, (1080, 1350))

    def test_png_com_transparencia_vira_rgb(self):
        saida = io.BytesIO()
        Image.new("RGBA", (1600, 2000), (0, 0, 0, 0)).save(saida, "PNG")
        webp, largura, _ = geracao.para_webp(saida.getvalue())
        self.assertEqual(largura, 1080)
        with Image.open(io.BytesIO(webp)) as img:
            self.assertEqual(img.mode, "RGB")


@override_settings(GEMINI_API_KEY="chave-teste")
class ComandoTesteTests(Base):
    def test_gera_audita_copia_e_relata(self):
        import tempfile

        self.vereditos(resposta_claude(True))
        saida = io.StringIO()
        with tempfile.TemporaryDirectory() as pasta:
            call_command(
                "gerar_ilustracao_teste",
                "cartela de misturas",
                legenda="Primárias",
                copiar_para=pasta,
                stdout=saida,
            )
            texto = saida.getvalue()
            self.assertIn("Veredito: pronta", texto)
            self.assertIn("US$ 0.07", texto)
            self.assertIn(pasta, texto)
        ilu = Ilustracao.objects.get()
        self.assertIsNone(ilu.subtopico)
        # Segunda vez: do cache, sem gerar.
        call_command(
            "gerar_ilustracao_teste", "cartela de misturas", legenda="Primárias", stdout=saida
        )
        self.assertEqual(self.gerar.call_count, 1)
        self.assertIn("Do cache", saida.getvalue())

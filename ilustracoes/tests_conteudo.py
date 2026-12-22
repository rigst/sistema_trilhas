"""Conteúdo prático pede ilustrações: perfil visual no sumário, instrução no
prompt do subtópico, poda por perfil e criação dos pedidos depois do texto.

Cortes: `_gerar_json` (sumário), `client.messages.stream` (conteúdo) e
`tasks.gerar_ilustracao.delay` (a geração em si é testada em tests_geracao).
"""

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from ai import prompts, services
from ai import tasks as ai_tasks
from ai.tests_services import resposta_fake, usage_fake
from ilustracoes import fluxo, perfil
from ilustracoes.models import Ilustracao
from trilhas.models import Nivel, Subtopico, Trilha

User = get_user_model()


def marcador(n):
    return f"{{{{ilustracao: painel {n} de guache azul sobre papel | Passo {n}}}}}"


def texto_com(n):
    secoes = [f"### Seção {i}\n\nTexto da seção {i}.\n\n{marcador(i)}\n" for i in range(1, n + 1)]
    return "\n---\n\n".join(secoes)


class PerfilSumarioTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sumario", password="x-senha-1")
        self.trilha = Trilha.objects.create(user=self.user, tema_livre="Pintura em guache")

    def _payload(self, **extra):
        base = {
            "titulo": "Pintura em guache",
            "descricao": "d",
            "emblema": "🎨",
            "categoria": "Artes",
            "objetivos": [],
            "niveis": [
                {
                    "titulo": "N1",
                    "resumo": "r",
                    "faixa": "iniciante",
                    "titulo_concedido": "t",
                    "subtopicos": [{"titulo": "Cores", "descricao_curta": "d"}],
                }
            ],
        }
        return {**base, **extra}

    def _gerar(self, payload):
        with (
            mock.patch.object(services, "_gerar_json", return_value=payload) as gerar,
            mock.patch.object(services, "buscar_capa", return_value=""),
            mock.patch.object(services, "baixar_para_media", return_value=""),
        ):
            services.gerar_sumario(self.trilha)
        self.trilha.refresh_from_db()
        return gerar

    def test_guarda_o_perfil_decidido_pela_ia(self):
        self._gerar(self._payload(perfil_visual="pratico"))
        self.assertEqual(self.trilha.perfil_visual, Trilha.PerfilVisual.PRATICO)

    def test_perfil_invalido_ou_ausente_vira_conceitual(self):
        self._gerar(self._payload(perfil_visual="fotografico"))
        self.assertEqual(self.trilha.perfil_visual, Trilha.PerfilVisual.CONCEITUAL)
        self._gerar(self._payload())
        self.assertEqual(self.trilha.perfil_visual, Trilha.PerfilVisual.CONCEITUAL)

    def test_schema_e_instrucoes_pedem_o_perfil(self):
        gerar = self._gerar(self._payload(perfil_visual="misto"))
        _system, user, schema = gerar.call_args.args[:3]
        self.assertIn("perfil_visual", schema["required"])
        self.assertEqual(
            schema["properties"]["perfil_visual"]["enum"], ["conceitual", "misto", "pratico"]
        )
        self.assertIn(prompts.CRITERIO_PERFIL_VISUAL, user)
        for exemplo in ("guache", "culinária", "programação", "direito"):
            self.assertIn(exemplo, user)

    def test_trilha_existente_nasce_conceitual(self):
        self.assertEqual(self.trilha.perfil_visual, Trilha.PerfilVisual.CONCEITUAL)


class PromptSubtopicoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("prompt", password="x-senha-1")
        self.trilha = Trilha.objects.create(user=self.user, tema_livre="guache", titulo="Guache")
        nivel = Nivel.objects.create(trilha=self.trilha, ordem=1, titulo="N1")
        self.sub = Subtopico.objects.create(nivel=nivel, ordem=1, titulo="Misturas")
        Subtopico.objects.create(nivel=nivel, ordem=2, titulo="Depois")

    def _gerar(self, perfil_visual, texto="Texto."):
        self.trilha.perfil_visual = perfil_visual
        self.trilha.save(update_fields=["perfil_visual"])
        stream = mock.MagicMock()
        stream.__enter__.return_value = stream
        stream.get_final_message.return_value = resposta_fake(texto, usage=usage_fake(10, 20))
        client = mock.Mock()
        client.messages.stream.return_value = stream
        with (
            mock.patch.object(services, "get_client", return_value=client),
            mock.patch.object(services, "inserir_fotos_conteudo", side_effect=lambda t, **kw: t),
        ):
            saida = services.gerar_conteudo_subtopico(Subtopico.objects.get(pk=self.sub.pk))
        kwargs = client.messages.stream.call_args.kwargs
        return saida, kwargs["messages"][0]["content"], kwargs["system"][0]["text"]

    def test_pratico_pede_ate_4_no_user_prompt(self):
        _saida, user, system = self._gerar("pratico")
        self.assertIn("{{ilustracao: descrição detalhada | legenda curta}}", user)
        self.assertIn("de 2 a 4 ilustrações", user)
        self.assertIn("fecha com DUAS chaves", user)
        for tipo in ("paleta de cores", "A + B = C", "painéis numerados", "certo x errado"):
            self.assertIn(tipo, user)
        self.assertIn("{{foto: ...}}", user)
        # A instrução vai no pedido, não no system (que é cacheado igual para todos).
        self.assertNotIn("ilustracao", system)

    def test_misto_pede_ate_2(self):
        _saida, user, _system = self._gerar("misto")
        self.assertIn("no MÁXIMO 2 ilustrações", user)
        self.assertNotIn("inclua de 2", user)

    def test_conceitual_nao_menciona_ilustracao(self):
        _saida, user, system = self._gerar("conceitual")
        self.assertNotIn("ilustra", user.lower())
        self.assertNotIn("ilustra", system.lower())

    def test_conceitual_remove_marcador_que_escapou(self):
        saida, _user, _system = self._gerar("conceitual", texto_com(2))
        self.assertNotIn("{{ilustracao", saida)
        self.assertIn("Texto da seção 2.", saida)

    def test_misto_poda_ao_limite(self):
        saida, _user, _system = self._gerar("misto", texto_com(4))
        self.assertEqual(saida.count("{{ilustracao"), 2)
        self.assertIn(marcador(1), saida)
        self.assertIn(marcador(2), saida)
        self.assertNotIn(marcador(3), saida)

    def test_pratico_mantem_ate_4(self):
        saida, _user, _system = self._gerar("pratico", texto_com(5))
        self.assertEqual(saida.count("{{ilustracao"), 4)


class PodarTests(SimpleTestCase):
    def test_remove_a_linha_inteira_do_marcador(self):
        texto = f"Antes.\n\n{marcador(1)}\n\nDepois."
        self.assertEqual(perfil.podar(texto, 0), "Antes.\n\n\nDepois.")

    def test_marcador_fechado_com_uma_chave_so_conta(self):
        # Caso da validação real: o modelo fechou com "}" em vez de "}}".
        texto = "A.\n\n{{ilustracao: azul + amarelo | Verde}\n\nB {{ilustracao: x | y}}"
        self.assertEqual(perfil.podar(texto, 1), "A.\n\n{{ilustracao: azul + amarelo | Verde}\n\nB")
        self.assertEqual(perfil.podar(texto, 0).count("ilustracao"), 0)

    def test_nao_mexe_em_foto_nem_em_texto_sem_marcador(self):
        texto = "Antes.\n{{foto: gouache palette | Paleta}}\nDepois."
        self.assertEqual(perfil.podar(texto, 0), texto)
        self.assertEqual(perfil.podar("", 0), "")

    def test_instrucao_por_perfil(self):
        self.assertEqual(perfil.instrucao("conceitual"), "")
        self.assertEqual(perfil.instrucao("lixo"), "")
        self.assertIn("no MÁXIMO 2", perfil.instrucao("misto"))
        self.assertIn("de 2 a 4", perfil.instrucao("pratico"))
        # O botão retroativo encolhe o pedido à cota que sobrou.
        self.assertIn("de 2 a 3", perfil.instrucao("pratico", 3))
        self.assertIn("No MÁXIMO 1 ilustração", perfil.instrucao("pratico", 1))
        self.assertEqual(perfil.instrucao("misto", 0), "")


@override_settings(GEMINI_API_KEY="chave-teste", QUOTA_IMAGENS_MES=60)
class FluxoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("fluxo", password="x-senha-1")
        self.profile = self.user.profile
        self.profile.imagens_mes = 10
        self.profile.save(update_fields=["imagens_mes"])
        self.trilha = Trilha.objects.create(
            user=self.user, tema_livre="guache", titulo="Guache", perfil_visual="pratico"
        )
        nivel = Nivel.objects.create(trilha=self.trilha, ordem=1, titulo="N1")
        self.sub = Subtopico.objects.create(
            nivel=nivel, ordem=1, titulo="Misturas", status=Subtopico.Status.GERANDO
        )
        p = mock.patch("ilustracoes.tasks.gerar_ilustracao.delay")
        self.delay = p.start()
        self.addCleanup(p.stop)

    def _task(self, texto):
        with (
            mock.patch.object(ai_tasks.services, "gerar_conteudo_subtopico", return_value=texto),
            mock.patch.object(ai_tasks, "_disparar_retrieval"),
            self.captureOnCommitCallbacks(execute=False) as callbacks,
        ):
            ai_tasks.task_gerar_subtopico.run(self.sub.pk)
        return callbacks

    def test_texto_salvo_cria_pendentes_e_dispara_so_depois_do_commit(self):
        callbacks = self._task(texto_com(2))
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.status, Subtopico.Status.PRONTO)
        pendentes = Ilustracao.objects.filter(subtopico=self.sub)
        self.assertEqual(pendentes.count(), 2)
        self.assertTrue(all(i.status == Ilustracao.Status.PENDENTE for i in pendentes))
        # Nada foi enfileirado antes do commit...
        self.delay.assert_not_called()
        self.assertEqual(len(callbacks), 1)
        callbacks[0]()
        # ...e no commit, uma task por pedido.
        self.assertEqual(
            sorted(c.args[0] for c in self.delay.call_args_list), sorted(p.pk for p in pendentes)
        )
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.imagens_usadas_mes, 2)

    def test_misto_registra_no_maximo_2(self):
        self.trilha.perfil_visual = "misto"
        self.trilha.save(update_fields=["perfil_visual"])
        self._task(texto_com(4))
        self.assertEqual(Ilustracao.objects.filter(subtopico=self.sub).count(), 2)

    def test_conceitual_nao_registra_nada(self):
        self.trilha.perfil_visual = "conceitual"
        self.trilha.save(update_fields=["perfil_visual"])
        callbacks = self._task(texto_com(2))
        self.assertFalse(Ilustracao.objects.exists())
        self.assertEqual(callbacks, [])

    def test_sem_cota_o_texto_fica_pronto_e_nada_nasce(self):
        self.profile.imagens_mes = 0
        self.profile.save(update_fields=["imagens_mes"])
        self._task(texto_com(2))
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.status, Subtopico.Status.PRONTO)
        self.assertFalse(Ilustracao.objects.exists())

    def test_cota_parcial_registra_so_o_que_cabe(self):
        self.profile.imagens_mes = 1
        self.profile.save(update_fields=["imagens_mes"])
        self._task(texto_com(3))
        self.assertEqual(Ilustracao.objects.count(), 1)

    @override_settings(GEMINI_API_KEY="")
    def test_feature_desligada_nao_registra(self):
        self._task(texto_com(2))
        self.assertFalse(Ilustracao.objects.exists())

    def test_falha_no_agendamento_nao_derruba_o_texto(self):
        with mock.patch.object(fluxo.geracao, "registrar", side_effect=RuntimeError("banco")):
            self._task(texto_com(1))
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.status, Subtopico.Status.PRONTO)
        self.assertIn("{{ilustracao", self.sub.conteudo_md)

    def test_broker_fora_do_ar_nao_derruba_o_commit(self):
        self.delay.side_effect = ConnectionError("broker")
        callbacks = self._task(texto_com(1))
        callbacks[0]()  # não levanta
        self.assertEqual(Ilustracao.objects.get().status, Ilustracao.Status.PENDENTE)


class VideoTests(SimpleTestCase):
    def test_roteiro_descreve_a_ilustracao_em_voz(self):
        self.assertIn("{{ilustracao: descrição | legenda}}", prompts.SYSTEM_ROTEIRO_VIDEO)
        self.assertIn("NUNCA leia o marcador", prompts.SYSTEM_ROTEIRO_VIDEO)

    def test_slide_nao_mostra_o_marcador_cru(self):
        from trilhas import video_slides

        html = video_slides._slide_conteudo(f"### Misturas\n\nTexto.\n\n{marcador(1)}\n")
        self.assertIn("Texto.", html)
        self.assertNotIn("{{ilustracao", html)
        self.assertNotIn("painel 1", html)

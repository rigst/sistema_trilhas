"""Ilustrações no leitor: estado para o polling, botão "Gerar ilustrações" e o
HTML de cada estado na página do subtópico."""

import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse

from ai import services
from ai.services import IAError
from ilustracoes.geracao import para_webp
from ilustracoes.marcador import chave
from ilustracoes.models import Ilustracao
from ilustracoes.prompt import hash_prompt, montar_prompt
from ilustracoes.tests_geracao import png_fake
from trilhas.models import Nivel, Subtopico, Trilha

User = get_user_model()
SENHA = "x-senha-bem-longa-1"

TEXTO_SEM = (
    "### Cores primárias\n\nAzul, amarelo e vermelho.\n\n---\n\n"
    "### Consistência\n\nA tinta deve ficar cremosa.\n\n---\n\n"
    '!!! resumo "Resumo"\n    Pontos-chave.\n'
)


def marcador(descricao, legenda):
    return f"{{{{ilustracao: {descricao} | {legenda}}}}}"


@override_settings(GEMINI_API_KEY="chave-teste")
class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.dono = User.objects.create_user("dona", password=SENHA)
        self.dono.profile.imagens_mes = 10
        self.dono.profile.save(update_fields=["imagens_mes"])
        self.outro = User.objects.create_user("intruso", password=SENHA)
        self.trilha = Trilha.objects.create(
            user=self.dono,
            tema_livre="guache",
            titulo="Guache",
            perfil_visual="pratico",
            status=Trilha.Status.EM_ANDAMENTO,
        )
        self.nivel = Nivel.objects.create(
            trilha=self.trilha, ordem=1, titulo="Cores", status=Nivel.Status.DISPONIVEL
        )
        self.sub = Subtopico.objects.create(
            nivel=self.nivel,
            ordem=1,
            titulo="Misturas",
            status=Subtopico.Status.PRONTO,
            conteudo_md=TEXTO_SEM,
            lido=True,
        )
        self.client.force_login(self.dono)

    def ilustracao(self, descricao, legenda, status, com_imagem=False):
        prompt = montar_prompt(descricao, legenda)
        ilu = Ilustracao.objects.create(
            subtopico=self.sub,
            descricao=descricao,
            legenda=legenda,
            prompt_final=prompt,
            prompt_hash=hash_prompt(prompt),
            status=status,
        )
        if com_imagem:
            webp, _l, _a = para_webp(png_fake())
            ilu.imagem.save("teste.webp", ContentFile(webp), save=True)
        return ilu

    def com_marcadores(self, *pares):
        linhas = "\n\n".join(marcador(d, legenda) for d, legenda in pares)
        self.sub.conteudo_md = f"{TEXTO_SEM}\n\n{linhas}\n"
        self.sub.save(update_fields=["conteudo_md"])

    def url_topico(self):
        return reverse("trilhas:topico", args=[self.nivel.pk, self.sub.ordem])


class EstadoTests(Base):
    def url(self, pk=None):
        return reverse("ilustracoes:estado", args=[pk or self.sub.pk])

    def test_estado_de_cada_ilustracao_na_ordem_do_texto(self):
        pronta = self.ilustracao("pronta", "Legenda pronta", "pronta", com_imagem=True)
        gerando = self.ilustracao("gerando", "Legenda gerando", "pendente")
        self.ilustracao("ruim", "Legenda ruim", "reprovada")
        self.com_marcadores(
            ("pronta", "Legenda pronta"), ("gerando", "Legenda gerando"), ("ruim", "Legenda ruim")
        )
        resp = self.client.get(self.url())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Cache-Control"], "no-store")
        dados = resp.json()
        self.assertEqual(dados["pendentes"], 1)
        itens = dados["ilustracoes"]
        self.assertEqual([i["status"] for i in itens], ["pronta", "gerando", "ausente"])
        self.assertEqual(itens[0]["id"], chave(pronta.prompt_hash))
        self.assertEqual(itens[0]["src"], pronta.imagem.url)
        self.assertEqual(itens[0]["legenda"], "Legenda pronta")
        self.assertEqual((itens[0]["largura"], itens[0]["altura"]), (1080, 1350))
        self.assertEqual(itens[1], {"id": chave(gerando.prompt_hash), "status": "gerando"})

    def test_marcador_sem_pedido_aparece_como_ausente(self):
        self.com_marcadores(("sem cota", "Nada"))
        self.assertEqual(self.client.get(self.url()).json()["ilustracoes"][0]["status"], "ausente")

    def test_outro_usuario_recebe_404(self):
        self.client.force_login(self.outro)
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    def test_anonimo_vai_para_o_login(self):
        self.client.logout()
        resp = self.client.get(self.url())
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login/", resp["Location"])

    def test_subtopico_inexistente_404(self):
        self.assertEqual(self.client.get(self.url(pk=999999)).status_code, 404)

    def test_so_get(self):
        self.assertEqual(self.client.post(self.url()).status_code, 405)


def resposta_propostas(*itens):
    return {
        "ilustracoes": [dict(zip(("secao", "descricao", "legenda"), i, strict=True)) for i in itens]
    }


class GerarRetroativoTests(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch("ilustracoes.tasks.gerar_ilustracao.delay")
        self.delay = p.start()
        self.addCleanup(p.stop)

    def url(self):
        return reverse("ilustracoes:gerar", args=[self.sub.pk])

    def post(self, resposta=None, **kw):
        with (
            mock.patch.object(services, "_gerar_json", **kw) as gerar,
            self.captureOnCommitCallbacks(execute=True),
        ):
            if resposta is not None:
                gerar.return_value = resposta
            resp = self.client.post(self.url())
        self.sub.refresh_from_db()
        return resp, gerar

    def mensagens(self, resp):
        # Sem seguir o redirect: abrir o leitor dispararia (em eager) a
        # pré-geração de exercícios e a questão de verificação.
        return [str(m) for m in get_messages(resp.wsgi_request)]

    def test_dono_gera_marcadores_no_fim_das_secoes_e_enfileira(self):
        gerado_em = self.sub.gerado_em
        resp, gerar = self.post(
            resposta_propostas(
                (1, "Três círculos: azul, amarelo e vermelho puros", "As primárias"),
                (2, "Três pinceladas: grossa, cremosa, aguada", "O ponto certo é a do meio"),
            )
        )
        self.assertRedirects(resp, self.url_topico(), fetch_redirect_response=False)
        texto = self.sub.conteudo_md
        secoes = texto.split("\n---\n")
        self.assertIn("{{ilustracao: Três círculos", secoes[0])
        self.assertTrue(secoes[0].rstrip().endswith("| As primárias}}"))
        self.assertIn("{{ilustracao: Três pinceladas", secoes[1])
        self.assertNotIn("ilustracao", secoes[2])
        self.assertIn("Azul, amarelo e vermelho.", texto)
        # O texto muda sem mexer no gerado_em (não desatualiza o vídeo do nível).
        self.assertEqual(self.sub.gerado_em, gerado_em)
        self.assertEqual(Ilustracao.objects.filter(status="pendente").count(), 2)
        self.assertEqual(self.delay.call_count, 2)
        self.assertIn("Gerando as ilustrações", " ".join(self.mensagens(resp)))
        # A chamada é curta: pouco texto de cada seção e esforço baixo.
        self.assertEqual(gerar.call_args.kwargs["effort"], "low")
        self.assertIn("até 4 ilustrações", gerar.call_args.args[1])

    def test_misto_pede_no_maximo_2_e_ignora_excesso_e_secao_invalida(self):
        self.trilha.perfil_visual = "misto"
        self.trilha.save(update_fields=["perfil_visual"])
        self.post(
            resposta_propostas(
                (9, "seção que não existe", "x"),
                (1, "a", "A"),
                (1, "repetida na mesma seção", "x"),
                (2, "b", "B"),
                (3, "c", "C"),
            )
        )
        self.assertEqual(self.sub.conteudo_md.count("{{ilustracao"), 2)
        self.assertNotIn("repetida", self.sub.conteudo_md)

    def test_limite_respeita_a_cota_restante(self):
        self.dono.profile.imagens_mes = 1
        self.dono.profile.save(update_fields=["imagens_mes"])
        _resp, gerar = self.post(resposta_propostas((1, "a", "A"), (2, "b", "B")))
        self.assertIn("até 1 ilustrações", gerar.call_args.args[1])
        self.assertEqual(self.sub.conteudo_md.count("{{ilustracao"), 1)

    def test_descricao_com_chaves_e_barra_nao_quebra_o_marcador(self):
        self.post(resposta_propostas((1, "azul {{x}} | amarelo", "le|genda}}")))
        self.assertIn("{{ilustracao: azul x amarelo | le genda}}", self.sub.conteudo_md)

    def test_cota_esgotada_avisa_e_nao_chama_a_ia(self):
        self.dono.profile.imagens_mes = 0
        self.dono.profile.save(update_fields=["imagens_mes"])
        resp, gerar = self.post(resposta_propostas((1, "a", "A")))
        gerar.assert_not_called()
        self.assertIn("cota de ilustrações deste mês acabou", " ".join(self.mensagens(resp)))
        self.assertEqual(self.sub.conteudo_md, TEXTO_SEM)

    def test_json_invalido_da_ia_nao_quebra(self):
        resp, _gerar = self.post(side_effect=IAError("Resposta da IA não é JSON válido"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("Não consegui propor ilustrações", " ".join(self.mensagens(resp)))
        self.assertEqual(self.sub.conteudo_md, TEXTO_SEM)
        self.assertFalse(Ilustracao.objects.exists())

    def test_resposta_fora_do_formato_nao_quebra(self):
        for lixo in ({"ilustracoes": "nada"}, {"ilustracoes": [None, {"secao": "x"}]}, []):
            resp, _gerar = self.post(lixo)
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(self.sub.conteudo_md, TEXTO_SEM)

    def test_ia_sem_proposta_avisa(self):
        resp, _gerar = self.post(resposta_propostas())
        self.assertIn("não encontrou", " ".join(self.mensagens(resp)))
        self.assertEqual(self.sub.conteudo_md, TEXTO_SEM)

    def test_outro_usuario_recebe_404(self):
        self.client.force_login(self.outro)
        resp, gerar = self.post(resposta_propostas((1, "a", "A")))
        self.assertEqual(resp.status_code, 404)
        gerar.assert_not_called()

    def test_trilha_conceitual_nao_gera(self):
        self.trilha.perfil_visual = "conceitual"
        self.trilha.save(update_fields=["perfil_visual"])
        _resp, gerar = self.post(resposta_propostas((1, "a", "A")))
        gerar.assert_not_called()

    def test_subtopico_que_ja_tem_ilustracao_nao_gera_de_novo(self):
        self.com_marcadores(("já tem", "Uma"))
        _resp, gerar = self.post(resposta_propostas((1, "a", "A")))
        gerar.assert_not_called()

    def test_so_post(self):
        self.assertEqual(self.client.get(self.url()).status_code, 405)


class LeitorTests(Base):
    def html(self):
        return self.client.get(self.url_topico()).content.decode()

    def test_pendente_mostra_lugar_reservado_com_id(self):
        ilu = self.ilustracao("mistura", "Azul + amarelo", "pendente")
        self.com_marcadores(("mistura", "Azul + amarelo"))
        html = self.html()
        self.assertIn("ilustracao-ia--carregando", html)
        self.assertIn(f'data-ilustracao="{chave(ilu.prompt_hash)}"', html)
        self.assertIn("ilustracao-ia__quadro", html)
        self.assertIn(reverse("ilustracoes:estado", args=[self.sub.pk]), html)
        self.assertIn("js/ilustracoes.js", html)
        self.assertIn("css/ilustracoes.css", html)

    def test_pronta_mostra_figura_com_legenda_e_selo(self):
        ilu = self.ilustracao("mistura", "Azul + amarelo", "pronta", com_imagem=True)
        self.com_marcadores(("mistura", "Azul + amarelo"))
        html = self.html()
        self.assertIn(
            f'<figure class="ilustracao-ia" data-ilustracao="{chave(ilu.prompt_hash)}">', html
        )
        self.assertIn(ilu.imagem.url, html)
        self.assertIn("Ilustração gerada por IA", html)
        self.assertNotIn("ilustracao-ia--carregando", html)

    def test_reprovada_some_sem_buraco(self):
        self.ilustracao("mistura", "Azul + amarelo", "reprovada")
        self.com_marcadores(("mistura", "Azul + amarelo"))
        html = self.html()
        self.assertNotIn("ilustracao-ia", html.split('id="md-source"')[1].split("</article>")[0])
        self.assertNotIn("{{ilustracao", html)

    def test_troca_de_estado_nao_fica_presa_no_cache_do_render(self):
        ilu = self.ilustracao("mistura", "Azul + amarelo", "pendente")
        self.com_marcadores(("mistura", "Azul + amarelo"))
        self.assertIn("ilustracao-ia--carregando", self.html())
        webp, _l, _a = para_webp(png_fake())
        ilu.imagem.save("pronta.webp", ContentFile(webp), save=False)
        ilu.status = "pronta"
        ilu.save()
        html = self.html()
        self.assertNotIn("ilustracao-ia--carregando", html)
        self.assertIn(ilu.imagem.url, html)

    def test_botao_aparece_em_trilha_pratica_sem_ilustracao(self):
        html = self.html()
        self.assertIn(reverse("ilustracoes:gerar", args=[self.sub.pk]), html)
        self.assertIn("Gerar ilustrações", html)

    def test_botao_some_em_trilha_conceitual_e_quando_ja_tem(self):
        self.trilha.perfil_visual = "conceitual"
        self.trilha.save(update_fields=["perfil_visual"])
        self.assertNotIn("Gerar ilustrações", self.html())
        self.trilha.perfil_visual = "pratico"
        self.trilha.save(update_fields=["perfil_visual"])
        self.com_marcadores(("mistura", "Azul + amarelo"))
        self.assertNotIn("Gerar ilustrações", self.html())

    @override_settings(GEMINI_API_KEY="")
    def test_feature_desligada_sem_botao_e_sem_marcador(self):
        self.com_marcadores(("mistura", "Azul + amarelo"))
        html = self.html()
        self.assertNotIn("Gerar ilustrações", html)
        self.assertNotIn("{{ilustracao", html)


class JsonSerializavelTests(Base):
    def test_resposta_e_json_puro(self):
        self.ilustracao("mistura", "Azul + amarelo", "pronta", com_imagem=True)
        self.com_marcadores(("mistura", "Azul + amarelo"))
        resp = self.client.get(reverse("ilustracoes:estado", args=[self.sub.pk]))
        self.assertEqual(json.loads(resp.content)["pendentes"], 0)

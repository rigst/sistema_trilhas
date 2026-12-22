"""Cliente do Gemini e montagem do prompt, sem rede (urlopen é o corte)."""

import base64
import io
import json
import urllib.error
from unittest import mock

from django.test import SimpleTestCase, override_settings

from ilustracoes import gemini
from ilustracoes.prompt import (
    MAX_DESCRICAO,
    hash_prompt,
    montar_prompt,
    prompt_com_correcoes,
)

CHAVE = "AIza-chave-de-teste-nao-real-123"


class RespostaFake:
    def __init__(self, dados):
        self._corpo = json.dumps(dados).encode()

    def read(self, _n=-1):
        return self._corpo

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def resposta_com_imagem(conteudo=b"PNGFAKE"):
    return RespostaFake(
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "aqui está"},
                            {
                                "inlineData": {
                                    "mimeType": "image/png",
                                    "data": base64.b64encode(conteudo).decode(),
                                }
                            },
                        ]
                    }
                }
            ],
            "usageMetadata": {"candidatesTokenCount": 1400},
        }
    )


def http_erro(codigo):
    return urllib.error.HTTPError(
        "https://generativelanguage.googleapis.com/x", codigo, "erro", {}, io.BytesIO(b"{}")
    )


@override_settings(GEMINI_API_KEY=CHAVE, AI_MODEL_IMAGEM="gemini-3.1-flash-image")
class ClienteGeminiTests(SimpleTestCase):
    def setUp(self):
        dormir = mock.patch.object(gemini, "_dormir")
        self.dormir = dormir.start()
        self.addCleanup(dormir.stop)

    def _urlopen(self, *efeitos):
        return mock.patch("ilustracoes.gemini.urllib.request.urlopen", side_effect=list(efeitos))

    def test_sucesso_devolve_os_bytes_e_monta_o_pedido_da_api(self):
        with self._urlopen(resposta_com_imagem(b"\x89PNG-ok")) as urlopen:
            dados = gemini.gerar_imagem("uma cartela de cores", aspect="4:5")
        self.assertEqual(dados, b"\x89PNG-ok")
        req = urlopen.call_args.args[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(
            req.full_url,
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-3.1-flash-image:generateContent",
        )
        corpo = json.loads(req.data)
        self.assertEqual(corpo["contents"][0]["parts"][0]["text"], "uma cartela de cores")
        self.assertEqual(corpo["generationConfig"]["responseModalities"], ["IMAGE"])
        self.assertEqual(corpo["generationConfig"]["imageConfig"], {"aspectRatio": "4:5"})
        self.assertIsNotNone(urlopen.call_args.kwargs.get("timeout"))

    def test_chave_vai_no_cabecalho_e_nunca_na_url(self):
        with self._urlopen(resposta_com_imagem()) as urlopen:
            gemini.gerar_imagem("x")
        req = urlopen.call_args.args[0]
        self.assertEqual(req.get_header("X-goog-api-key"), CHAVE)
        self.assertNotIn(CHAVE, req.full_url)
        self.assertNotIn("key=", req.full_url)

    def test_429_repete_e_entrega_na_terceira(self):
        with self._urlopen(http_erro(429), http_erro(503), resposta_com_imagem(b"ok")) as urlopen:
            self.assertEqual(gemini.gerar_imagem("x"), b"ok")
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(self.dormir.call_count, 2)

    def test_timeout_repete(self):
        with self._urlopen(TimeoutError(), resposta_com_imagem(b"ok")) as urlopen:
            self.assertEqual(gemini.gerar_imagem("x"), b"ok")
        self.assertEqual(urlopen.call_count, 2)

    def test_429_tres_vezes_desiste_como_transitorio(self):
        with self._urlopen(http_erro(429), http_erro(429), http_erro(429)) as urlopen:
            with self.assertRaises(gemini.GeminiErro) as ctx:
                gemini.gerar_imagem("x")
        self.assertTrue(ctx.exception.transitorio)
        self.assertEqual(urlopen.call_count, 3)

    def test_400_e_definitivo_e_nao_repete(self):
        with self._urlopen(http_erro(400), resposta_com_imagem()) as urlopen:
            with self.assertRaises(gemini.GeminiErro) as ctx:
                gemini.gerar_imagem("x")
        self.assertFalse(ctx.exception.transitorio)
        self.assertEqual(urlopen.call_count, 1)
        self.dormir.assert_not_called()

    def test_resposta_sem_imagem_e_definitiva(self):
        bloqueio = RespostaFake({"candidates": [{"finishReason": "SAFETY", "content": {}}]})
        with self._urlopen(bloqueio) as urlopen:
            with self.assertRaisesRegex(gemini.GeminiErro, "SAFETY"):
                gemini.gerar_imagem("x")
        self.assertEqual(urlopen.call_count, 1)

    def test_logs_e_erro_nao_carregam_a_chave(self):
        with self._urlopen(http_erro(500), http_erro(500), http_erro(500)):
            with self.assertLogs("ilustracoes.gemini", level="INFO") as logs:
                with self.assertRaises(gemini.GeminiErro) as ctx:
                    gemini.gerar_imagem("x")
        self.assertNotIn(CHAVE, "\n".join(logs.output))
        self.assertNotIn(CHAVE, str(ctx.exception))
        self.assertNotIn("googleapis", str(ctx.exception))

    @override_settings(GEMINI_API_KEY="")
    def test_sem_chave_nem_tenta(self):
        self.assertFalse(gemini.ligado())
        with self._urlopen() as urlopen:
            with self.assertRaises(gemini.GeminiErro):
                gemini.gerar_imagem("x")
        urlopen.assert_not_called()


class PromptTests(SimpleTestCase):
    def test_prompt_traz_estilo_didatico_e_o_pedido(self):
        p = montar_prompt("cartela com azul + amarelo = verde", "Misturas secundárias")
        self.assertIn("cartela com azul + amarelo = verde", p)
        self.assertIn("Misturas secundárias", p)
        for trecho in ("fundo neutro", "luz natural de dia", "de cima", "4:5"):
            self.assertIn(trecho, p)
        self.assertIn("português do Brasil", p)
        self.assertIn("marca d'água", p)
        # O gerador inventa letras em embalagem (visto na validação real).
        self.assertIn("sem marca, rótulo nem letra impressa", p)

    def test_prompt_e_estavel_e_normaliza_espacos(self):
        a = montar_prompt("  azul   +\namarelo ", "")
        b = montar_prompt("azul + amarelo", "")
        self.assertEqual(a, b)
        self.assertEqual(hash_prompt(a), hash_prompt(b))
        self.assertNotIn("Legenda", a)

    def test_descricao_truncada(self):
        p = montar_prompt("a" * 5000)
        self.assertIn("a" * MAX_DESCRICAO, p)
        self.assertNotIn("a" * (MAX_DESCRICAO + 1), p)

    def test_hash_muda_com_o_pedido(self):
        self.assertNotEqual(
            hash_prompt(montar_prompt("azul + amarelo")),
            hash_prompt(montar_prompt("azul + vermelho")),
        )
        self.assertEqual(len(hash_prompt("x")), 64)

    def test_prompt_de_correcao_lista_os_problemas(self):
        base = montar_prompt("cartela")
        p = prompt_com_correcoes(base, ["O verde saiu marrom", "", "Palavra 'amarlo' errada"])
        self.assertTrue(p.startswith(base))
        self.assertIn("- O verde saiu marrom", p)
        self.assertIn("- Palavra 'amarlo' errada", p)
        self.assertEqual(prompt_com_correcoes(base, []), base)

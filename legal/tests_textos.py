"""Os textos legais não mudam no redesenho: nem uma vírgula.

O sha256 do corpo é gravado em cada aceite. Se o arquivo mudar, quem aceitou
deixa de ter prova do que leu; por isso os hashes ficam fixados aqui, e a tela
nova só acrescenta `id` nos títulos das seções (para o índice), sem tocar no texto.
"""

import re

from django.core.management import call_command
from django.test import TestCase

from legal.documentos_io import ler, listar
from legal.models import DocumentoLegal
from legal.templatetags.legal_indice import com_ancoras, indice
from legal.utils import calcular_sha256

HASHES = {
    ("privacidade", "1.0"): "96cfbd1876f8c5f174e25af4729c5cd14ade557cb9bc0d2304444b10886864cf",
    ("privacidade", "1.1"): "f554a129a102cd6323c0b93a61b7709ff7982034e804cafc0d9137f5a1055878",
    ("privacidade", "1.2"): "978c6eaf5bc6d22faade0fc1c910768866c6a416471011d9ae8f21f5d8371f63",
    ("termos", "1.0"): "9da3f90308e833c31bca275db1eede65a06b37752b4839bf666c6c70eb6621c1",
}


class HashDosTextosTests(TestCase):
    def test_hash_de_cada_versao_nao_mudou(self):
        encontrados = {}
        for tipo, versao, arquivo in listar():
            _meta, corpo = ler(arquivo)
            encontrados[(tipo, versao)] = calcular_sha256(corpo)
        self.assertEqual(encontrados, HASHES)

    def test_pagina_mostra_o_texto_gravado_sem_alteracao(self):
        call_command("importar_documentos_legais", "--publicar", verbosity=0)
        for rota, tipo in (("/termos/", "termos"), ("/privacidade/", "privacidade")):
            doc = DocumentoLegal.objects.vigente(tipo)
            self.assertEqual(doc.sha256, HASHES[(tipo, doc.versao)])
            html = self.client.get(rota).content.decode()
            sem_ids = re.sub(r' id="secao-\d+"', "", html)
            self.assertIn(doc.corpo_html, sem_ids)


class IndiceTests(TestCase):
    def test_ancoras_so_acrescentam_id(self):
        corpo = "<h2>Um</h2><p>texto, com vírgula.</p><h2 class='x'>Dois</h2>"
        saida = com_ancoras(corpo)
        self.assertEqual(re.sub(r' id="secao-\d+"', "", saida), corpo)
        self.assertEqual(indice(corpo), [("secao-1", "Um"), ("secao-2", "Dois")])
        self.assertIn('id="secao-2"', saida)

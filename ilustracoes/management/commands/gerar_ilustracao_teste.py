"""Gera, audita e salva uma ilustração avulsa (sem subtópico).

Serve para validar a integração com as chaves reais antes de ligar a feature
no conteúdo. Mesmo caminho da task (cache por hash incluído): rodar duas vezes
a mesma descrição não paga a segunda.

    python manage.py gerar_ilustracao_teste "cartela de misturas..." \\
        --legenda "Primárias e secundárias" --copiar-para /tmp/amostras
"""

import shutil
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ilustracoes import auditoria, gemini, geracao
from ilustracoes.models import Ilustracao
from ilustracoes.prompt import hash_prompt, montar_prompt, normalizar


class Command(BaseCommand):
    help = "Gera, audita e salva uma ilustração avulsa, para validar as chaves reais"

    def add_arguments(self, parser):
        parser.add_argument("descricao", help="o que a imagem deve mostrar (português)")
        parser.add_argument("--legenda", default="", help="legenda exibida embaixo")
        parser.add_argument("--copiar-para", help="pasta para onde copiar o WEBP gerado")
        parser.add_argument(
            "--refazer", action="store_true", help="descarta o que houver no cache e gera de novo"
        )

    def handle(self, *args, **options):
        if not gemini.ligado():
            raise CommandError("GEMINI_API_KEY não configurada: ilustrações desligadas.")
        descricao = normalizar(options["descricao"], 600)
        legenda = normalizar(options["legenda"], 200)
        prompt = montar_prompt(descricao, legenda)
        chave = hash_prompt(prompt)
        if options["refazer"]:
            for antiga in Ilustracao.objects.filter(prompt_hash=chave):
                antiga.imagem.delete(save=False)
                antiga.delete()
        ilu, criada = Ilustracao.objects.get_or_create(
            prompt_hash=chave,
            defaults={"descricao": descricao, "legenda": legenda, "prompt_final": prompt},
        )
        if not criada and ilu.status != Ilustracao.Status.PENDENTE:
            self.stdout.write(f"Do cache (status {ilu.status}); use --refazer para gerar de novo.")
        else:
            try:
                geracao.executar(ilu.pk)
            except (gemini.GeminiErro, auditoria.AuditoriaIndisponivel) as exc:
                self.stdout.write(self.style.WARNING(f"Falhou, vale repetir: {exc}"))
            ilu.refresh_from_db()
        self._relatorio(ilu, options.get("copiar_para"))

    def _relatorio(self, ilu, copiar_para):
        self.stdout.write(f"Veredito: {ilu.status}")
        if ilu.motivo_reprovacao:
            self.stdout.write(f"Problemas apontados:\n{ilu.motivo_reprovacao}")
        if ilu.erro:
            self.stdout.write(f"Erro: {ilu.erro}")
        self.stdout.write(
            f"Gerações: {ilu.tentativas}  Custo estimado: US$ {ilu.custo_estimado_usd}"
        )
        if not ilu.imagem:
            return
        caminho = Path(ilu.imagem.path)
        self.stdout.write(f"Arquivo: {caminho} ({ilu.largura}x{ilu.altura})")
        if copiar_para:
            destino = Path(copiar_para)
            destino.mkdir(parents=True, exist_ok=True)
            copia = shutil.copy2(caminho, destino / caminho.name)
            self.stdout.write(f"Cópia: {copia}")

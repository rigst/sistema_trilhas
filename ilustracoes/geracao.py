"""Ciclo de vida de uma ilustração: pedido, geração, auditoria e gravação.

    registrar()  marcadores do texto viram pedidos PENDENTES (consome a cota;
                 o que já existe no cache por hash não consome nada)
    executar()   reivindica o pedido, gera, audita e grava; é o corpo da task

Regras de custo: uma reprovação dá direito a UMA regeração (com os problemas
apontados no prompt); a segunda reprovação encerra. Se a auditoria cair, a
imagem já paga fica guardada e a próxima rodada só audita de novo.
"""

from __future__ import annotations

import io
import logging
import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from PIL import Image

from . import auditoria, gemini, marcador
from .models import Ilustracao
from .prompt import ASPECTO, hash_prompt, montar_prompt, prompt_com_correcoes

logger = logging.getLogger(__name__)

LARGURA = 1080
QUALIDADE_WEBP = 82
# Teto de gerações pagas por pedido, somando retries da task: a regra é 2
# (original + 1 regeração), a folga cobre falhas depois do pagamento.
MAX_GERACOES = 4
# Pedido em "gerando" há mais que isto é de worker que morreu: pode ser
# reivindicado de novo (o soft_time_limit da task é bem menor).
TRAVA_GERANDO = timedelta(minutes=15)


def custo_por_imagem():
    return Decimal(str(getattr(settings, "CUSTO_IMAGEM_USD", "0.07")))


def para_webp(dados: bytes):
    """(bytes WEBP, largura, altura), redimensionado para LARGURA de largura."""
    with Image.open(io.BytesIO(dados)) as img:
        img = img.convert("RGB")
        altura = round(img.height * LARGURA / img.width)
        img = img.resize((LARGURA, altura), Image.Resampling.LANCZOS)
        saida = io.BytesIO()
        img.save(saida, "WEBP", quality=QUALIDADE_WEBP, method=6)
    return saida.getvalue(), LARGURA, altura


# -- pedido -----------------------------------------------------------------


def _deve_rodar(ilu):
    """PENDENTE, ou ERRO com imagem paga esperando só a auditoria."""
    return ilu.status == Ilustracao.Status.PENDENTE or (
        ilu.status == Ilustracao.Status.ERRO and ilu.aguardando_auditoria
    )


def registrar(texto, subtopico=None, profile=None):
    """Cria os pedidos dos marcadores do texto; devolve os pks a disparar.

    Hash já conhecido não cria nem cobra nada (é o cache). Pedido novo só
    nasce se o balde de imagens do perfil tiver saldo; sem saldo o marcador
    fica sem registro e some na leitura, sem erro.
    """
    if not gemini.ligado():
        return []
    pks = []
    for indice, (descricao, legenda) in enumerate(marcador.extrair(texto)):
        prompt = montar_prompt(descricao, legenda)
        chave = hash_prompt(prompt)
        existente = Ilustracao.objects.filter(prompt_hash=chave).first()
        if existente is not None:
            if _deve_rodar(existente):
                pks.append(existente.pk)
            continue
        if profile is None or not profile.consumir_imagem():
            continue
        try:
            with transaction.atomic():
                ilu = Ilustracao.objects.create(
                    subtopico=subtopico,
                    indice=indice,
                    descricao=descricao,
                    legenda=legenda,
                    prompt_final=prompt,
                    prompt_hash=chave,
                )
        except IntegrityError:
            # Outra task registrou o mesmo hash entre o filter e o create.
            profile.devolver_imagem()
            continue
        pks.append(ilu.pk)
    return pks


# -- geração ----------------------------------------------------------------


def reivindicar(pk):
    """Passa o pedido para GERANDO se ninguém estiver nele; None se ocupado,
    pronto, reprovado ou inexistente. É o que torna a task idempotente."""
    agora = timezone.now()
    livre = Q(status__in=[Ilustracao.Status.PENDENTE, Ilustracao.Status.ERRO]) | Q(
        status=Ilustracao.Status.GERANDO, atualizada_em__lt=agora - TRAVA_GERANDO
    )
    if not Ilustracao.objects.filter(livre, pk=pk).update(
        status=Ilustracao.Status.GERANDO, atualizada_em=agora
    ):
        return None
    return Ilustracao.objects.get(pk=pk)


def _gravar(ilu, **campos):
    for campo, valor in campos.items():
        setattr(ilu, campo, valor)
    ilu.save(update_fields=[*campos, "atualizada_em"])


def _gerar_candidata(ilu, profile):
    """Paga uma geração e guarda a imagem (ainda sem veredito)."""
    if ilu.tentativas >= MAX_GERACOES:
        raise gemini.GeminiErro("limite de gerações deste pedido atingido")
    prompt = ilu.prompt_final
    if ilu.motivo_reprovacao:
        prompt = prompt_com_correcoes(prompt, ilu.motivo_reprovacao.splitlines())
    png = gemini.gerar_imagem(prompt, ASPECTO)
    custo = custo_por_imagem()
    if profile is not None:
        profile.registrar_uso(0, 0, custo)
    webp, _largura, _altura = para_webp(png)
    if ilu.imagem:
        ilu.imagem.delete(save=False)
    ilu.imagem.save(f"{ilu.prompt_hash[:16]}-{uuid.uuid4().hex[:8]}.webp", ContentFile(webp), False)
    _gravar(
        ilu,
        imagem=ilu.imagem,
        largura=ilu.largura,
        altura=ilu.altura,
        tentativas=ilu.tentativas + 1,
        custo_estimado_usd=ilu.custo_estimado_usd + custo,
        aguardando_auditoria=True,
    )
    return webp


def processar(ilu, profile=None):
    """Gera e audita até aprovar ou reprovar duas vezes. Devolve o status final.

    GeminiErro e AuditoriaIndisponivel sobem para quem chamou (executar).
    """
    candidata = None
    if ilu.aguardando_auditoria and ilu.imagem:
        with ilu.imagem.open("rb") as fh:
            candidata = fh.read()
    while True:
        if candidata is None:
            candidata = _gerar_candidata(ilu, profile)
        aprovada, problemas = auditoria.auditar(
            ilu.descricao, ilu.legenda, candidata, "image/webp", profile
        )
        if aprovada:
            _gravar(ilu, status=Ilustracao.Status.PRONTA, aguardando_auditoria=False, erro="")
            return ilu.status
        motivo = "\n".join(problemas) or "reprovada sem motivo informado"
        if ilu.motivo_reprovacao:
            # A imagem reprovada fica no arquivo para a revisão no admin; a
            # leitura só mostra PRONTA.
            _gravar(
                ilu,
                status=Ilustracao.Status.REPROVADA,
                motivo_reprovacao=f"{ilu.motivo_reprovacao}\n{motivo}",
                aguardando_auditoria=False,
                erro="",
            )
            return ilu.status
        _gravar(ilu, motivo_reprovacao=motivo, aguardando_auditoria=False)
        candidata = None


def vale_repetir(exc):
    """Auditoria fora do ar e falha transitória do Gemini voltam mais tarde."""
    if isinstance(exc, auditoria.AuditoriaIndisponivel):
        return True
    return isinstance(exc, gemini.GeminiErro) and exc.transitorio


def _profile_de(ilu):
    sub = ilu.subtopico
    if sub is None:
        return None
    return getattr(sub.nivel.trilha.user, "profile", None)


def executar(pk, profile=None):
    """Corpo da task: reivindica, processa e grava o erro, se houver.

    Devolve o status final (ou None se o pedido não estava livre). Erro que
    vale repetir é relançado depois de gravado, para o retry da task.
    """
    ilu = reivindicar(pk)
    if ilu is None:
        return None
    if profile is None:
        profile = _profile_de(ilu)
    try:
        return processar(ilu, profile)
    except Exception as exc:
        logger.warning("ilustração %s falhou", pk, exc_info=True)
        _gravar(ilu, status=Ilustracao.Status.ERRO, erro=str(exc)[:2000])
        if vale_repetir(exc):
            raise
        return ilu.status

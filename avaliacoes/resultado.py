"""Números do resultado da avaliação (23, 24) que a tela mostra no título.

O reprovado vê quantas questões faltaram, não a nota: "Faltou uma questão"
só quando falta exatamente uma, "Faltaram N questões" nos outros casos. A
conta segue a da correção (ai.services.corrigir_avaliacao): média ponderada
das notas 0 a 10 das questões respondidas, contra a nota mínima da trilha.
"""

from dataclasses import dataclass

NOTA_MINIMA_PADRAO = 7.0


@dataclass(frozen=True)
class Parcela:
    """Uma questão respondida: a nota que tirou (0 a 10) e o peso."""

    nota: float
    peso: float = 1.0


def nota_minima(trilha) -> float:
    return trilha.nota_minima_aprovacao or NOTA_MINIMA_PADRAO


def faltam(parcelas: list[Parcela], minimo: float) -> int:
    """Quantas questões, viradas para certas, levam a média ao mínimo.

    Vira primeiro as que mais pesam, então o número é o menor possível.
    Zero quando já chegou ao mínimo.
    """
    soma_pesos = sum(p.peso for p in parcelas)
    if not soma_pesos:
        return 0
    nota = sum(p.nota * p.peso for p in parcelas) / soma_pesos
    falta = minimo - nota
    if falta <= 1e-9:
        return 0
    ganhos = sorted(
        ((10 - p.nota) * p.peso / soma_pesos for p in parcelas if p.nota < 10), reverse=True
    )
    viradas = 0
    for ganho in ganhos:
        falta -= ganho
        viradas += 1
        if falta <= 1e-9:
            break
    return viradas


def parcelas_da(avaliacao) -> list[Parcela]:
    parcelas = []
    for q in avaliacao.questoes.all():
        resposta = getattr(q, "resposta", None)
        if resposta is None or resposta.nota is None:
            continue
        parcelas.append(Parcela(resposta.nota, q.peso or 1.0))
    return parcelas


def titulo_do_reprovado(n: int) -> str:
    if n == 1:
        return "Faltou uma questão"
    return f"Faltaram {n} questões"

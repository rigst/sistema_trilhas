"""A trilha na montanha, em SVG: o caminho desenhado por cima da cena.

Porte de `assets/trilha.py` do kit de redesenho. A cena (foto do relevo) não
entra aqui: ela vem de um `<picture>` em WebP montado pelo template tag
(`templatetags/montanha.py`), e este módulo só gera o SVG que vai por cima,
com o mesmo `viewBox` e o mesmo `preserveAspectRatio` da foto.

- `posicao()` diz onde a pessoa está, de 0 a 1.
- `mapa()` desenha a trilha inteira; `trecho()`, o nível aberto.
- Cheio amarelo é o que já andou, pontilhado é o que falta, traço cruzado é
  fim de nível (ou de tópico), losango é você.

Todo texto que entra no SVG passa por `html.escape`: o título dos níveis vem
da IA.
"""

import bisect
import html
import json
import math
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

LUZ, CLARO, NOITE = "#ffd678", "#fffaf0", "#0c2530"
# Pedaço da rota que as cenas "trecho" mostram: serve para qualquer nível.
TRECHO_A, TRECHO_B = 2 / 6, 3 / 6
LARGURA_D, ALTURA_D = 1192, 620
LARGURA_M, ALTURA_M = 390, 460
ALTURA_TRECHO_D, ALTURA_TRECHO_M = 420, 300
# Largura estimada de um caractere do rótulo (Mona Sans 500, 17px).
LARGURA_LETRA = 9.6
_ROTA_JSON = Path(__file__).with_name("montanha_rota.json")

Ponto = tuple[float, float]


def posicao(niveis: int, aprovados: int, lidos: int = 0, topicos: int = 0) -> float:
    """Onde a pessoa está na trilha, de 0 a 1.

    Cada nível ocupa um pedaço igual. Dentro do nível aberto a conta é
    lidos ÷ (tópicos + 1): o último passo do nível é a avaliação, então ler
    tudo deixa a pessoa a um passo do fim do trecho, nunca nele.
    """
    if niveis <= 0:
        return 0.0
    aprovados = max(0, min(aprovados, niveis))
    if aprovados >= niveis:
        return 1.0
    topicos = max(0, topicos)
    lidos = max(0, min(lidos, topicos))
    passo = lidos / (topicos + 1) if topicos else 0.0
    return (aprovados + passo) / niveis


class Rota:
    """Polilinha parametrizada pelo comprimento: `at(0)` é o início, `at(1)` o fim."""

    def __init__(self, pontos: list[list[float]]):
        self.pontos: list[Ponto] = [(p[0], p[1]) for p in pontos]
        acumulado = [0.0]
        for (x0, y0), (x1, y1) in zip(self.pontos, self.pontos[1:], strict=False):
            acumulado.append(acumulado[-1] + math.hypot(x1 - x0, y1 - y0))
        total = acumulado[-1] or 1.0
        self.marcos = [v / total for v in acumulado]

    def at(self, t: float) -> Ponto:
        i = min(max(bisect.bisect_right(self.marcos, t), 1), len(self.marcos) - 1)
        a, b = self.marcos[i - 1], self.marcos[i]
        k = min(1.0, max(0.0, (t - a) / ((b - a) or 1)))
        (x0, y0), (x1, y1) = self.pontos[i - 1], self.pontos[i]
        return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k

    def corte(self, a: float, b: float) -> list[Ponto]:
        meio = [p for p, m in zip(self.pontos, self.marcos, strict=True) if a < m < b]
        return [self.at(a), *meio, self.at(b)]

    def normal(self, t: float) -> Ponto:
        (x0, y0), (x1, y1) = self.at(max(0.0, t - 0.02)), self.at(min(1.0, t + 0.02))
        m = math.hypot(x1 - x0, y1 - y0) or 1.0
        return -(y1 - y0) / m, (x1 - x0) / m


@cache
def rotas() -> dict[str, Rota]:
    """d: trilha no desktop, m: no celular; trecho e mt: o nível."""
    dados = json.loads(_ROTA_JSON.read_text(encoding="utf-8"))
    return {chave: Rota(pontos) for chave, pontos in dados.items()}


def _d(pontos: list[Ponto]) -> str:
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pontos)


def _marco(rota: Rota, t: float, andou: bool, raio: float = 7) -> str:
    x, y = rota.at(t)
    a, b = rota.normal(t)
    cor = LUZ if andou else CLARO
    return (
        f'<path d="M{x - a * raio:.1f} {y - b * raio:.1f}L{x + a * raio:.1f} {y + b * raio:.1f}" '
        f'stroke="{cor}" stroke-width="2.5"/>'
    )


def losango(x: float, y: float) -> str:
    return (
        f'<path class="voce" d="M{x:.1f} {y - 9:.1f}L{x + 9:.1f} {y:.1f}L{x:.1f} {y + 9:.1f}'
        f'L{x - 9:.1f} {y:.1f}Z" fill="#fff" stroke="{NOITE}" stroke-width="3"/>'
    )


def pontilhado(d: str) -> str:
    return (
        f'<path d="{d}" fill="none" stroke="{CLARO}" stroke-width="2.5" '
        f'stroke-dasharray="2 7" stroke-linecap="round"/>'
    )


@dataclass
class Traco:
    """O que um trilho desenha: rota, até onde andou, marcos e o recorte [a, b]."""

    rota: Rota
    pos: float
    marcos: list[float]
    largura: float = 3.5
    a: float = 0.0
    b: float = 1.0


def trilho(t: Traco) -> str:
    """Pontilhado do que falta, amarelo do que andou e os marcos de fim de etapa."""
    s = ""
    if t.pos < t.b:
        falta = _d(t.rota.corte(t.pos, t.b))
        s += (
            f'<path d="{falta}" fill="none" stroke="{NOITE}" stroke-opacity=".6" '
            f'stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>'
        ) + pontilhado(falta)
    if t.pos > t.a:
        andou = _d(t.rota.corte(t.a, t.pos))
        # pathLength=1 deixa o montanha.js animar o avanço sem medir o caminho.
        s += (
            f'<path class="andou" d="{andou}" pathLength="1" fill="none" stroke="{LUZ}" '
            f'stroke-width="{t.largura}" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    return s + "".join(_marco(t.rota, m, m <= t.pos + 1e-6) for m in t.marcos)


def curto(texto: str, limite: int = 26) -> str:
    return texto if len(texto) <= limite else texto[: limite - 1].rstrip() + "…"


def _texto(x: float, y: float, conteudo: str, ancora: str, classe: str) -> str:
    return (
        f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{ancora}" class="{classe}">'
        f"{html.escape(conteudo)}</text>"
    )


Caixa = tuple[float, float, float, float]
# Lugares tentados para o rótulo, em ordem: direita, abaixo, acima, e o mesmo à esquerda.
_LUGARES = ((20, 6, 0), (20, 28, 0), (20, -16, 0), (-20, 6, 1), (-20, 28, 1), (-20, -16, 1))


@dataclass
class Rotulos:
    """Põe cada rótulo no primeiro lugar livre. Sem lugar, o rótulo não entra.

    `caixas` guarda o retângulo de cada rótulo posto, para o teste conferir
    que nenhum encosta no outro.
    """

    largura: float
    altura: float
    rota: Rota
    a: float = 0.0
    b: float = 1.0
    caixas: list[Caixa] = field(default_factory=list)
    svg: str = ""

    def __post_init__(self):
        self._via = [self.rota.at(self.a + (self.b - self.a) * k / 60) for k in range(61)]

    def _livre(self, q: Caixa) -> bool:
        if q[0] < 8 or q[2] > self.largura - 8 or q[1] < 8 or q[3] > self.altura - 8:
            return False
        return not any(
            q[0] < e[2] + 8 and q[2] + 8 > e[0] and q[1] < e[3] + 4 and q[3] + 4 > e[1]
            for e in self.caixas
        )

    def _cruza(self, q: Caixa) -> int:
        """Quantos pontos do caminho o rótulo cobriria."""
        return sum(q[0] - 4 < x < q[2] + 4 and q[1] - 4 < y < q[3] + 4 for x, y in self._via)

    def por(self, ponto: Ponto, texto: str, classe: str = "nm", obriga: bool = False) -> bool:
        x, y = ponto
        texto = curto(texto)
        w = len(texto) * LARGURA_LETRA
        opcoes = []
        for ordem, (dx, dy, fim) in enumerate(_LUGARES):
            x0 = x + dx - (w if fim else 0)
            q = (x0, y + dy - 17, x0 + w, y + dy + 6)
            if self._livre(q):
                opcoes.append((self._cruza(q), ordem, q, dx, dy, fim))
        if not opcoes:
            return False
        cruza, _, q, dx, dy, fim = min(opcoes)
        if cruza and not obriga:
            return False
        self.caixas.append(q)
        self.svg += _texto(x + dx, y + dy, texto, "end" if fim else "start", classe)
        return True


def rotulos_do_mapa(niveis: list[str], pos: float, aqui: str) -> Rotulos:
    """Rótulos da trilha inteira: o cume, você e o próximo nível, se couber."""
    n = len(niveis)
    rota = rotas()["d"]
    r = Rotulos(LARGURA_D, 596, rota)
    proximo = int(pos * n + 1e-6) + 1
    if pos < 1:
        r.por(rota.at(1), niveis[-1], obriga=True)
        r.por(rota.at(pos), aqui, "nm now", obriga=True)
    if proximo < n:
        r.por(rota.at(proximo / n), niveis[proximo - 1])
    return r


def vencidos(n: int, pos: float) -> int:
    return int(pos * n + 1e-6)


def mapa(niveis: list[str], pos: float, celular: bool = False, aqui: str = "Você está aqui") -> str:
    """Conteúdo do SVG da trilha inteira. No celular não há rótulo."""
    n = len(niveis)
    if not n:
        return ""
    rota = rotas()["m" if celular else "d"]
    marcos = [i / n for i in range(1, n + 1)]
    s = trilho(Traco(rota, pos, marcos, 3 if celular else 3.5))
    if not celular:
        s += rotulos_do_mapa(niveis, pos, aqui).svg
    return s + losango(*rota.at(pos))


@dataclass
class Trecho:
    """O nível aberto: quantos tópicos, quantos lidos e os nomes que viram rótulo."""

    topicos: int
    lidos: int
    atual: str = ""
    seguinte: str = ""
    aprovado: bool = False

    @property
    def passos(self) -> int:
        return self.topicos + 1  # o último passo é a avaliação

    @property
    def pos(self) -> float:
        if self.aprovado:
            return TRECHO_B
        lidos = max(0, min(self.lidos, self.topicos))
        return TRECHO_A + (TRECHO_B - TRECHO_A) * lidos / self.passos

    def marcos(self) -> list[float]:
        return [TRECHO_A + (TRECHO_B - TRECHO_A) * k / self.passos for k in range(self.passos + 1)]


def rotulos_do_trecho(t: Trecho, rota: Rota) -> Rotulos:
    """Rótulos do nível: onde você está, a avaliação e o tópico seguinte, se couber."""
    r = Rotulos(LARGURA_D, ALTURA_TRECHO_D, rota, TRECHO_A, TRECHO_B)
    falta_ler = t.lidos < t.topicos
    r.por(rota.at(t.pos), t.atual if falta_ler else "Avaliação", "nm now", obriga=True)
    if falta_ler:
        r.por(rota.at(TRECHO_B), "Avaliação")
        depois = t.lidos + 2
        if t.seguinte and depois < t.passos:
            r.por(rota.at(t.marcos()[depois]), t.seguinte)
    return r


def trecho(t: Trecho, celular: bool = False) -> str:
    """Conteúdo do SVG do nível. A mesma cena serve para qualquer nível."""
    rota = rotas()["mt" if celular else "trecho"]
    s = trilho(Traco(rota, t.pos, t.marcos(), 4 if celular else 4.5, TRECHO_A, TRECHO_B))
    if not celular and not t.aprovado:
        s += rotulos_do_trecho(t, rota).svg
    return s + losango(*rota.at(t.pos))


def espera(pos: float, celular: bool = False, chave: str = "espera") -> str:
    """A rota sendo traçada: o pontilhado cresce do início até `pos` (montanha.css).

    A máscara é que cresce; o pontilhado fica parado embaixo dela. Sem
    movimento (prefers-reduced-motion) a máscara já nasce inteira.
    """
    rota = rotas()["m" if celular else "d"]
    d = _d(rota.corte(0, pos))
    ident = f"{chave}-{'m' if celular else 'd'}"
    return (
        f'<mask id="{ident}"><path class="cresce" d="{d}" pathLength="1" fill="none" '
        f'stroke="#fff" stroke-width="14" stroke-linecap="round"/></mask>'
        f'<g mask="url(#{ident})">{pontilhado(d)}</g>' + losango(*rota.at(pos))
    )


def mini(niveis: int, pos: float) -> str:
    """A barra da lista de trilhas: um segmento por nível, cheio até onde andou."""
    largura, vao = 300, 6
    n = max(niveis, 1)
    seg = (largura - vao * (n - 1)) / n
    s = ""
    for i in range(n):
        x = i * (seg + vao)
        cheio = max(0.0, min(1.0, pos * n - i))
        s += f'<rect class="falta" x="{x:.1f}" y="5" width="{seg:.1f}" height="4"/>'
        if cheio:
            s += f'<rect class="andou" x="{x:.1f}" y="5" width="{seg * cheio:.1f}" height="4"/>'
    return (
        f'<svg class="mini" viewBox="0 0 {largura} 14" width="{largura}" height="14" '
        f'aria-hidden="true">{s}</svg>'
    )

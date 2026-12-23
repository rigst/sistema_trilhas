"""A cena da montanha nos templates: foto em `<picture>` e a trilha em SVG por cima.

A foto vem em WebP e o navegador baixa só a do tamanho da tela: `<source>`
com media query para o celular e `srcset` de 1x/2x (desktop) ou 2x/3x
(celular). O SVG por cima usa o mesmo `viewBox` e `preserveAspectRatio` que a
foto tinha no kit; quem faz a foto cair no mesmo lugar é o `montanha.css`,
com as medidas de cada quadro (classe `q-<quadro>`). O teste
`tests_montanha.py` confere que as medidas do CSS são as daqui.
"""

import html
from dataclasses import dataclass

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.utils.safestring import SafeString, mark_safe

from trilhas import montanha
from trilhas.models import Nivel

register = template.Library()

Caixa = tuple[float, float, float, float]


@dataclass(frozen=True)
class Quadro:
    """O recorte da cena: viewBox no desktop (d) e no celular (m)."""

    d: Caixa
    m: Caixa | None
    alinha_d: str = "xMidYMid"
    tamanhos: str = "(max-width: 760px) 100vw, calc(100vw - 248px)"


# Nomes usados como quadro e como família de foto.
VAZIO, TRECHO, NOITE = "vazio", "trecho", "noite"

QUADROS = {
    "cheio": Quadro((0, 0, 1192, 620), (0, 0, 390, 460)),
    "painel": Quadro((0, 118, 1192, 480), (0, 50, 390, 300)),
    "placa": Quadro((0, 40, 1192, 540), (0, 40, 390, 340)),
    VAZIO: Quadro((0, 0, 1192, 620), (0, 30, 390, 340), "xMaxYMid"),
    "lado": Quadro((746, 60, 320, 560), None, tamanhos="320px"),
    "entrada": Quadro((470, 0, 640, 620), (0, -60, 390, 320), tamanhos="calc(100vw - 520px)"),
    TRECHO: Quadro((0, 0, 1192, 420), (0, 0, 390, 300)),
}

# Família da foto -> (desktop, celular). O "trecho" serve para qualquer nível.
FAMILIAS = {
    "d": ("d", "m"),
    "alba": ("alba", "m-alba"),
    NOITE: (NOITE, "m-noite"),
    TRECHO: (TRECHO, "m-trecho"),
}
ALTURA_FOTO = {"d": 620, "alba": 620, NOITE: 620, TRECHO: 420}


def _src(nome: str, largura: int) -> str:
    return static(f"img/cena/{nome}-{largura}.webp")


def _picture(familia: str, quadro: Quadro, preguica: bool) -> str:
    d, m = FAMILIAS[familia]
    fonte = ""
    if quadro.m is not None:
        fonte = (
            f'<source media="(max-width: 760px)" type="image/webp" '
            f'srcset="{_src(m, 780)} 780w, {_src(m, 1170)} 1170w" sizes="100vw">'
        )
    carga = ' loading="lazy"' if preguica else ""
    return (
        f'<picture class="cena-foto">{fonte}'
        f'<img src="{_src(d, 1192)}" srcset="{_src(d, 1192)} 1192w, {_src(d, 2384)} 2384w" '
        f'sizes="{quadro.tamanhos}" width="1192" height="{ALTURA_FOTO[familia]}" alt="" '
        f'decoding="async"{carga}></picture>'
    )


def _svg(caixa: Caixa, alinha: str, classe: str, conteudo: str, rotulo: str) -> str:
    vb = " ".join(f"{v:g}" for v in caixa)
    aria = f'role="img" aria-label="{html.escape(rotulo)}"' if rotulo else 'aria-hidden="true"'
    return (
        f'<svg class="map {classe}" viewBox="{vb}" preserveAspectRatio="{alinha} slice" '
        f"{aria}>{conteudo}</svg>"
    )


@dataclass
class Cena:
    """Tudo o que uma cena precisa: foto, recorte, os dois SVGs e o rótulo."""

    familia: str
    quadro: str
    svg_d: str = ""
    svg_m: str = ""
    rotulo: str = ""
    classes: str = ""
    dados: str = ""

    def render(self) -> SafeString:
        q = QUADROS[self.quadro]
        partes = [_picture(self.familia, q, preguica=q.m is None)]
        partes.append(_svg(q.d, q.alinha_d, "d", self.svg_d, self.rotulo))
        if q.m is not None:
            partes.append(_svg(q.m, "xMidYMid", "m", self.svg_m, self.rotulo))
        classes = f"cena q-{self.quadro} {self.classes}".strip()
        return mark_safe(f'<div class="{classes}"{self.dados}>{"".join(partes)}</div>')


def dados_da_trilha(trilha) -> tuple[list[str], float]:
    """Títulos dos níveis e a posição da pessoa, a partir do que o app guarda."""
    niveis = list(trilha.niveis.all())
    aprovados = sum(1 for n in niveis if n.status == Nivel.Status.APROVADO)
    atual = next((n for n in niveis if n.status != Nivel.Status.APROVADO), None)
    lidos = topicos = 0
    if atual is not None and atual.status != Nivel.Status.BLOQUEADO:
        lidos, topicos = atual.subtopicos_lidos, atual.total_subtopicos
    pos = montanha.posicao(len(niveis), aprovados, lidos, topicos)
    return [n.titulo for n in niveis], pos


def _rotulo_trilha(n: int, pos: float) -> str:
    return f"Trilha na montanha, {montanha.vencidos(n, pos)} de {n} níveis vencidos"


def _animavel(chave: str, pos: float, inicio: float = 0.0) -> str:
    return f' data-montanha="{chave}" data-pos="{pos:.4f}" data-inicio="{inicio:.4f}"'


@register.simple_tag
def cena_trilha(trilha, quadro="cheio", familia="d"):
    """A trilha inteira. No cume (pos 1) o mapa já sai sem rótulo nenhum."""
    titulos, pos = dados_da_trilha(trilha)
    return Cena(
        familia,
        quadro,
        montanha.mapa(titulos, pos),
        montanha.mapa(titulos, pos, celular=True),
        _rotulo_trilha(len(titulos), pos),
        dados=_animavel(f"trilha-{trilha.pk}", pos),
    ).render()


@register.simple_tag
def cena_resultado(avaliacao):
    """A trilha vista do resultado: no fim do nível (aprovado) ou a um passo dele."""
    nivel = avaliacao.nivel
    niveis = list(nivel.trilha.niveis.all())
    titulos = [n.titulo for n in niveis]
    indice = next((i for i, n in enumerate(niveis) if n.pk == nivel.pk), 0)
    if avaliacao.aprovado:
        pos, familia, aqui = (indice + 1) / len(niveis), "alba", f"Nível {indice + 1}"
    else:
        topicos = nivel.total_subtopicos
        pos = montanha.posicao(len(niveis), indice, topicos, topicos)
        familia, aqui = "d", "Você está aqui"
    return Cena(
        familia,
        "placa",
        montanha.mapa(titulos, pos, aqui=aqui),
        montanha.mapa(titulos, pos, celular=True),
        _rotulo_trilha(len(titulos), pos),
    ).render()


def trecho_do_nivel(nivel) -> montanha.Trecho:
    subs = list(nivel.subtopicos.all())
    nao_lidos = [s.titulo for s in subs if not s.lido]
    return montanha.Trecho(
        topicos=len(subs),
        lidos=len(subs) - len(nao_lidos),
        atual=nao_lidos[0] if nao_lidos else "",
        seguinte=nao_lidos[1] if len(nao_lidos) > 1 else "",
        aprovado=nivel.status == Nivel.Status.APROVADO,
    )


@register.simple_tag
def cena_nivel(nivel):
    t = trecho_do_nivel(nivel)
    rotulo = f"Trecho do nível, {t.lidos} de {t.topicos} tópicos lidos"
    return Cena(
        TRECHO,
        TRECHO,
        montanha.trecho(t),
        montanha.trecho(t, celular=True),
        rotulo,
        dados=_animavel(f"nivel-{nivel.pk}", t.pos, montanha.TRECHO_A),
    ).render()


@register.simple_tag
def cena_vazia(quadro=VAZIO, familia=NOITE, classes=""):
    """A montanha apagada: sem trilha, desativada ou algo que falhou."""
    return Cena(familia, quadro, classes=classes).render()


@register.simple_tag
def cena_espera(pos=0.55, chave="espera"):
    """A IA trabalhando: o pontilhado cresce em 4 s e recomeça."""
    return Cena(
        NOITE,
        VAZIO,
        montanha.espera(float(pos), chave=chave),
        montanha.espera(float(pos), celular=True, chave=chave),
        classes="espera",
    ).render()


@register.simple_tag
def mini_trilha(trilha):
    titulos, pos = dados_da_trilha(trilha)
    return mark_safe(montanha.mini(len(titulos), pos))


def arquivo_da_cena(nome: str) -> str:
    """Caminho file:// da foto, para o WeasyPrint ler do disco (e não pedir
    por HTTP ao próprio servidor, que pode estar com o único worker ocupado)."""
    caminho = finders.find(f"img/cena/{nome}")
    return f"file://{caminho}" if caminho else ""


@register.simple_tag
def cena_certificado(trilha, com_foto=True):
    """A trilha inteira ao amanhecer, já vencida, no recorte do certificado (53).

    Com `com_foto=False` sai só o caminho: é a forma usada quando a foto vai
    como fundo em CSS, se o SVG com <image> não sair no PDF.
    """
    rota = montanha.rotas()["d"]
    n = max(len(list(trilha.niveis.all())), 1)
    marcos = [i / n for i in range(1, n + 1)]
    caminho = montanha.trilho(montanha.Traco(rota, 1.0, marcos, 4))
    foto = ""
    if com_foto:
        foto = f'<image href="{arquivo_da_cena("alba-2384.webp")}" width="1192" height="620"/>'
    return mark_safe(
        '<svg class="cert" viewBox="150 40 1042 400" preserveAspectRatio="xMidYMid slice" '
        f'aria-hidden="true">{foto}{caminho}</svg>'
    )

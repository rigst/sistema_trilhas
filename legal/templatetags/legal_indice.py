"""Índice lateral dos documentos legais (50, 51).

O texto não muda: só os `<h2>` ganham um `id` na hora de exibir, para o
índice ter para onde apontar. O `corpo_html` gravado (e o sha256 do
`corpo_md`, que é o que vai no aceite) ficam como estão.
"""

import re

from django import template
from django.utils.html import strip_tags
from django.utils.safestring import SafeString, mark_safe

register = template.Library()

_H2 = re.compile(r"<h2(?P<attrs>[^>]*)>(?P<texto>.*?)</h2>", re.S | re.I)


@register.filter
def indice(corpo_html: str) -> list[tuple[str, str]]:
    """[(id, título)] de cada seção (h2) do documento."""
    return [
        (f"secao-{n}", strip_tags(m.group("texto")).strip())
        for n, m in enumerate(_H2.finditer(corpo_html or ""), start=1)
    ]


@register.filter
def com_ancoras(corpo_html: str) -> SafeString:
    """O mesmo HTML, já sanitizado na gravação, com id em cada h2."""
    contador = iter(range(1, 10_000))

    def ancora(m: re.Match) -> str:
        if "id=" in m.group("attrs"):
            return m.group(0)
        return f'<h2 id="secao-{next(contador)}"{m.group("attrs")}>{m.group("texto")}</h2>'

    # corpo_html sai de legal.utils.renderizar_markdown, que passa pelo nh3 com
    # allowlist; aqui só entra o id, nenhum texto novo.
    return mark_safe(_H2.sub(ancora, corpo_html or ""))

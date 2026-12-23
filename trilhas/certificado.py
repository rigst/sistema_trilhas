"""Certificado de conclusão em PDF (53), pelo WeasyPrint.

A cena entra como <image> dentro do SVG, lida do disco. Se um dia o PDF sair
sem ela (versão do WeasyPrint que não desenhe <image> em SVG, por exemplo),
`CENA_NO_SVG = False` troca para a foto como fundo em CSS, com o SVG só do
caminho por cima. O teste tests_certificado gera o PDF de verdade e confere
que há uma imagem dentro dele.
"""

from datetime import date

from django.conf import settings
from django.template.loader import render_to_string

from .templatetags.montanha import arquivo_da_cena

CENA_NO_SVG = True


def html_do_certificado(trilha, aluno: str, data: date) -> str:
    return render_to_string(
        "trilhas/certificado.html",
        {
            "trilha": trilha,
            "aluno": aluno,
            "titulos": trilha.titulos.all(),
            "data": data,
            "cena_de_fundo": "" if CENA_NO_SVG else arquivo_da_cena("alba-2384.webp"),
        },
    )


def gerar_pdf(trilha, aluno: str, data: date) -> bytes | None:
    """O PDF, ou None se o WeasyPrint não estiver instalado neste servidor."""
    try:
        from weasyprint import HTML
    except ImportError:
        return None
    base = f"file://{settings.BASE_DIR / 'static'}/"
    return HTML(string=html_do_certificado(trilha, aluno, data), base_url=base).write_pdf()

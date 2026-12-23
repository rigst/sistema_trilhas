"""Ilustração no leitor, num Chromium de verdade (celular, 390 px).

Cobre o que o teste de unidade não alcança: o JS do polling troca o lugar
reservado pela imagem sem recarregar a página, e o toque na imagem abre a
versão ampliada, que fecha com Esc e devolve o foco.

O Playwright é importado só dentro da fixture: assim o módulo é coletado (e
desmarcado pelo `-m "not e2e"`) mesmo onde o pacote não estiver instalado.
"""

from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import Client

from avaliacoes.models import ListaExercicios, PerguntaRetrieval
from ilustracoes.geracao import para_webp
from ilustracoes.models import Ilustracao
from ilustracoes.prompt import hash_prompt, montar_prompt
from ilustracoes.tests_geracao import png_fake
from trilhas.models import Nivel, Subtopico, Trilha

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

DESCRICAO = "Azul ultramar + amarelo limão = verde vivo, guache sobre papel"
LEGENDA = "Azul + amarelo dá verde"
TEXTO = (
    f"### Misturas\n\nAzul com amarelo dá verde.\n\n{{{{ilustracao: {DESCRICAO} | {LEGENDA}}}}}\n"
    "\n---\n\n### Depois\n\nOutra seção.\n"
)


@pytest.fixture(scope="module")
def navegador():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def page(navegador):
    contexto = navegador.new_context(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    )
    pagina = contexto.new_page()
    yield pagina
    contexto.close()


@pytest.fixture
def cenario():
    """Dona com trilha prática, subtópico pronto e uma ilustração pendente.

    O próximo subtópico já está pronto, e a lista de exercícios e a questão de
    verificação já existem: abrir o leitor não dispara nenhuma IA (o Celery de
    teste é eager e chamaria a API de verdade).
    """
    # Sem senha: o login é por force_login (cookie de sessão), ver logar().
    user = get_user_model().objects.create_user("pintora-e2e")
    trilha = Trilha.objects.create(
        user=user,
        tema_livre="guache",
        titulo="Guache",
        perfil_visual="pratico",
        status=Trilha.Status.EM_ANDAMENTO,
    )
    nivel = Nivel.objects.create(
        trilha=trilha, ordem=1, titulo="Cores", status=Nivel.Status.DISPONIVEL
    )
    sub = Subtopico.objects.create(
        nivel=nivel, ordem=1, titulo="Misturas", status="pronto", conteudo_md=TEXTO, lido=True
    )
    Subtopico.objects.create(
        nivel=nivel, ordem=2, titulo="Fim", status="pronto", conteudo_md="Fim.", lido=True
    )
    ListaExercicios.objects.create(nivel=nivel, status=ListaExercicios.Status.GERANDO)
    PerguntaRetrieval.objects.create(subtopico=sub, status=PerguntaRetrieval.Status.PENDENTE)
    prompt = montar_prompt(DESCRICAO, LEGENDA)
    ilu = Ilustracao.objects.create(
        subtopico=sub,
        descricao=DESCRICAO,
        legenda=LEGENDA,
        prompt_final=prompt,
        prompt_hash=hash_prompt(prompt),
    )
    return user, sub, ilu


def logar(page, live_server, user):
    cliente = Client()
    cliente.force_login(user)
    page.context.add_cookies(
        [
            {
                "name": "sessionid",
                "value": cliente.cookies["sessionid"].value,
                "url": live_server.url,
            }
        ]
    )


def test_lugar_reservado_vira_imagem_sem_recarregar_e_amplia(live_server, page, cenario, settings):
    from playwright.sync_api import expect

    settings.GEMINI_API_KEY = "chave-teste"
    user, sub, ilu = cenario
    logar(page, live_server, user)
    with mock.patch("ilustracoes.tasks.gerar_ilustracao.delay"):
        page.goto(f"{live_server.url}/trilhas/nivel/{sub.nivel_id}/topico/{sub.ordem}/")
        reserva = page.locator(".ilustracao-ia--carregando")
        expect(reserva).to_be_visible()
        expect(reserva).to_contain_text(LEGENDA)
        caixa = reserva.locator(".ilustracao-ia__quadro").bounding_box()
        assert abs(caixa["height"] / caixa["width"] - 1.25) < 0.02  # 4:5
        # Marca a página: se o JS recarregasse, a marca sumiria.
        page.evaluate("window.__semRecarregar = true")

        webp, _l, _a = para_webp(png_fake())
        ilu.imagem.save("e2e.webp", ContentFile(webp), save=False)
        ilu.status = Ilustracao.Status.PRONTA
        ilu.save()

        img = page.locator("figure.ilustracao-ia img")
        expect(img).to_be_visible(timeout=15000)
        expect(reserva).to_have_count(0)
        assert page.evaluate("window.__semRecarregar") is True
        # A imagem é loading="lazy": só baixa quando entra na tela, como para
        # quem lê. Rola até ela e espera a carga terminar antes de medir.
        img.scroll_into_view_if_needed()
        page.wait_for_function(
            "(() => { const i = document.querySelector('figure.ilustracao-ia img');"
            " return i && i.complete; })()",
            timeout=15000,
        )
        assert page.evaluate("document.querySelector('figure.ilustracao-ia img').naturalWidth") > 0
        expect(page.locator("figure.ilustracao-ia figcaption")).to_contain_text(
            "Ilustração gerada por IA"
        )

        botao = page.locator(".ilustracao-ia__ampliar")
        botao.click()
        zoom = page.locator("dialog.ilustracao-zoom")
        expect(zoom).to_be_visible()
        expect(zoom.locator(".ilustracao-zoom__fechar")).to_be_focused()
        expect(zoom.locator(".ilustracao-zoom__legenda")).to_have_text(LEGENDA)
        page.keyboard.press("Escape")
        expect(zoom).to_be_hidden()
        expect(botao).to_be_focused()

        # O botão próprio também fecha.
        botao.click()
        zoom.locator(".ilustracao-zoom__fechar").click()
        expect(zoom).to_be_hidden()


def test_reprovada_tira_o_lugar_reservado_sem_buraco(live_server, page, cenario, settings):
    from playwright.sync_api import expect

    settings.GEMINI_API_KEY = "chave-teste"
    user, sub, ilu = cenario
    logar(page, live_server, user)
    with mock.patch("ilustracoes.tasks.gerar_ilustracao.delay"):
        page.goto(f"{live_server.url}/trilhas/nivel/{sub.nivel_id}/topico/{sub.ordem}/")
        expect(page.locator(".ilustracao-ia--carregando")).to_be_visible()
        Ilustracao.objects.filter(pk=ilu.pk).update(status=Ilustracao.Status.REPROVADA)
        expect(page.locator(".ilustracao-ia")).to_have_count(0, timeout=15000)
        expect(page.locator(".story-card.on")).to_contain_text("Azul com amarelo dá verde.")

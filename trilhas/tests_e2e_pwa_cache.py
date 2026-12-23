"""Cache das telas comuns no service worker, num Chromium de verdade.

O que importa aqui é o isolamento: o mesmo navegador, dois usuários, e a
página de um nunca aparece para o outro — nem online, nem offline. Também
cobre o aquecimento (a tela comum abre offline sem nunca ter sido visitada) e
o prazo da rede (rede lenta serve o cache; se a sessão acabou no meio, a aba
recarrega e cai no login).
"""

import re
import time

import pytest
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from playwright.sync_api import expect, sync_playwright

from config.pwa import DonoDaPaginaMiddleware
from trilhas.models import CardSalvo
from trilhas.tests import criar_trilha
from trilhas.tests_e2e_csp import SENHA, entrar

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

# Lista o que o SW guardou no cache de páginas (sem a entrada do dono).
JS_PAGINAS_EM_CACHE = """async () => {
  const nomes = (await caches.keys()).filter((n) => n.startsWith("trilhas-pages-"));
  const urls = [];
  for (const nome of nomes) {
    for (const req of await (await caches.open(nome)).keys()) {
      const caminho = new URL(req.url).pathname;
      if (caminho !== "/__sw/dono") urls.push(caminho);
    }
  }
  return urls.sort();
}"""


@pytest.fixture(scope="module")
def navegador():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def contexto(navegador):
    ctx = navegador.new_context()
    yield ctx
    ctx.close()


def criar_usuario(nome):
    """Usuário com uma trilha e um card salvo que só ele tem."""
    usuario = get_user_model().objects.create_user(nome, password=SENHA)
    trilha = criar_trilha(usuario, f"Trilha secreta de {nome}")
    sub = trilha.niveis.order_by("ordem").first().subtopicos.first()
    CardSalvo.objects.create(
        user=usuario, subtopico=sub, indice=0, html=f"<p>Anotação privada de {nome}</p>"
    )
    return usuario


def paginas_em_cache(pagina):
    return pagina.evaluate(JS_PAGINAS_EM_CACHE)


def esperar_cache(pagina, condicao, prazo=10):
    """Espera o cache de páginas satisfazer `condicao` (o SW grava em segundo
    plano). Polling explícito: o wait_for_function não espera Promise."""
    limite = time.monotonic() + prazo
    while not condicao(urls := paginas_em_cache(pagina)):
        assert time.monotonic() < limite, f"cache de páginas ficou em {urls}"
        pagina.wait_for_timeout(100)


def entrar_e_aquecer(pagina, base, usuario):
    """Loga, espera o SW controlar a aba e o aquecimento guardar as telas comuns."""
    entrar(pagina, base, usuario)
    pagina.wait_for_function("navigator.serviceWorker.controller !== null")
    # A primeira página veio antes do SW: só uma navegação controlada aquece.
    pagina.goto(f"{base}/")
    esperar_cache(pagina, lambda urls: "/trilhas/salvos/" in urls)


def test_tela_comum_abre_offline_sem_nunca_ter_sido_visitada(contexto, live_server):
    pagina = contexto.new_page()
    entrar_e_aquecer(pagina, live_server.url, criar_usuario("ana"))
    assert paginas_em_cache(pagina) == ["/", "/trilhas/salvos/"]

    contexto.set_offline(True)
    pagina.goto(f"{live_server.url}/trilhas/salvos/")
    expect(pagina.get_by_text("Anotação privada de ana")).to_be_visible()
    pagina.goto(f"{live_server.url}/")
    expect(pagina.get_by_text("Trilha secreta de ana").first).to_be_visible()


def test_logout_apaga_as_paginas_do_usuario(contexto, live_server):
    pagina = contexto.new_page()
    entrar_e_aquecer(pagina, live_server.url, criar_usuario("ana"))

    pagina.click("#menu .me button[type=submit]")
    pagina.wait_for_url(re.compile(r"/login/"))
    esperar_cache(pagina, lambda urls: urls == [])

    # Offline, quem pegar o aparelho vê a página offline, não o painel da ana.
    contexto.set_offline(True)
    for url in ("/", "/trilhas/salvos/"):
        pagina.goto(f"{live_server.url}{url}")
        expect(pagina.get_by_role("heading", name="Você está offline")).to_be_visible()
        assert "ana" not in pagina.content()


def test_segundo_usuario_nunca_ve_a_pagina_do_primeiro(contexto, live_server):
    pagina = contexto.new_page()
    base = live_server.url
    entrar_e_aquecer(pagina, base, criar_usuario("ana"))
    pagina.click("#menu .me button[type=submit]")
    pagina.wait_for_url(re.compile(r"/login/"))

    entrar_e_aquecer(pagina, base, criar_usuario("bia"))
    expect(pagina.get_by_text("Trilha secreta de bia").first).to_be_visible()

    contexto.set_offline(True)
    for url, texto in (
        ("/", "Trilha secreta de bia"),
        ("/trilhas/salvos/", "Anotação privada de bia"),
    ):
        pagina.goto(f"{base}{url}")
        expect(pagina.get_by_text(texto).first).to_be_visible()
        assert "de ana" not in pagina.content()


def test_sessao_encerrada_no_servidor_limpa_o_cache(contexto, live_server):
    # Sem clicar em "Sair": a sessão some do lado do servidor (expirou, senha
    # trocada em outro aparelho). A próxima resposta, anônima, limpa tudo.
    pagina = contexto.new_page()
    entrar_e_aquecer(pagina, live_server.url, criar_usuario("ana"))
    Session.objects.all().delete()

    pagina.goto(f"{live_server.url}/")
    pagina.wait_for_url(re.compile(r"/login/"))
    esperar_cache(pagina, lambda urls: urls == [])

    contexto.set_offline(True)
    pagina.goto(f"{live_server.url}/trilhas/salvos/")
    expect(pagina.get_by_role("heading", name="Você está offline")).to_be_visible()


@pytest.fixture
def painel_lento(monkeypatch):
    """Faz o servidor demorar 5 s para responder o painel (não o aquecimento)."""
    original = DonoDaPaginaMiddleware.__call__

    def lento(self, request):
        if request.path == "/" and "X-Trilhas-SW" not in request.headers:
            time.sleep(5)
        return original(self, request)

    monkeypatch.setattr(DonoDaPaginaMiddleware, "__call__", lento)


def test_rede_lenta_serve_o_cache_no_prazo(contexto, live_server, painel_lento):
    pagina = contexto.new_page()
    entrar_e_aquecer(pagina, live_server.url, criar_usuario("ana"))

    inicio = time.monotonic()
    pagina.goto(f"{live_server.url}/")
    assert time.monotonic() - inicio < 4.5
    expect(pagina.get_by_text("Trilha secreta de ana").first).to_be_visible()


def test_rede_lenta_com_sessao_encerrada_recarrega_no_login(contexto, live_server, painel_lento):
    pagina = contexto.new_page()
    entrar_e_aquecer(pagina, live_server.url, criar_usuario("ana"))
    Session.objects.all().delete()

    # O cache sai no prazo; quando a rede chega com o redirecionamento para o
    # login, o SW limpa o cache e manda a aba recarregar.
    pagina.goto(f"{live_server.url}/")
    expect(pagina).to_have_url(re.compile(r"/login/"), timeout=20_000)
    esperar_cache(pagina, lambda urls: urls == [])

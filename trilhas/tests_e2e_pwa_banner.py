"""Banner de instalação: a variante certa para cada navegador.

A escolha é feita no navegador (static/js/pwa-instalar.js) a partir do UA,
então só um navegador de verdade prova que o Firefox Android cai na variante
"firefox". O Chromium do Playwright serve: troca-se o UA do contexto, e o
Chromium headless não dispara `beforeinstallprompt`, então nada além do UA
decide a variante.
"""

import pytest
from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from trilhas.tests_e2e_csp import SENHA, entrar

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

UA_FIREFOX_ANDROID = "Mozilla/5.0 (Android 14; Mobile; rv:146.0) Gecko/146.0 Firefox/146.0"
UA_FIREFOX_ANDROID_TABLET = "Mozilla/5.0 (Android 14; Tablet; rv:146.0) Gecko/146.0 Firefox/146.0"
UA_FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0"
UA_FIREFOX_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:146.0) Gecko/20100101 Firefox/146.0"
)
UA_CHROME_ANDROID = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36"
)


@pytest.fixture(scope="module")
def navegador():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def abrir(navegador, live_server):
    """Loga com o UA dado e abre páginas até a terceira da sessão."""
    contextos = []

    def _abrir(ua, paginas=3):
        contexto = navegador.new_context(user_agent=ua)
        contextos.append(contexto)
        pagina = contexto.new_page()
        usuario = get_user_model().objects.create_user(f"pwa{len(contextos)}", password=SENHA)
        entrar(pagina, live_server.url, usuario)
        # Zera o contador: o login também passa por páginas com o banner.
        pagina.evaluate("sessionStorage.clear()")
        for _ in range(paginas):
            pagina.goto(f"{live_server.url}/")
            pagina.wait_for_load_state("networkidle")
        return pagina

    yield _abrir
    for contexto in contextos:
        contexto.close()


@pytest.mark.parametrize("ua", [UA_FIREFOX_ANDROID, UA_FIREFOX_ANDROID_TABLET])
def test_firefox_android_ve_a_instrucao_do_menu(abrir, ua):
    pagina = abrir(ua)
    expect(pagina.locator("#pwa-banner")).to_be_visible()
    expect(pagina.locator('[data-pwa-variante="firefox"]')).to_be_visible()
    expect(pagina.locator('[data-pwa-variante="ios"]')).to_be_hidden()
    expect(pagina.locator('[data-pwa-variante="prompt"]')).to_be_hidden()


def test_firefox_android_respeita_a_terceira_pagina(abrir):
    pagina = abrir(UA_FIREFOX_ANDROID, paginas=2)
    expect(pagina.locator("#pwa-banner")).to_be_hidden()


def test_firefox_android_fechado_fica_calado(abrir, live_server):
    pagina = abrir(UA_FIREFOX_ANDROID)
    pagina.click("[data-pwa-fechar]")
    expect(pagina.locator("#pwa-banner")).to_be_hidden()
    pagina.goto(f"{live_server.url}/")
    pagina.wait_for_load_state("networkidle")
    expect(pagina.locator("#pwa-banner")).to_be_hidden()


@pytest.mark.parametrize("ua", [UA_FIREFOX_LINUX, UA_FIREFOX_WINDOWS, UA_CHROME_ANDROID])
def test_outros_navegadores_nao_recebem_a_variante_firefox(abrir, ua):
    # Firefox desktop não tem caminho de instalação confiável; o Chrome Android
    # só mostra o banner quando dispara `beforeinstallprompt`.
    pagina = abrir(ua)
    expect(pagina.locator("#pwa-banner")).to_be_hidden()

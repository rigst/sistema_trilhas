"""URL configuration — Trilhas de Estudo com IA."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import RedirectView, TemplateView

from config.healthz import healthz
from legal import views as legal_views
from trilhas import views as trilhas_views

urlpatterns = [
    # O navegador pede /favicon.ico direto, sem ler o <head> (ex.: ao abrir um PDF).
    path("favicon.ico", RedirectView.as_view(url=settings.STATIC_URL + "favicon.ico")),
    # Sonda do smoke-test do CD: banco, cache e broker, 200 ou 503.
    path("healthz/", healthz, name="healthz"),
    path("admin/", admin.site.urls),
    # Service worker do PWA — TEM que ser servido da raiz, não de /static/.
    # O escopo máximo de um SW é a pasta de onde o arquivo vem: em
    # /static/sw.js ele só controlaria /static/*, nunca as páginas do app, e o
    # Chrome não o consideraria instalável. (O cabeçalho Service-Worker-Allowed
    # contornaria isso, mas pede config no nginx; uma rota do Django é mais
    # simples e fica versionada aqui.) Vem por template, e não como arquivo
    # estático, também porque os assets em produção têm hash no nome
    # (ManifestStaticFilesStorage): o `{% static %}` resolve as URLs certas da
    # lista de precache. O content_type explícito é obrigatório — o navegador
    # recusa registrar SW servido como text/html.
    path(
        "sw.js",
        TemplateView.as_view(
            template_name="sw.js",
            content_type="application/javascript",
        ),
        name="sw",
    ),
    path("accounts/", include("accounts.urls")),
    # Inscrição do navegador para notificação push (JSON, só logado).
    path("push/", include("accounts.urls_push")),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # Página estática de fallback offline (pré-cacheada pelo service worker).
    path("offline/", TemplateView.as_view(template_name="offline.html"), name="offline"),
    # Créditos do relevo das cenas (Terrain Tiles) e das fontes (OFL).
    path("creditos/", TemplateView.as_view(template_name="creditos.html"), name="creditos"),
    # Páginas legais (LGPD): acessíveis sem login. O texto vem do banco (app
    # `legal`), versionado — os nomes de rota seguem os mesmos de antes.
    path("privacidade/", legal_views.privacidade, name="privacidade"),
    path("termos/", legal_views.termos, name="termos"),
    path("legal/", include("legal.urls")),
    # Reset de senha — views nativas do Django; templates em registration/.
    path(
        "senha/reset/",
        auth_views.PasswordResetView.as_view(
            email_template_name="registration/password_reset_email.html",
            subject_template_name="registration/password_reset_subject.txt",
        ),
        name="password_reset",
    ),
    path(
        "senha/reset/enviado/",
        auth_views.PasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "senha/reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "senha/reset/completo/",
        auth_views.PasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path("", trilhas_views.dashboard, name="dashboard"),
    path("trilhas/", include("trilhas.urls")),
    path("avaliacoes/", include("avaliacoes.urls")),
    path("chat/", include("chat.urls")),
    path("ilustracoes/", include("ilustracoes.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

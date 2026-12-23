"""
Configurações base do Django — Trilhas de Estudo com IA.
Compartilhadas entre development e production.
"""

import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from celery.schedules import crontab
from dotenv import load_dotenv

# Carrega variáveis de ambiente do .env
load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv("SECRET_KEY", "django-insecure-dev-key-change-in-production")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.getenv("DEBUG", "True").lower() in ("true", "1", "yes")

ALLOWED_HOSTS = [
    h.strip() for h in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()
]


# Application definition

INSTALLED_APPS = [
    # O unfold precisa vir antes do admin: é assim que os templates dele
    # sobrescrevem os do django.contrib.admin.
    "unfold",
    "unfold.contrib.filters",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Instalado pelo naturaltime() da lista de conversas do chat: sem o app, o
    # catálogo de tradução dele não carrega e a data sai meio em inglês.
    "django.contrib.humanize",
    # Apps do projeto
    "accounts",
    "trilhas",
    "avaliacoes",
    "ai",
    "chat",
    "legal",
    "ilustracoes",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Permissions-Policy e CSP (o SecurityMiddleware não emite nenhum dos dois).
    # Logo no começo para valer também nas respostas que os middlewares
    # seguintes devolvem sozinhos (redirect do aceite legal, da expiração).
    "config.security_headers.CabecalhosSegurancaMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Depois do Authentication (precisa de request.user) e antes do
    # VisitorExpiryMiddleware: nova versão dos termos bloqueia o uso até ser
    # aceita, inclusive para visitantes.
    "legal.middleware.AceiteObrigatorioMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # Depois do MessageMiddleware: ao expirar a sessão do visitante ele grava um
    # aviso com messages, e antes daqui request._messages ainda não existe — a
    # expiração estourava MessageFailure (500) em vez de redirecionar ao login.
    "accounts.middleware.VisitorExpiryMiddleware",
    # Depois do MessageMiddleware (confere avisos pendentes) e do
    # VisitorExpiryMiddleware (o visitante expirado já sai anônimo daqui):
    # marca de quem é cada página, para o cache do service worker.
    "config.pwa.DonoDaPaginaMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.context_processors.profile_context",
                "trilhas.contexto.navegacao",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Internationalization

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Media files
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# A suíte roda com `config.settings.development`, que herda o MEDIA_ROOT daqui
# — e BASE_DIR é a própria árvore de produção. Hoje nada vaza porque os testes
# que gravam mídia usam `override_settings(MEDIA_ROOT=...)` um a um (ver
# trilhas/tests_video_avatar_render.py), mas isso depende de cada teste novo
# lembrar do override. Esta guarda é a rede: o override continua valendo por
# cima, e quem esquecer cai no tempdir em vez da mídia do servidor.
# A terceira condição cobre `python -m pytest`, onde o argv[0] é o
# `__main__.py` do pacote e o prefixo não bate.
IS_TEST = (
    "test" in sys.argv
    or Path(sys.argv[0]).name.startswith(("pytest", "py.test"))
    or "pytest" in sys.modules
)

if IS_TEST:
    MEDIA_ROOT = Path(tempfile.mkdtemp(prefix="sistema-trilhas-test-media-"))


# Default primary key field type

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Auth redirects
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"

# Auto-cadastro por e-mail — implementado, porém DESLIGADO por padrão. As rotas
# de cadastro respondem 404 e o link some do login enquanto isto for False.
SIGNUP_ENABLED = os.getenv("SIGNUP_ENABLED", "False").lower() in ("true", "1", "yes")
# Validade do link de confirmação de e-mail / reset de senha (segundos).
PASSWORD_RESET_TIMEOUT = int(os.getenv("PASSWORD_RESET_TIMEOUT", str(3 * 24 * 3600)))


# ==============================================================================
# Celery Configuration
# ==============================================================================

# Broker/backend em DB Redis próprio (/3), separado de cache (/1) e sessões (/2).
CELERY_BROKER_URL = os.getenv(
    "CELERY_BROKER_URL", os.getenv("REDIS_URL", "redis://localhost:6379/3")
)
CELERY_RESULT_BACKEND = os.getenv(
    "CELERY_RESULT_BACKEND", os.getenv("REDIS_URL", "redis://localhost:6379/3")
)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True

CELERY_BEAT_SCHEDULE = {
    "cleanup-expired-visitors": {
        "task": "accounts.tasks.cleanup_expired_visitors",
        "schedule": int(os.getenv("CLEANUP_INTERVAL_MINUTES", "60")) * 60,
    },
    # Expurgo das conversas do chat (retenção prometida na política).
    "purgar-conversas": {
        "task": "chat.tasks.purgar_conversas_antigas",
        "schedule": crontab(hour=4, minute=30),
    },
    # Lembrete diário de ofensiva (streak) — no-op até STREAK_REMINDERS_ENABLED.
    "streak-reminders": {
        "task": "accounts.tasks.enviar_lembretes_streak",
        "schedule": crontab(
            hour=int(os.getenv("STREAK_REMINDER_HOUR", "20")),
            minute=0,
        ),
    },
}

# A geração de vídeo é pesada (Chromium + ffmpeg) e vai para uma fila própria,
# consumida por um worker dedicado (deploy/systemd/trilhas_celery_video.service),
# para não bloquear as tasks de IA na fila default.
CELERY_TASK_DEFAULT_QUEUE = "celery"
CELERY_TASK_ROUTES = {
    "trilhas.tasks.task_gerar_video_nivel": {"queue": "video"},
}


# ==============================================================================
# E-mail
# ==============================================================================

EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
# Porta 587 → STARTTLS (EMAIL_USE_TLS). Porta 465 → SSL implícito (EMAIL_USE_SSL).
# São mutuamente exclusivos; defina apenas um como True conforme a porta.
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").lower() in ("true", "1", "yes")
EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", "False").lower() in ("true", "1", "yes")
DEFAULT_FROM_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL", "Trilhas de Estudo <no-reply@trilhas.stolben.com>"
)
SITE_URL = os.getenv("SITE_URL", "https://trilhas.stolben.com")

# Lembretes de ofensiva por e-mail só disparam quando explicitamente ligados.
STREAK_REMINDERS_ENABLED = os.getenv("STREAK_REMINDERS_ENABLED", "False").lower() in (
    "true",
    "1",
    "yes",
)


# ==============================================================================
# Notificação push (Web Push padrão, VAPID — accounts/push.py)
# ==============================================================================

# Par de chaves VAPID: a pública vai para o navegador (applicationServerKey),
# a privada assina cada envio. Ambas em base64url, a privada no formato "raw"
# (32 bytes) — é o que `vapid --gen` / `vapid --applicationServerKey` imprimem.
# Sem as duas, o push fica desligado: o convite some da tela e enviar_push()
# não faz nada. Como gerar o par: README, seção "Notificação push".
VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "")
VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "")
# Contato que o protocolo exige no token VAPID (claim "sub"): o push service
# usa para avisar de abuso ou mudança. Vazio → cai no SITE_URL.
VAPID_CLAIMS_EMAIL = os.getenv("VAPID_CLAIMS_EMAIL", "")

# O servidor faz POST na URL de endpoint que o NAVEGADOR mandou, então ela
# precisa estar presa aos push services conhecidos — senão um usuário logado
# cadastraria http://localhost:6379/ e usaria o worker como proxy (SSRF).
# Vale o host igual ou subdomínio de um destes.
PUSH_HOSTS_PERMITIDOS = (
    "fcm.googleapis.com",  # Chrome, Edge, Samsung Internet, Opera
    "android.googleapis.com",  # endpoints antigos do Chrome
    "push.services.mozilla.com",  # Firefox
    "notify.windows.com",  # Edge legado / Windows
    "push.apple.com",  # Safari (macOS e iOS 16.4+ instalado)
)
# Teto de dispositivos por usuário: passado dele, o cadastro mais antigo sai.
PUSH_MAX_DISPOSITIVOS = int(os.getenv("PUSH_MAX_DISPOSITIVOS", "10"))


# ==============================================================================
# IA (Anthropic / Claude) Configuration
# ==============================================================================

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")

# Divisão de modelos por tarefa:
#   - Planejamento (sumário/percurso do mentor) → Opus 4.8 (mais julgamento).
#   - Demais tarefas (perguntas, conteúdo, avaliação, exercícios) → Sonnet 5 (rápido/barato,
#     qualidade quase-Opus em conteúdo/agentic; ~30% mais tokens no tokenizador novo).
#   - Correção de avaliação é determinística (gabarito), não usa IA.
AI_MODEL_GERAL = os.getenv("AI_MODEL", "claude-sonnet-5")
AI_MODEL_PLANEJAMENTO = os.getenv("AI_MODEL_PLANEJAMENTO", "claude-opus-4-8")
# Compatibilidade: alguns lugares ainda leem AI_MODEL.
AI_MODEL = AI_MODEL_GERAL

# Esforço de raciocínio: mais alto no planejamento/correção; médio no volume (velocidade).
AI_EFFORT = os.getenv("AI_EFFORT", "high")
AI_EFFORT_GERAL = os.getenv("AI_EFFORT_GERAL", "medium")

# max_tokens para respostas estruturadas (sumário/avaliação/correção/exercícios)
AI_MAX_TOKENS = int(os.getenv("AI_MAX_TOKENS", "16000"))
# max_tokens para o conteúdo longo de cada nível (usa streaming)
AI_MAX_TOKENS_CONTEUDO = int(os.getenv("AI_MAX_TOKENS_CONTEUDO", "32000"))

# Preços por 1M tokens (USD) por modelo. Fallback = Opus.
AI_PRICE_INPUT_PER_MTOK = float(os.getenv("AI_PRICE_INPUT_PER_MTOK", "5.0"))
AI_PRICE_OUTPUT_PER_MTOK = float(os.getenv("AI_PRICE_OUTPUT_PER_MTOK", "25.0"))
# Preços por 1M tokens (input, output) em USD. Sonnet 5 tem preço promocional
# de US$2/US$10 até 2026-08-31; usamos o preço-cheio (US$3/US$15) para a quota
# não subestimar o custo quando a promoção acabar.
AI_PRICES = {
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5": (3.0, 15.0),
    "claude-sonnet-4-6": (3.0, 15.0),
}

# Quotas mensais (tokens) — usuário comum e visitante
QUOTA_TOKENS_DEFAULT = int(os.getenv("QUOTA_TOKENS_DEFAULT", "3000000"))
QUOTA_TOKENS_VISITOR = int(os.getenv("QUOTA_TOKENS_VISITOR", "300000"))

# ==============================================================================
# Ilustrações por IA (Gemini gera, Claude audita): ver ilustracoes/
# ==============================================================================

# Sem a chave a feature inteira fica desligada: nenhum pedido é registrado e os
# marcadores {{ilustracao: ...}} somem do texto. A chave vai sempre no
# cabeçalho x-goog-api-key, nunca na URL (a URL aparece em log).
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
AI_MODEL_IMAGEM = os.getenv("AI_MODEL_IMAGEM", "gemini-3.1-flash-image")
# Balde próprio, em imagens (não em tokens): uma imagem custa o mesmo que
# ~25 mil tokens de texto, e misturar as unidades esconderia isso. Visitante
# fica sempre com zero (accounts/services.py:criar_visitante).
QUOTA_IMAGENS_MES = int(os.getenv("QUOTA_IMAGENS_MES", "60"))
# Custo estimado de UMA geração (a regeração após reprovação conta de novo).
CUSTO_IMAGEM_USD = os.getenv("CUSTO_IMAGEM_USD", "0.07")

# ==============================================================================
# Chat de dúvidas (widget flutuante)
# ==============================================================================

# Desligar aqui tira o botão da tela e faz os endpoints responderem 404 — é o
# jeito de subir o código antes da política de privacidade nova ir ao ar.
CHAT_ENABLED = os.getenv("CHAT_ENABLED", "True").lower() in ("true", "1", "yes")

# Balde de tokens PRÓPRIO, separado de QUOTA_TOKENS_*: conversar não pode
# impedir o aluno de gerar o próximo nível. ~3k tokens por pergunta (contexto do
# tópico + histórico + resposta), então 400k ≈ 130 perguntas no mês.
QUOTA_CHAT_TOKENS_DEFAULT = int(os.getenv("QUOTA_CHAT_TOKENS_DEFAULT", "400000"))
QUOTA_CHAT_TOKENS_VISITOR = int(os.getenv("QUOTA_CHAT_TOKENS_VISITOR", "40000"))

# Resposta de dúvida é curta e precisa chegar rápido: teto baixo e esforço baixo.
AI_MAX_TOKENS_CHAT = int(os.getenv("AI_MAX_TOKENS_CHAT", "1200"))
AI_EFFORT_CHAT = os.getenv("AI_EFFORT_CHAT", "low")

# Teto do texto livre: é a primeira caixa do app sem limite natural de tamanho.
CHAT_MAX_CHARS_PERGUNTA = int(os.getenv("CHAT_MAX_CHARS_PERGUNTA", "1000"))
# Rajada, em contador de cache com chave própria (não gasta a das gerações).
CHAT_LIMITE_MENSAGENS = int(os.getenv("CHAT_LIMITE_MENSAGENS", "20"))
CHAT_JANELA_S = int(os.getenv("CHAT_JANELA_S", "600"))
# Quantas falas anteriores acompanham a pergunta (teto do custo de contexto).
CHAT_HISTORICO_TURNOS = int(os.getenv("CHAT_HISTORICO_TURNOS", "8"))
# O conteúdo de um subtópico chega a 32k tokens; vai truncado.
CHAT_CONTEXTO_MAX_CHARS = int(os.getenv("CHAT_CONTEXTO_MAX_CHARS", "6000"))
# Expurgo automático das conversas (prometido na política de privacidade).
CHAT_RETENCAO_DIAS = int(os.getenv("CHAT_RETENCAO_DIAS", "90"))


# ==============================================================================
# Vídeo do tópico (slideshow narrado gerado sob demanda)
# ==============================================================================

# Voz PT-BR do edge-tts (grátis). Alternativa feminina: pt-BR-FranciscaNeural.
VIDEO_ENABLED = os.getenv("VIDEO_ENABLED", "True") == "True"
CERTIFICADO_ENABLED = os.getenv("CERTIFICADO_ENABLED", "True") == "True"
VIDEO_TTS_VOICE = os.getenv("VIDEO_TTS_VOICE", "pt-BR-AntonioNeural")
# Binários de mídia (ajuste se não estiverem no PATH do worker).
VIDEO_FFMPEG_BIN = os.getenv("VIDEO_FFMPEG_BIN", "ffmpeg")
VIDEO_FFPROBE_BIN = os.getenv("VIDEO_FFPROBE_BIN", "ffprobe")
# Música de fundo: por padrão a faixa é escolhida pela CATEGORIA da trilha
# (ver trilhas/video_pipeline.MUSICAS). Definir VIDEO_MUSICA_PATH força uma
# faixa fixa para todos os vídeos; vazio = seleção automática por categoria.
VIDEO_MUSICA_PATH = os.getenv("VIDEO_MUSICA_PATH", "")
# Mascote apresentador no canto do vídeo (círculo com a boca sincronizada pela
# narração). Custo zero: a arte é um SVG do próprio app e a animação sai do
# volume do MP3 do edge-tts — sem IA, GPU ou serviço externo.
VIDEO_AVATAR = os.getenv("VIDEO_AVATAR", "True") == "True"
VIDEO_AVATAR_TAMANHO = int(os.getenv("VIDEO_AVATAR_TAMANHO", "200"))
# Cores do personagem: dict com as chaves de trilhas.video_avatar.PALETA que
# você quiser trocar (o resto fica no padrão). Mudar aqui refaz a arte sozinho.
VIDEO_AVATAR_PALETA: dict[str, str] = {}
# Trechos do vídeo codificados ao mesmo tempo (mascote e clipes do ffmpeg).
# 0 = decide pelo número de núcleos da máquina; suba só se sobrar CPU, porque a
# mesma máquina serve o site.
VIDEO_WORKERS = int(os.getenv("VIDEO_WORKERS", "0"))

# Expiração do visitante (horas de inatividade)
VISITOR_EXPIRY_HOURS = int(os.getenv("VISITOR_EXPIRY_HOURS", "48"))


# ==============================================================================
# Regras da trilha
# ==============================================================================

# Nota média mínima (0–10) para aprovar num nível e ganhar o título.
NOTA_MINIMA_APROVACAO = float(os.getenv("NOTA_MINIMA_APROVACAO", "7.0"))

UNFOLD = {
    "SITE_TITLE": "Trilhas de Estudo",
    "SITE_HEADER": "Trilhas de Estudo",
    "SITE_SUBHEADER": "Administração",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "COLORS": {
        # Teal do tema do app.
        "primary": {
            "50": "240 253 250",
            "100": "204 251 241",
            "200": "153 246 228",
            "300": "94 234 212",
            "400": "45 212 191",
            "500": "20 184 166",
            "600": "13 148 136",
            "700": "15 118 110",
            "800": "17 94 89",
            "900": "19 78 74",
            "950": "4 47 46",
        },
    },
}

# Destino após o aceite nas telas do app `legal`.
LEGAL_REDIRECT_URL = "dashboard"

# Para onde a tela de aceite de visitante posta. A criação do visitante tem
# rota própria e não precisa de campos extras.
LEGAL_VISITOR_ACTION = "accounts:entrar_visitante"
LEGAL_VISITOR_EXTRA: dict[str, Any] = {}

# Rotas do PWA que o middleware de re-aceite não pode interceptar: um 302 para
# a tela de aceite seria cacheado pelo service worker.
LEGAL_ALLOWLIST_EXTRA = ("/sw.js", "/offline/")


# ==============================================================================
# Cabeçalhos de segurança (config/security_headers.py)
# ==============================================================================

# Mesmo valor da frota. Nenhuma tela usa câmera ou microfone: o vídeo do tópico
# é gerado no servidor e só tocado num <video>, que não pede permissão.
PERMISSIONS_POLICY = os.getenv(
    "PERMISSIONS_POLICY",
    "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()",
)

# Desligável por env só para diagnóstico: o padrão, inclusive em produção, é ligada.
ENABLE_CSP = os.getenv("ENABLE_CSP", "True").lower() in ("true", "1", "yes")

# Política do app. O que cada fonte cobre:
# - script-src: só arquivos do próprio domínio (inclui o mermaid.min.js, que
#   não usa eval) e os <script> inline com o nonce da requisição;
# - img-src https://images.pexels.com: capas antigas (antes do download para
#   /media/) e fotos embutidas no Markdown dos tópicos ainda apontam para lá;
#   data: para imagens embutidas (Mermaid, ícones);
# - media-src 'self': o vídeo do tópico é servido de /media/videos/;
# - style-src 'unsafe-inline': atributos style= dos templates e o <style> que o
#   Mermaid injeta em cada diagrama;
# - frame-src 'none': nenhuma tela incorpora iframe (YouTube etc.).
CONTENT_SECURITY_POLICY = os.getenv(
    "CONTENT_SECURITY_POLICY",
    "default-src 'self'; script-src 'self' 'nonce-{nonce}'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: https://images.pexels.com; "
    "media-src 'self'; font-src 'self' data:; connect-src 'self'; frame-src 'none'; "
    "object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
)

ADMIN_PATH_PREFIX = "/admin/"

# Política exclusiva do admin. O 'unsafe-eval' é exigido pelo Alpine.js que o
# django-unfold usa: ele compila as expressões de `x-data`/`x-init` com
# `new Function()`. Sem isso o painel carrega sem menu, abas nem tema. A
# concessão fica presa ao /admin/, que só `is_staff` alcança.
CONTENT_SECURITY_POLICY_ADMIN = os.getenv(
    "CONTENT_SECURITY_POLICY_ADMIN",
    "default-src 'self'; script-src 'self' 'unsafe-eval' 'nonce-{nonce}'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: https://images.pexels.com; "
    "font-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
)

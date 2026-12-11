"""
Configurações de desenvolvimento.
Usa SQLite e sessões em banco de dados.
"""

from .base import *

DEBUG = True

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

SESSION_ENGINE = "django.contrib.sessions.backends.db"

# Celery roda eager (síncrono inline) em dev, sem depender de Redis ativo.
# O status de erro já é persistido no próprio registro, então não propagamos.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = False
CELERY_RESULT_BACKEND = "cache"
CELERY_CACHE_BACKEND = "memory"

# Par VAPID de DESENVOLVIMENTO, público de propósito: vale para runserver,
# para a suíte e para o CI (config.settings.test herda daqui). Não assina nada
# que importe — produção lê o próprio par do ambiente (base.py) e nunca cai
# aqui. O .env continua podendo sobrescrever.
VAPID_PUBLIC_KEY = VAPID_PUBLIC_KEY or (
    "BPACJq7S15aIvr77RXQh-wWsOwN1qcBdI3fFeaz4UO3hQrSx-k7TH3EnYRET4yCO9FBc4LCO3xge9tg3fv437I4"
)
# O "gitleaks:allow" só vale na linha do valor — por isso a constante à parte.
_VAPID_PRIVADA_DEV = "BFu82W1TV434xjkF9NXOPX8gNb42WAqOa4ezdq_xPQk"  # gitleaks:allow
VAPID_PRIVATE_KEY = VAPID_PRIVATE_KEY or _VAPID_PRIVADA_DEV
VAPID_CLAIMS_EMAIL = VAPID_CLAIMS_EMAIL or "dev@example.com"

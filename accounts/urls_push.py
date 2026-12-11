"""Rotas da notificação push, montadas em /push/ (config/urls.py).

Ficam fora de accounts/urls.py só pelo prefixo: lá tudo vive sob /accounts/.
"""

from django.urls import path

from . import views

app_name = "push"

urlpatterns = [
    path("subscribe/", views.push_inscrever, name="subscribe"),
    path("unsubscribe/", views.push_desinscrever, name="unsubscribe"),
]

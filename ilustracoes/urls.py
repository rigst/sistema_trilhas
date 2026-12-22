from django.urls import path

from . import views

app_name = "ilustracoes"

urlpatterns = [
    path("subtopico/<int:pk>/estado/", views.estado, name="estado"),
    path("subtopico/<int:pk>/gerar/", views.gerar, name="gerar"),
]

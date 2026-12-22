from django.contrib import admin
from django.db.models import Count, Sum
from django.utils.html import format_html
from unfold.admin import ModelAdmin

from .models import Ilustracao


@admin.register(Ilustracao)
class IlustracaoAdmin(ModelAdmin):
    list_display = (
        "miniatura",
        "legenda",
        "status",
        "tentativas",
        "custo_estimado_usd",
        "criada_em",
    )
    list_filter = ("status",)
    search_fields = ("descricao", "legenda", "prompt_hash")
    readonly_fields = (
        "previa",
        "prompt_final",
        "prompt_hash",
        "tentativas",
        "custo_estimado_usd",
        "largura",
        "altura",
        "criada_em",
        "atualizada_em",
    )
    raw_id_fields = ("subtopico",)

    @admin.display(description="imagem")
    def miniatura(self, obj):
        if not obj.imagem:
            return "-"
        return format_html('<img src="{}" width="64" alt="">', obj.imagem.url)

    @admin.display(description="prévia")
    def previa(self, obj):
        if not obj.imagem:
            return "-"
        return format_html('<img src="{}" width="360" alt="{}">', obj.imagem.url, obj.legenda)

    def changelist_view(self, request, extra_context=None):
        """Custo somado do que está filtrado, no título da lista."""
        resposta = super().changelist_view(request, extra_context)
        contexto = getattr(resposta, "context_data", None)
        if contexto and "cl" in contexto:
            total = contexto["cl"].queryset.aggregate(
                custo=Sum("custo_estimado_usd"), n=Count("pk")
            )
            contexto["title"] = (
                f"Ilustrações: {total['n']} na seleção, custo somado US$ {total['custo'] or 0:.2f}"
            )
        return resposta

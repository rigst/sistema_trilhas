from django import template

from ilustracoes import views

register = template.Library()


@register.filter
def pode_gerar_ilustracoes(subtopico):
    """O leitor mostra o botão "Gerar ilustrações" (ver views.pode_gerar)."""
    return views.pode_gerar(subtopico)

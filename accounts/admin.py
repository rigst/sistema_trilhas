from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Profile, PushSubscription


@admin.register(Profile)
class ProfileAdmin(ModelAdmin):
    list_display = (
        "user",
        "is_visitor",
        "expires_at",
        "tokens_usados_mes",
        "quota_tokens_mes",
        "custo_acumulado",
    )
    list_filter = ("is_visitor",)
    search_fields = ("user__username", "user__email")
    readonly_fields = ("criado_em", "atualizado_em")


@admin.register(PushSubscription)
class PushSubscriptionAdmin(ModelAdmin):
    # Só leitura e remoção: a inscrição nasce no navegador, e editar as chaves
    # à mão só produziria uma inscrição que o push service recusa.
    list_display = ("user", "endpoint", "criado_em")
    search_fields = ("user__username", "user__email")
    readonly_fields = ("user", "endpoint", "p256dh", "auth", "criado_em")

    def has_add_permission(self, request):
        return False

import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_GET, require_POST

from legal.forms import AceiteForm
from legal.models import OrigemAceite
from legal.services import documentos_vigentes, registrar_aceite
from legal.utils import ip_do_request

from .forms import CadastroForm
from .models import PushSubscription
from .push import endpoint_permitido, push_configurado
from .quota import excedeu_limite
from .services import criar_visitante


@require_POST
def entrar_como_visitante(request):
    """Cria um visitante temporário e autentica a sessão."""
    # O aceite é condição para criar a conta: valida antes de qualquer escrita,
    # para não deixar visitante órfão sem prova de aceite.
    form_aceite = AceiteForm(request.POST)
    if not form_aceite.is_valid():
        # Volta para a própria tela de aceite com o erro, e não para o login:
        # o checkbox não existe mais lá.
        return render(
            request,
            "legal/aceite.html",
            {
                "form": form_aceite,
                "documentos": list(documentos_vigentes().values()),
                "action": reverse("accounts:entrar_visitante"),
                "campos_extras": {},
            },
        )

    # Cada visitante nasce com cota de IA própria: sem limite por IP, um
    # script criaria visitantes em massa e consumiria crédito de API à vontade.
    if excedeu_limite(f"visitante:{ip_do_request(request)}", limite=5, janela_s=3600):
        messages.error(request, "Muitos acessos de visitante deste endereço. Tente mais tarde.")
        return redirect("login")
    user, _senha = criar_visitante()
    login(request, user)
    registrar_aceite(request, usuario=user, origem=OrigemAceite.VISITANTE, e_visitante=True)
    messages.info(
        request,
        "Você entrou como visitante. Suas trilhas são temporárias e expiram por inatividade.",
    )
    return redirect("dashboard")


# ---------------------------------------------------------------------------
# Auto-cadastro por e-mail — DESLIGADO por padrão (SIGNUP_ENABLED=False).
# Enquanto a flag for False as três views abaixo respondem 404, então o recurso
# fica pronto mas invisível/inacessível.
# ---------------------------------------------------------------------------


def _cadastro_ativo():
    if not getattr(settings, "SIGNUP_ENABLED", False):
        raise Http404()


def _enviar_confirmacao(request, user):
    """Envia o e-mail com o link de confirmação da conta."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    contexto = {
        "user": user,
        "protocol": "https" if request.is_secure() else "http",
        "domain": request.get_host(),
        "uid": uid,
        "token": token,
    }
    corpo = render_to_string("registration/cadastro_email.html", contexto)
    send_mail(
        subject="Confirme sua conta · Trilhas de Estudo",
        message=corpo,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        recipient_list=[user.email],
        fail_silently=True,
    )


def cadastrar(request):
    """Cria uma conta inativa e dispara o e-mail de confirmação."""
    _cadastro_ativo()
    if request.user.is_authenticated:
        return redirect("dashboard")
    if request.method == "POST":
        # Limite anti-abuso: no máximo 5 tentativas por IP por hora.
        if excedeu_limite(f"cadastro:{ip_do_request(request)}", limite=5, janela_s=3600):
            messages.error(request, "Muitas tentativas deste endereço. Tente mais tarde.")
            return redirect("login")
        form = CadastroForm(request.POST)
        if form.is_valid():
            user = form.save()
            _enviar_confirmacao(request, user)
            return redirect("accounts:cadastro_enviado")
    else:
        form = CadastroForm()
    return render(request, "registration/cadastro.html", {"form": form})


@require_GET
def cadastro_enviado(request):
    _cadastro_ativo()
    return render(request, "registration/cadastro_enviado.html")


@require_GET
def confirmar_email(request, uidb64, token):
    """Valida o link e ativa a conta, autenticando o usuário."""
    _cadastro_ativo()
    User = get_user_model()
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None
    if user is not None and not user.is_active and default_token_generator.check_token(user, token):
        user.is_active = True
        user.save(update_fields=["is_active"])
        login(request, user)
        # O aceite foi dado no formulário de cadastro; registra-se aqui, na
        # confirmação, que é quando a conta passa a existir de fato.
        registrar_aceite(request, usuario=user, origem=OrigemAceite.CADASTRO)
        messages.success(request, "Conta confirmada! Bem-vindo(a) ao Trilhas de Estudo.")
        return redirect("dashboard")
    messages.error(request, "Link de confirmação inválido ou expirado.")
    return redirect("login")


# -- Notificação push --------------------------------------------------------
# Consumidos por static/js/push-notificacoes.js, no mesmo molde dos endpoints
# JSON do chat: sessão + X-CSRFToken, e 404 com o recurso desligado.


def _exige_push_ligado():
    if not push_configurado():
        raise Http404("Notificação push desativada.")


def _json_do_corpo(request):
    try:
        dados = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return None
    return dados if isinstance(dados, dict) else None


def _texto(valor, campo):
    """O valor, se for texto não vazio que caiba no campo do model; senão None."""
    limite = getattr(PushSubscription._meta.get_field(campo), "max_length", None) or 0
    if isinstance(valor, str) and 0 < len(valor) <= limite:
        return valor
    return None


@login_required
@require_POST
def push_inscrever(request):
    """Grava (ou atualiza) a inscrição que o navegador devolveu em
    `pushManager.subscribe()` — o JSON do `PushSubscription.toJSON()`."""
    _exige_push_ligado()
    dados = _json_do_corpo(request) or {}
    chaves = dados.get("keys")
    if not isinstance(chaves, dict):
        chaves = {}
    endpoint = _texto(dados.get("endpoint"), "endpoint")
    p256dh = _texto(chaves.get("p256dh"), "p256dh")
    auth = _texto(chaves.get("auth"), "auth")
    if not (endpoint and p256dh and auth):
        return JsonResponse({"erro": "Inscrição inválida."}, status=400)
    if not endpoint_permitido(endpoint):
        return JsonResponse({"erro": "Serviço de push não reconhecido."}, status=400)

    with transaction.atomic():
        # O endpoint é do NAVEGADOR, não da pessoa: se ele aparece agora com
        # outra conta (trocou de login no mesmo aparelho), a inscrição da conta
        # anterior sai — senão o lembrete de um chegaria na tela do outro.
        PushSubscription.objects.filter(endpoint=endpoint).exclude(user=request.user).delete()
        _, criada = PushSubscription.objects.update_or_create(
            user=request.user,
            endpoint=endpoint,
            defaults={"p256dh": p256dh, "auth": auth},
        )
        # Teto por usuário: aparelho trocado não desinscreve o velho, e sem
        # isto a lista só cresceria (e cada lembrete iria para todos).
        teto = getattr(settings, "PUSH_MAX_DISPOSITIVOS", 10)
        excedentes = list(
            PushSubscription.objects.filter(user=request.user)
            .order_by("-criado_em", "-pk")
            .values_list("pk", flat=True)[teto:]
        )
        if excedentes:
            PushSubscription.objects.filter(pk__in=excedentes).delete()
    return JsonResponse({"ok": True}, status=201 if criada else 200)


@login_required
@require_POST
def push_desinscrever(request):
    """Apaga a inscrição deste navegador. Idempotente: endpoint que não existe
    (ou que é de outra conta) responde ok do mesmo jeito, sem apagar nada."""
    _exige_push_ligado()
    endpoint = _texto((_json_do_corpo(request) or {}).get("endpoint"), "endpoint")
    if not endpoint:
        return JsonResponse({"erro": "Informe o endpoint."}, status=400)
    removidas, _ = PushSubscription.objects.filter(user=request.user, endpoint=endpoint).delete()
    return JsonResponse({"ok": True, "removidas": removidas})

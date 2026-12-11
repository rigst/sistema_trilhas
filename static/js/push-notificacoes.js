/* Convite para ativar a notificação de sequência (Web Push padrão, VAPID).

   Arquivo próprio, e não uma extensão do pwa-instalar.js: instalar o app e
   receber notificação são permissões diferentes do navegador, com regras de
   exibição diferentes. O convite de instalar some quando o app abre
   instalado — e é justamente aí que o de push mais importa (no iOS, push só
   existe com o app na tela de início).

   Quando o cartão aparece: usuário logado (o base.html só põe o cartão para
   ele), service worker já registrado, navegador com PushManager, permissão
   ainda não decidida e nenhuma inscrição ativa neste navegador.

   - Permissão já concedida e sem inscrição (o par VAPID foi trocado, ou o
     navegador a descartou): reinscreve calado — não há o que perguntar.
   - Já inscrito: o cartão não aparece; a inscrição é reenviada ao servidor
     uma vez por sessão e por conta, para o caso de ele tê-la apagado (troca
     de conta no mesmo aparelho, por exemplo).
   - Negou ou fechou o pedido: o cartão some sem mensagem de erro e fica
     calado por DIAS_SILENCIO dias (o "Agora não" faz o mesmo). Negado de vez,
     o navegador não deixa pedir de novo e o cartão nem chega a aparecer.

   A chave pública VAPID e as URLs vêm dos data-* do cartão; o token CSRF, do
   {% csrf_token %} dentro dele, como no chat. */
(() => {
  const cartao = document.getElementById("push-convite");
  if (!cartao) return;
  if (!("serviceWorker" in navigator) || !("PushManager" in globalThis) || !("Notification" in globalThis)) return;
  if (Notification.permission === "denied") return;

  const CHAVE_DISPENSA = "push_convite_dispensado_em";
  const CHAVE_SINCRONIZADO = "push_sincronizado_para";
  const DIAS_SILENCIO = 7;

  const ler = (store, chave) => { try { return store.getItem(chave); } catch { return null; } };
  const gravar = (store, chave, valor) => { try { store.setItem(chave, valor); } catch { /* modo privado */ } };

  const { vapidPublicKey, urlSubscribe, urlUnsubscribe, usuario } = cartao.dataset;
  const csrf = cartao.querySelector("[name=csrfmiddlewaretoken]")?.value || "";

  // A applicationServerKey vai como bytes, e a chave VAPID chega em
  // base64url (sem "=" no fim, com "-" e "_" no lugar de "+" e "/").
  const base64UrlParaBytes = (texto) => {
    const base64 = (texto + "=".repeat((4 - (texto.length % 4)) % 4))
      .replaceAll("-", "+")
      .replaceAll("_", "/");
    return Uint8Array.from(atob(base64), (c) => c.codePointAt(0));
  };
  const chaveServidor = base64UrlParaBytes(vapidPublicKey);

  const postar = (url, corpo) => fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrf,
      "X-Requested-With": "XMLHttpRequest",
    },
    body: JSON.stringify(corpo),
  });

  // Confere também o tipo: se a sessão caiu, o fetch segue o redirect e
  // devolve a página de login com 200.
  const registrarNoServidor = async (inscricao) => {
    const r = await postar(urlSubscribe, inscricao.toJSON());
    const ok = r.ok && (r.headers.get("Content-Type") || "").includes("application/json");
    if (ok) gravar(sessionStorage, CHAVE_SINCRONIZADO, usuario);
    return ok;
  };

  const mesmaChave = (inscricao) => {
    const usada = inscricao.options?.applicationServerKey;
    if (!usada) return true; // navegador que não expõe a chave: assume a atual
    const bytes = new Uint8Array(usada);
    return bytes.length === chaveServidor.length && bytes.every((b, i) => b === chaveServidor[i]);
  };

  const esconder = () => { cartao.hidden = true; };
  const dispensar = () => {
    gravar(localStorage, CHAVE_DISPENSA, String(Date.now()));
    esconder();
  };

  const inscrever = async () => {
    let inscricao = null;
    try {
      const registro = await navigator.serviceWorker.ready;
      inscricao = await registro.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: chaveServidor,
      });
      if (await registrarNoServidor(inscricao)) return true;
    } catch {
      // NotAllowedError (negou ou fechou o pedido) ou falha de rede.
    }
    // Inscrição que o servidor não conhece não recebe nada: desfaz, para o
    // convite poder voltar mais tarde.
    inscricao?.unsubscribe().catch(() => {});
    return false;
  };

  cartao.querySelector("[data-push-fechar]")?.addEventListener("click", dispensar);
  cartao.querySelector("[data-push-ativar]")?.addEventListener("click", async (e) => {
    e.currentTarget.disabled = true;
    if (await inscrever()) esconder();
    else dispensar();
  });

  const iniciar = async () => {
    // Sem service worker registrado não existe pushManager. O base.html
    // registra o SW em todo carregamento; na primeira visita ele ainda não
    // está pronto, e o convite fica para a próxima página.
    const registro = await navigator.serviceWorker.getRegistration();
    if (!registro) return;

    const atual = await registro.pushManager.getSubscription();
    if (atual && mesmaChave(atual)) {
      if (ler(sessionStorage, CHAVE_SINCRONIZADO) !== usuario) {
        registrarNoServidor(atual).catch(() => {});
      }
      return;
    }
    if (atual) {
      // Inscrita com um par VAPID que não vale mais: nunca mais recebe nada.
      await postar(urlUnsubscribe, { endpoint: atual.endpoint }).catch(() => {});
      await atual.unsubscribe().catch(() => {});
    }

    if (Notification.permission === "granted") {
      await inscrever();
      return;
    }

    const dispensadoEm = Number(ler(localStorage, CHAVE_DISPENSA)) || 0;
    if (Date.now() - dispensadoEm < DIAS_SILENCIO * 864e5) return;
    // Um cartão por vez no canto: se o convite de instalar está na tela, este
    // espera a próxima página.
    if (document.getElementById("pwa-banner")?.hidden === false) return;
    cartao.hidden = false;
  };

  iniciar().catch(() => {});
})();

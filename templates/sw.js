{% load static %}/* Service worker do Trilhas: instalável + offline básico.
   - /static/  → cache-first (arquivos versionados por hash, imutáveis).
   - navegação → network-first; offline, serve a última versão vista da página
     (tópicos já abertos funcionam sem internet) e, na falta, a página offline.
   - resto     → passa direto para a rede.
   - push      → mostra a notificação mandada por accounts/push.py e, no
     clique, foca uma aba do app (ou abre uma) na URL de destino.
   Por que este arquivo é servido em /sw.js (e não em /static/): ver a rota
   "sw" em config/urls.py. */
const VERSAO = "v3";
const CACHE_ESTATICO = "trilhas-static-" + VERSAO;
const CACHE_PAGINAS = "trilhas-pages-" + VERSAO;
const OFFLINE_URL = "/offline/";

const PRECACHE = [
  OFFLINE_URL,
  "{% static 'css/app.css' %}",
  "{% static 'css/pygments.css' %}",
  "{% static 'fonts/fonts.css' %}",
  "{% static 'js/acoes.js' %}",
  "{% static 'js/pwa-instalar.js' %}",
  "{% static 'js/push-notificacoes.js' %}",
  "{% static 'img/icon-192.png' %}",
  "{% static 'img/icon-512.png' %}",
  "{% static 'img/apple-touch-icon-180.png' %}",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_ESTATICO)
      .then((c) => c.addAll(PRECACHE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  const manter = [CACHE_ESTATICO, CACHE_PAGINAS];
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => !manter.includes(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;

  // Estáticos versionados: cache-first (rápido e funciona offline).
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((resp) => {
        if (resp.ok) {
          const copia = resp.clone();
          caches.open(CACHE_ESTATICO).then((c) => c.put(req, copia));
        }
        return resp;
      }))
    );
    return;
  }

  // Navegações (páginas HTML): network-first, com fallback ao cache e à página offline.
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req)
        .then((resp) => {
          if (resp.ok) {
            const copia = resp.clone();
            caches.open(CACHE_PAGINAS).then((c) => c.put(req, copia));
          }
          return resp;
        })
        .catch(() => caches.match(req).then((hit) => hit || caches.match(OFFLINE_URL)))
    );
  }
});

// Notificação push. O conteúdo é o JSON de accounts/push.py:enviar_push —
// { titulo, corpo, url, icone }. Mensagem fora do formato ainda vira uma
// notificação genérica: com userVisibleOnly, todo push PRECISA mostrar algo,
// senão o navegador mostra o aviso dele e pode revogar a permissão.
self.addEventListener("push", (event) => {
  let dados = {};
  try {
    dados = event.data ? event.data.json() : {};
  } catch {
    dados = { corpo: event.data.text() };
  }
  event.waitUntil(
    self.registration.showNotification(dados.titulo || "Trilhas de Estudo", {
      body: dados.corpo || "",
      icon: dados.icone || "{% static 'img/icon-192.png' %}",
      badge: "{% static 'img/icon-192.png' %}",
      data: { url: dados.url || "/" },
    })
  );
});

// Clique: fecha a notificação e leva à URL de destino — focando uma aba do
// app que já esteja nela, ou abrindo uma nova (padrão da MDN para
// notificationclick). Só URL do próprio site: o payload não abre link externo.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  let destino = new URL(event.notification.data?.url || "/", self.location.origin);
  if (destino.origin !== self.location.origin) destino = new URL("/", self.location.origin);

  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((abas) => {
      const aberta = abas.find((aba) => aba.url === destino.href && "focus" in aba);
      if (aberta) return aberta.focus();
      return self.clients.openWindow(destino.href);
    })
  );
});

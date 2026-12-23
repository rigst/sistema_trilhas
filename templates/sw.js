{% load static %}/* Service worker do Trilhas: instalável + offline básico.
   - /static/  → cache-first (arquivos versionados por hash, imutáveis).
   - /media/ilustracoes/ → cache-first num cache à parte (CACHE_ILUSTRACOES),
     com teto de entradas. Cada arquivo nasce com nome novo (hash do pedido +
     sufixo aleatório) e nunca é reescrito, e ilustração não é dado pessoal:
     a mesma imagem serve a qualquer usuário, então este cache não precisa ser
     limpo na troca de dono. Demais arquivos de /media/ passam direto.
   - navegação → network-first; offline, serve a última versão vista da página
     (tópicos já abertos funcionam sem internet) e, na falta, a página offline.
   - telas comuns (TELAS_COMUNS) → network-first com prazo: se a rede não
     responde em PRAZO_REDE_MS, serve a cópia do cache. São aquecidas em
     segundo plano assim que o usuário navega logado, para abrirem offline já
     na primeira visita.
   - resto     → passa direto para a rede.
   - push      → mostra a notificação mandada por accounts/push.py e, no
     clique, foca uma aba do app (ou abre uma) na URL de destino.
   Isolamento entre usuários: o CACHE_PAGINAS só guarda páginas de UM usuário,
   o "dono", identificado pelo cabeçalho X-Trilhas-Usuario que o
   config.pwa.DonoDaPaginaMiddleware põe nas respostas logadas. Resposta de
   outro usuário, ou anônima (logout, sessão expirada), apaga o cache inteiro
   antes de qualquer coisa ser guardada; o POST de login/logout também.
   Por que este arquivo é servido em /sw.js (e não em /static/): ver a rota
   "sw" em config/urls.py. */
const VERSAO = "v5";
const CACHE_ESTATICO = "trilhas-static-" + VERSAO;
const CACHE_PAGINAS = "trilhas-pages-" + VERSAO;
const CACHE_ILUSTRACOES = "trilhas-ilustracoes-v1";
const PREFIXO_ILUSTRACOES = "/media/ilustracoes/";
const MAX_ILUSTRACOES = 200;
const OFFLINE_URL = "{% url 'offline' %}";

const PRECACHE = [
  OFFLINE_URL,
  "{% static 'fonts/fonts.css' %}",
  "{% static 'fonts/mona-sans-latin.woff2' %}",
  "{% static 'fonts/national-park-latin.woff2' %}",
  "{% static 'fonts/geist-mono-latin.woff2' %}",
  "{% static 'css/trilhas.css' %}",
  "{% static 'css/montanha.css' %}",
  "{% static 'css/telas.css' %}",
  "{% static 'css/leitor.css' %}",
  "{% static 'css/pygments.css' %}",
  "{% static 'js/tema.js' %}",
  "{% static 'js/acoes.js' %}",
  "{% static 'js/base.js' %}",
  "{% static 'js/conteudo.js' %}",
  "{% static 'js/diagramas.js' %}",
  "{% static 'js/montanha.js' %}",
  "{% static 'js/pwa-instalar.js' %}",
  "{% static 'js/push-notificacoes.js' %}",
  // A página offline mostra a montanha apagada (noite): as quatro larguras,
  // porque o <picture> escolhe pela tela e pela densidade de pixels.
  "{% static 'img/cena/noite-1192.webp' %}",
  "{% static 'img/cena/noite-2384.webp' %}",
  "{% static 'img/cena/m-noite-780.webp' %}",
  "{% static 'img/cena/m-noite-1170.webp' %}",
  "{% static 'img/icon-192.png' %}",
  "{% static 'img/icon-512.png' %}",
  "{% static 'img/apple-touch-icon-180.png' %}",
];

// Telas por onde todo mundo passa e que não dependem de qual trilha está
// aberta: o painel (tela inicial) e os cards salvos. Ficam de fora as de
// detalhe (pk na URL) e as que têm efeito colateral no GET — o mentor, por
// exemplo, cria um percurso e chama a IA na primeira visita.
// NÃO entram no PRECACHE do install: lá não se sabe quem é o usuário (o SW
// costuma instalar na tela de login, e a cópia seria o redirecionamento para
// ela), e o install só roda uma vez por versão, não uma vez por usuário.
const TELAS_COMUNS = [
  "{% url 'dashboard' %}",
  "{% url 'trilhas:salvos' %}",
];
const PRAZO_REDE_MS = 3000;

// POST para estas rotas troca (ou encerra) a sessão: o cache de páginas vai
// embora antes mesmo de a resposta chegar.
const ROTAS_DE_SESSAO = [
  "{% url 'login' %}",
  "{% url 'logout' %}",
  "{% url 'accounts:entrar_visitante' %}",
  "{% url 'admin:login' %}",
  "{% url 'admin:logout' %}",
];

const CABECALHO_DONO = "X-Trilhas-Usuario";
// Entrada do próprio CACHE_PAGINAS com o dono atual: apagar o cache leva o
// dono junto.
const DONO_URL = "/__sw/dono";

self.addEventListener("install", (event) => {
  // credentials "omit": a página offline estende o base.html, e com o cookie
  // da sessão ela viria com o HUD (XP, inicial do nome) de quem estava logado
  // na instalação — e o CACHE_ESTATICO não é limpo na troca de usuário.
  const pedidos = PRECACHE.map((url) => new Request(url, { credentials: "omit" }));
  event.waitUntil(
    caches.open(CACHE_ESTATICO)
      .then((c) => c.addAll(pedidos))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  const manter = [CACHE_ESTATICO, CACHE_PAGINAS, CACHE_ILUSTRACOES];
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => !manter.includes(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Toda escrita no CACHE_PAGINAS passa por esta fila: a conferência do dono e
// a gravação da página não podem se intercalar com uma limpeza.
let fila = Promise.resolve();
function emFila(tarefa) {
  const vez = fila.then(tarefa);
  fila = vez.catch(() => {});
  return vez;
}

async function lerDono() {
  const hit = await caches.match(DONO_URL, { cacheName: CACHE_PAGINAS });
  return hit ? hit.json() : { marcador: "", desde: 0 };
}

// Só chamar de dentro da fila.
async function trocarDono(marcador) {
  await caches.delete(CACHE_PAGINAS);
  const cache = await caches.open(CACHE_PAGINAS);
  await cache.put(DONO_URL, new Response(JSON.stringify({ marcador, desde: Date.now() })));
}

function limparPaginas() {
  return emFila(() => trocarDono(""));
}

// Guarda a página se ela for do dono atual. Se for de outro usuário, ou
// anônima, o cache inteiro vai embora antes (e anônima não se guarda). A
// resposta de um pedido feito antes da última troca de dono chegou atrasada
// e é ignorada: não pode ressuscitar o usuário anterior.
function guardarPagina(chave, resp, inicio) {
  const marcador = resp.headers.get(CABECALHO_DONO) || "";
  return emFila(async () => {
    const dono = await lerDono();
    if (inicio < dono.desde) return false;
    if (marcador !== dono.marcador) await trocarDono(marcador);
    if (!marcador) return false;
    const cache = await caches.open(CACHE_PAGINAS);
    await cache.put(chave, resp);
    return true;
  });
}

// Cópia do cache, desde que seja do dono atual (a limpeza na troca já
// garante isso; conferir de novo custa pouco).
async function paginaDoCache(req) {
  const [hit, dono] = await Promise.all([
    caches.match(req, { cacheName: CACHE_PAGINAS }),
    lerDono(),
  ]);
  if (hit && dono.marcador && hit.headers.get(CABECALHO_DONO) === dono.marcador) return hit;
  return undefined;
}

// Busca em segundo plano as telas comuns que ainda não estão no cache. O
// cabeçalho X-Trilhas-SW avisa o servidor que ninguém vai ver esta página:
// se houver aviso (messages) ou diamante pendente, ele responde 204 em vez de
// renderizar — senão o aviso seria consumido por uma cópia que ninguém viu.
let aquecendo = null;
function aquecer() {
  if (aquecendo) return aquecendo;
  aquecendo = (async () => {
    for (const tela of TELAS_COMUNS) {
      if (await caches.match(tela, { cacheName: CACHE_PAGINAS })) continue;
      const inicio = Date.now();
      const resp = await fetch(tela, { headers: { "X-Trilhas-SW": "aquecer" } });
      if (resp.status === 200 && !resp.redirected) await guardarPagina(tela, resp, inicio);
    }
  })().catch(() => {}).finally(() => { aquecendo = null; });
  return aquecendo;
}

// Depois de um POST ou de um redirecionamento, a próxima tela comum espera a
// rede, sem prazo: é ali que costuma estar o aviso da ação (messages), e é
// por um POST que se entra na conta.
let semPrazoAte = 0;
function proximaSemPrazo() {
  semPrazoAte = Date.now() + 15000;
}

// Rede para uma navegação, guardando a resposta (e aquecendo as telas
// comuns, se ela veio logada).
function paginaDaRede(event, req) {
  const inicio = Date.now();
  return fetch(req).then((resp) => {
    if (resp.type === "opaqueredirect") proximaSemPrazo();
    if (resp.ok) {
      const copia = resp.clone();
      event.waitUntil(guardarPagina(req, copia, inicio).then((guardou) => guardou && aquecer()));
    }
    return resp;
  });
}

function avisarRecarga(clientId) {
  return self.clients.get(clientId).then((aba) => aba && aba.postMessage({ tipo: "trilhas:recarregar" }));
}

// Tela comum: network-first, mas com prazo. Se o cache serviu e a rede chega
// depois dizendo outra coisa sobre a sessão (redirecionou para o login, veio
// de outro usuário), o cache já foi limpo e a aba é recarregada.
async function telaComum(event, req) {
  const rede = paginaDaRede(event, req);
  const hit = Date.now() < semPrazoAte ? undefined : await paginaDoCache(req);
  semPrazoAte = 0;
  if (!hit) return rede.catch(() => caches.match(OFFLINE_URL));

  const prazo = new Promise((ok) => setTimeout(() => ok(hit), PRAZO_REDE_MS));
  const resposta = Promise.race([rede.catch(() => hit), prazo]);
  event.waitUntil(
    Promise.all([resposta, rede]).then(async ([servida, resp]) => {
      if (servida !== hit) return;
      const outroDono = resp.ok && resp.headers.get(CABECALHO_DONO) !== hit.headers.get(CABECALHO_DONO);
      if (resp.type === "opaqueredirect") await limparPaginas();
      if (resp.type === "opaqueredirect" || outroDono) await avisarRecarga(event.resultingClientId);
    }).catch(() => {})
  );
  return resposta;
}

// Ilustração por IA: cache-first. Ao guardar uma nova, as mais antigas saem
// até o cache voltar a MAX_ILUSTRACOES (cache.keys() vem em ordem de inserção).
async function ilustracao(event, req) {
  const cache = await caches.open(CACHE_ILUSTRACOES);
  const hit = await cache.match(req);
  if (hit) return hit;
  const resp = await fetch(req);
  if (resp.ok) {
    const copia = resp.clone();
    event.waitUntil(
      cache.put(req, copia)
        .then(() => cache.keys())
        .then((chaves) => Promise.all(
          chaves.slice(0, Math.max(chaves.length - MAX_ILUSTRACOES, 0)).map((k) => cache.delete(k))
        ))
        .catch(() => {})
    );
  }
  return resp;
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // POST de formulário: segue direto para a rede, só deixando anotado.
  if (req.mode === "navigate" && req.method !== "GET") {
    proximaSemPrazo();
    if (ROTAS_DE_SESSAO.includes(url.pathname)) event.waitUntil(limparPaginas());
    return;
  }
  if (req.method !== "GET") return;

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

  if (url.pathname.startsWith(PREFIXO_ILUSTRACOES)) {
    event.respondWith(ilustracao(event, req));
    return;
  }

  if (req.mode !== "navigate") return;

  if (!url.search && TELAS_COMUNS.includes(url.pathname)) {
    event.respondWith(telaComum(event, req));
    return;
  }

  // Demais navegações: network-first, com fallback ao cache e à página offline.
  event.respondWith(
    paginaDaRede(event, req)
      .catch(() => paginaDoCache(req).then((hit) => hit || caches.match(OFFLINE_URL)))
  );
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

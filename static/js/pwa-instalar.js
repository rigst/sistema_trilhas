/* Convite para instalar o app (PWA) — banner próprio, no visual do Trilhas.

   Dois caminhos, porque as plataformas não se parecem:
   - Android/Chrome (e Edge desktop): o navegador dispara `beforeinstallprompt`.
     Seguramos o evento (preventDefault) para o Chrome não mostrar a barrinha
     dele na hora errada, e chamamos `prompt()` quando o aluno toca "Instalar".
   - iOS/Safari: não existe prompt programático. O banner explica o caminho
     manual: Compartilhar → "Adicionar à Tela de Início".

   Quando aparece: nunca na primeira tela. Só a partir da TERCEIRA página
   aberta na mesma sessão da aba (contador em sessionStorage). Três
   navegações dizem que a pessoa está de fato usando o app — abriu a trilha,
   leu um tópico, voltou —, e não só caiu aqui por um link. Um timer ("após
   X segundos") contaria também quem deixou a aba esquecida aberta.

   Fechar o banner grava a data em localStorage (`pwa_banner_dismissed_em`) e
   o convite fica calado por DIAS_SILENCIO dias — o que cobre "não voltar na
   mesma sessão" e evita insistir a cada visita.

   TODO(push): o pedido de permissão de notificação NÃO entra aqui; vem na PR
   de push, depois que o app estiver instalado. */
(() => {
  const banner = document.getElementById("pwa-banner");
  if (!banner) return;

  const CHAVE_DISPENSA = "pwa_banner_dismissed_em";
  const CHAVE_PAGINAS = "pwa_paginas_vistas";
  const PAGINAS_MINIMAS = 3;
  const DIAS_SILENCIO = 7;

  const ler = (store, chave) => { try { return store.getItem(chave); } catch { return null; } };
  const gravar = (store, chave, valor) => { try { store.setItem(chave, valor); } catch { /* modo privado */ } };

  // Já instalado (aberto pelo ícone): nada a oferecer.
  const standalone = globalThis.matchMedia?.("(display-mode: standalone)").matches
    || navigator.standalone === true;
  if (standalone) return;

  const dispensadoEm = Number(ler(localStorage, CHAVE_DISPENSA)) || 0;
  if (Date.now() - dispensadoEm < DIAS_SILENCIO * 864e5) return;

  const paginas = (Number(ler(sessionStorage, CHAVE_PAGINAS)) || 0) + 1;
  gravar(sessionStorage, CHAVE_PAGINAS, String(paginas));
  const engajado = paginas >= PAGINAS_MINIMAS;

  const mostrar = (variante) => {
    banner.querySelectorAll("[data-pwa-variante]").forEach((el) => {
      el.hidden = el.dataset.pwaVariante !== variante;
    });
    banner.hidden = false;
  };
  const esconder = () => { banner.hidden = true; };

  banner.querySelector("[data-pwa-fechar]")?.addEventListener("click", () => {
    gravar(localStorage, CHAVE_DISPENSA, String(Date.now()));
    esconder();
  });

  // --- Android/Chrome -------------------------------------------------------
  let eventoInstalar = null;
  globalThis.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    eventoInstalar = e;
    if (engajado) mostrar("prompt");
  });
  banner.querySelector("[data-pwa-instalar]")?.addEventListener("click", async () => {
    if (!eventoInstalar) return;
    esconder();
    eventoInstalar.prompt();
    const { outcome } = await eventoInstalar.userChoice;
    // O evento só vale uma vez; recusado, conta como dispensa.
    eventoInstalar = null;
    if (outcome !== "accepted") gravar(localStorage, CHAVE_DISPENSA, String(Date.now()));
  });
  globalThis.addEventListener("appinstalled", esconder);

  // --- iOS/Safari -----------------------------------------------------------
  // iPadOS 13+ se apresenta como Mac; o toque múltiplo é o que o denuncia.
  const ios = /iPad|iPhone|iPod/.test(navigator.userAgent)
    || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  if (ios && navigator.standalone === false && engajado) mostrar("ios");
})();

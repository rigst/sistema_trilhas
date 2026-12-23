/* Comportamento comum a todas as páginas (antes era script inline no base.html;
   a CSP só aceita script do próprio domínio ou com nonce, e aqui não precisa
   de nonce nenhum).

   - menu do celular (gaveta), painel de Aparência (tema e tamanho do texto);
   - diálogos (.veu): abrir por [data-abre-veu], fechar por [data-fecha-veu],
     Esc ou clique fora; sem JS, o link #id abre pelo :target do CSS;
   - avisos que se dispensam no X;
   - conteúdo em Markdown: botão Copiar, quiz que revela a resposta, rótulo
     das colunas nas tabelas, diagramas Mermaid (carregados sob demanda);
   - service worker. */
(() => {
  const raiz = document.documentElement;
  const TEMAS = new Set(["escuro", "claro", "papel", "preto"]);
  const ESCALA = { min: 0.9, max: 1.6, passo: 0.1 };

  /* ---- menu do celular ------------------------------------------------- */
  const menu = document.getElementById("menu");
  const burger = menu?.querySelector("[data-menu]");
  if (burger) {
    burger.addEventListener("click", () => {
      const aberto = !menu.classList.contains("aberto");
      menu.classList.toggle("aberto", aberto);
      burger.setAttribute("aria-expanded", aberto ? "true" : "false");
      burger.textContent = aberto ? "Fechar" : "Menu";
    });
  }

  /* ---- painéis flutuantes (Aparência, Passagem automática) -------------- */
  const paineis = () => Array.from(document.querySelectorAll(".pa"));
  const fecharPaineis = (exceto) => paineis().forEach((p) => {
    if (p !== exceto) p.hidden = true;
  });
  document.addEventListener("click", (e) => {
    const abre = e.target.closest("[data-abre-painel],[data-abre-aparencia]");
    if (abre) {
      const id = abre.dataset.abrePainel || "aparencia";
      const painel = document.getElementById(id);
      if (!painel) return;
      fecharPaineis(painel);
      painel.hidden = !painel.hidden;
      if (!painel.hidden) painel.querySelector("button")?.focus();
      return;
    }
    if (e.target.closest("[data-fecha-painel]") || !e.target.closest(".pa")) fecharPaineis();
  });

  /* ---- tema e tamanho do texto ----------------------------------------- */
  const marcarTema = (t) => document.querySelectorAll("[data-theme-set]").forEach((b) =>
    b.setAttribute("aria-pressed", b.dataset.themeSet === t ? "true" : "false"));
  const escala = () => Number.parseFloat(getComputedStyle(raiz).getPropertyValue("--fscale")) || 1;
  const mostrarEscala = () => document.querySelectorAll("[data-font-valor]").forEach((el) => {
    el.textContent = Math.round(escala() * 100) + "%";
  });
  document.addEventListener("click", (e) => {
    const tema = e.target.closest("[data-theme-set]");
    if (tema && TEMAS.has(tema.dataset.themeSet)) {
      raiz.dataset.theme = tema.dataset.themeSet;
      try { localStorage.setItem("trilhas-theme", tema.dataset.themeSet); } catch (err) { /* modo privado */ }
      marcarTema(tema.dataset.themeSet);
      window.__mermaidRefresh?.(document, true);
      return;
    }
    const fonte = e.target.closest("[data-font]");
    if (!fonte) return;
    const delta = fonte.dataset.font === "inc" ? ESCALA.passo : -ESCALA.passo;
    const v = Math.min(ESCALA.max, Math.max(ESCALA.min, Math.round((escala() + delta) * 100) / 100));
    raiz.style.setProperty("--fscale", String(v));
    try { localStorage.setItem("trilhas-fscale", String(v)); } catch (err) { /* modo privado */ }
    mostrarEscala();
  });
  marcarTema(raiz.dataset.theme || "escuro");
  mostrarEscala();

  /* ---- diálogos ---------------------------------------------------------- */
  let origem = null;
  const abrirVeu = (veu, botao) => {
    origem = botao || null;
    veu.classList.add("aberto");
    (veu.querySelector("input,textarea") || veu.querySelector(".dl"))?.focus();
  };
  const fecharVeu = (veu) => {
    veu.classList.remove("aberto");
    if (location.hash === "#" + veu.id) history.replaceState(null, "", location.pathname + location.search);
    if (veu.id === "diamante-fx") veu.remove();
    origem?.focus();
  };
  document.addEventListener("click", (e) => {
    const abre = e.target.closest("[data-abre-veu]");
    if (abre) {
      const veu = document.getElementById(abre.dataset.abreVeu);
      if (veu) { e.preventDefault(); abrirVeu(veu, abre); }
      return;
    }
    const veu = e.target.closest("[data-veu]");
    if (veu && (e.target === veu || e.target.closest("[data-fecha-veu]"))) {
      e.preventDefault();
      fecharVeu(veu);
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    document.querySelectorAll("[data-veu].aberto, [data-veu]:target").forEach(fecharVeu);
    fecharPaineis();
    if (menu?.classList.contains("aberto")) burger.click();
  });
  document.getElementById("diamante-fx")?.querySelector(".dl")?.focus();

  /* ---- avisos ------------------------------------------------------------ */
  document.addEventListener("click", (e) => {
    const x = e.target.closest("[data-dispensar]");
    if (!x) return;
    const aviso = x.closest(".ms");
    const caixa = aviso.parentElement;
    aviso.remove();
    if (!caixa.querySelector(".ms")) caixa.remove();
  });

  /* ---- marcar ou desmarcar todas (sugestões) ------------------------------ */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-marcar-todas]");
    if (!b) return;
    const caixas = Array.from(document.querySelectorAll(`input[name="${b.dataset.marcarTodas}"]`));
    const algumaDesmarcada = caixas.some((c) => !c.checked);
    caixas.forEach((c) => { c.checked = algumaDesmarcada; });
  });

  /* ---- service worker ---------------------------------------------------- */
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
    // O SW pede recarga quando serviu uma tela do cache e a rede mostrou que
    // a sessão mudou (ver telaComum em sw.js).
    navigator.serviceWorker.addEventListener("message", (e) => {
      if (e.data?.tipo === "trilhas:recarregar") location.reload();
    });
  }
})();

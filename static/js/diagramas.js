/* Diagramas Mermaid: a biblioteca é pesada e só entra quando a página tem
   diagrama. Renderiza só os visíveis (card escondido renderiza ao aparecer),
   apara o SVG ao desenho real e oferece ampliar em tela cheia quando ele
   precisou encolher para caber. */
(() => {
  const SRC = document.body.dataset.mermaid;
  const sobra = { useMaxWidth: false };
  // Código do diagrama (data-fonte), guardado antes do mermaid trocá-lo pelo
  // SVG. Cards salvos antes guardavam em data-src: lido como reserva. O
  // sanitizador dos cards salvos preserva os dois (trilhas/mdrender.py).
  const fonte = (n) => n.dataset.fonte || n.dataset.src || n.textContent;

  const abrirDiagrama = (svg) => {
    const modal = document.createElement("div");
    modal.className = "diagram-modal";
    modal.innerHTML = '<div class="dm-top"><button type="button" class="dm-close" aria-label="Fechar">'
      + '<svg class="ic-svg" aria-hidden="true"><use href="#i-x"/></svg></button></div>'
      + '<div class="dm-body"></div><p class="dm-hint">Arraste para explorar o diagrama</p>';
    const copia = svg.cloneNode(true);
    copia.removeAttribute("style");
    copia.setAttribute("width", Math.ceil((+svg.dataset.natW || 800) * 1.15));
    copia.setAttribute("height", Math.ceil((+svg.dataset.natH || 500) * 1.15));
    modal.querySelector(".dm-body").appendChild(copia);
    const fechar = () => { modal.remove(); document.removeEventListener("keydown", esc); };
    const esc = (e) => { if (e.key === "Escape") fechar(); };
    modal.querySelector(".dm-close").addEventListener("click", fechar);
    modal.addEventListener("click", (e) => { if (e.target === modal) fechar(); });
    document.addEventListener("keydown", esc);
    document.body.appendChild(modal);
  };

  // O Mermaid desenha o próprio SVG de erro ("Syntax error in text"): não é
  // recado para aluno. Troca por um aviso discreto e deixa o código no console.
  const ajustar = (n) => {
    const svg = n.querySelector("svg");
    if (!svg || svg.querySelector(".error-icon, .error-text")) {
      console.warn("[mermaid] diagrama não renderizado:", fonte(n));
      n.innerHTML = '<span class="mermaid-err-msg">Diagrama indisponível</span>';
      return;
    }
    try {
      const b = svg.getBBox();
      if (!b.width || !b.height) return;
      const w = b.width + 16, h = b.height + 16;
      svg.setAttribute("viewBox", `${b.x - 8} ${b.y - 8} ${w} ${h}`);
      svg.dataset.natW = Math.ceil(w);
      svg.dataset.natH = Math.ceil(h);
      const cs = getComputedStyle(n);
      const util = Math.max(120, (n.clientWidth || 340) - Number.parseFloat(cs.paddingLeft) - Number.parseFloat(cs.paddingRight));
      const escala = Math.min(1, util / w);
      svg.setAttribute("width", Math.floor(w * escala));
      svg.setAttribute("height", Math.floor(h * escala));
      if (escala < 0.85 && !n.querySelector(".mermaid-expand")) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "mermaid-expand";
        btn.setAttribute("aria-label", "Ampliar diagrama");
        btn.innerHTML = '<svg class="ic-svg" aria-hidden="true"><use href="#ic-expand"/></svg>';
        btn.addEventListener("click", () => abrirDiagrama(svg));
        n.appendChild(btn);
      }
    } catch (e) { /* getBBox falha em nó que saiu da tela: fica como veio */ }
  };

  window.__mermaidRefresh = (escopo, forcar) => {
    if (!window.mermaid) return;
    const tema = document.documentElement.dataset.theme || "escuro";
    window.mermaid.initialize({
      startOnLoad: false,
      theme: tema === "escuro" || tema === "preto" ? "dark" : "neutral",
      fontFamily: "'Mona Sans', system-ui, sans-serif",
      themeVariables: { fontSize: "16px" },
      flowchart: sobra, sequence: sobra, timeline: sobra, mindmap: sobra, pie: sobra, journey: sobra, gantt: sobra,
    });
    let nos = Array.from((escopo || document).querySelectorAll(".mermaid"));
    if (!forcar) nos = nos.filter((n) => !("processed" in n.dataset));
    nos = nos.filter((n) => n.offsetParent !== null);
    if (!nos.length) return;
    nos.forEach((n) => { delete n.dataset.processed; n.textContent = fonte(n); });
    window.mermaid.run({ nodes: nos, suppressErrors: true }).then(() => nos.forEach(ajustar)).catch(() => {});
  };

  let promessa = null;
  window.__carregarMermaid = (escopo) => {
    const alvo = escopo || document;
    const diagramas = alvo.querySelectorAll(".mermaid");
    if (!diagramas.length || !SRC) return Promise.resolve(false);
    diagramas.forEach((d) => { d.dataset.fonte = fonte(d); });
    if (window.mermaid) { window.__mermaidRefresh(alvo, true); return Promise.resolve(true); }
    promessa ||= new Promise((ok, falha) => {
      const s = document.createElement("script");
      s.src = SRC;
      s.onload = ok;
      s.onerror = falha;
      document.body.appendChild(s);
    });
    return promessa.then(() => { window.__mermaidRefresh(alvo, true); return true; }).catch(() => false);
  };
  window.__carregarMermaid(document);
})();

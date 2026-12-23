/* Leitor do tópico (12, 13): fatia o conteúdo em cards, monta o card final e
   liga o deck. Antes era script inline no topico.html.

   Fatiamento: se o texto veio com separadores `---`, cada seção é um card;
   senão, corta por título, caixa de destaque, diagrama e tamanho. Num card
   com código, tabela, diagrama ou figura, o texto fica à esquerda e o apoio
   à direita, como no desenho do card. */
(() => {
  const root = document.getElementById("topico-root");
  const src = document.getElementById("md-source");
  if (!root || !src || !window.TrilhasDeck) return;

  const ORCAMENTO = 700; // ~caracteres por card no fatiamento por tamanho
  const APOIO = "pre,.codehilite,table,.mermaid,figure,.ilustracao-ia,img";
  const ehTitulo = (el) => /^H[23]$/.test(el.tagName);
  const peso = (el) => {
    const n = (el.textContent || "").length;
    if (el.matches("pre,.codehilite,table")) return Math.max(n, 380);
    if (el.querySelector?.("img")) return Math.max(n, 320);
    return n;
  };

  const fatiar = (nos, porHr) => {
    const grupos = [];
    let atual = null;
    let secao = "";
    const novo = (kicker) => { atual = { kicker: kicker || "", els: [], w: 0, fechado: false }; grupos.push(atual); };
    // Destaque (aviso, diagrama) abre card próprio, salvo logo após o título;
    // o resto abre card quando não há um aberto ou o orçamento estoura.
    const precisaNovo = (el, destaque) => {
      const ultimo = atual?.els.at(-1);
      const aposTitulo = !!ultimo && ehTitulo(ultimo);
      if (destaque && !(atual && aposTitulo && atual.els.length === 1)) return true;
      return !atual || atual.fechado || (atual.w + peso(el) > ORCAMENTO && !aposTitulo);
    };
    nos.forEach((el) => {
      if (el.tagName === "HR") { el.remove(); atual = null; return; }
      const titulo = ehTitulo(el);
      if (titulo) secao = el.textContent.trim();
      if (porHr) {
        if (!atual) novo(titulo ? "" : secao);
        atual.els.push(el);
        return;
      }
      if (titulo) { novo(""); atual.els.push(el); atual.w = 90; return; }
      const destaque = el.classList.contains("admonition") || el.classList.contains("mermaid");
      if (precisaNovo(el, destaque)) novo(secao);
      atual.els.push(el);
      atual.w += peso(el);
      if (destaque) atual.fechado = true;
    });
    // Junta um resto muito curto ao card anterior (evita card "migalha").
    const resto = grupos.at(-1);
    if (!porHr && grupos.length > 1 && resto.w < 150 && !resto.fechado && !grupos.at(-2).fechado) {
      grupos.at(-2).els.push(...resto.els);
      grupos.pop();
    }
    return grupos.filter((g) => g.els.length);
  };

  const montarCard = (g) => {
    const card = document.createElement("section");
    card.className = "story-card";
    const inner = document.createElement("div");
    inner.className = "sc-in markdown-body";
    if (g.kicker) {
      const k = document.createElement("p");
      k.className = "sc-kicker";
      k.textContent = g.kicker;
      inner.appendChild(k);
    }
    const apoio = g.els.filter((el) => el.matches(APOIO));
    const texto = g.els.filter((el) => !apoio.includes(el));
    if (apoio.length && texto.length) {
      const a = document.createElement("div");
      const b = document.createElement("div");
      a.className = "sc-texto";
      b.className = "sc-apoio";
      texto.forEach((el) => a.appendChild(el));
      apoio.forEach((el) => b.appendChild(el));
      inner.append(a, b);
      card.classList.add("duas");
    } else {
      g.els.forEach((el) => inner.appendChild(el));
    }
    card.appendChild(inner);
    return card;
  };

  const nos = Array.from(src.children);
  const porHr = nos.filter((n) => n.tagName === "HR").length >= 2;
  const cards = fatiar(nos, porHr).map(montarCard);
  cards.forEach((c) => src.appendChild(c));

  const fim = document.getElementById("story-final");
  if (fim) {
    const card = document.createElement("section");
    card.className = "story-card story-card--fim";
    const inner = document.createElement("div");
    inner.className = "sc-in";
    inner.appendChild(fim);
    card.appendChild(inner);
    src.appendChild(card);
  }

  /* ---- salvar o card aberto (marcador na barra) ------------------------- */
  const salvos = new Set((root.dataset.salvos || "").split(",").filter(Boolean).map(Number));
  const botao = root.querySelector(".sc-save");
  const csrf = root.querySelector("[name=csrfmiddlewaretoken]");
  let deck = null;
  const marcar = (i) => {
    if (!botao) return;
    const fimDoTopico = i >= cards.length;
    botao.disabled = fimDoTopico;
    botao.setAttribute("aria-pressed", salvos.has(i) ? "true" : "false");
    botao.setAttribute("aria-label", salvos.has(i) ? "Remover dos salvos" : "Salvar card");
  };
  botao?.addEventListener("click", async () => {
    const i = deck ? deck.index() : 0;
    if (i >= cards.length || !csrf) return;
    botao.disabled = true;
    const corpo = new URLSearchParams({ subtopico: root.dataset.sub, indice: i });
    if (!salvos.has(i)) corpo.set("html", cards[i].querySelector(".sc-in").innerHTML);
    try {
      const r = await fetch(root.dataset.salvarUrl, {
        method: "POST",
        headers: { "X-CSRFToken": csrf.value, "X-Requested-With": "XMLHttpRequest" },
        body: corpo,
      });
      const d = await r.json();
      if (d.salvo) salvos.add(i); else salvos.delete(i);
    } catch (e) { /* sem rede: o estado fica como estava */ }
    marcar(i);
  });

  deck = window.TrilhasDeck(root, {
    posKey: "story-pos-" + root.dataset.sub,
    modeKey: "trilhas-leitura",
    autoKey: "trilhas-autoplay",
    // Diagramas só medem certo quando visíveis: renderiza ao abrir o card.
    onShow: (i, card) => {
      marcar(i);
      window.__mermaidRefresh?.(card);
    },
  });
})();

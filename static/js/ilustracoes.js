/* Ilustrações por IA no leitor (marcador {{ilustracao: …}}).
   - Lugar reservado → imagem: enquanto houver ilustração sendo gerada, pergunta
     o estado ao servidor (polling leve, com espera crescente) e troca o lugar
     reservado pela figura sem recarregar. Reprovada ou com erro: o lugar some.
     Sem nenhum lugar reservado na página, o polling nem começa.
   - Toque na imagem: abre ampliada num <dialog> (foco preso, Esc fecha, botão
     próprio de fechar) e devolve o foco à imagem ao fechar. */
(() => {
  const RESERVA = ".ilustracao-ia--carregando[data-ilustracao]";
  const ESPERA_INICIAL = 3000;
  const ESPERA_MAX = 15000;
  const DESISTE_EM = 30 * 60 * 1000;

  /* ---- ampliar ---------------------------------------------------------- */
  let zoom = null;
  let origem = null;

  function montarZoom() {
    const d = document.createElement("dialog");
    d.className = "ilustracao-zoom";
    d.setAttribute("aria-label", "Ilustração ampliada");
    const fechar = document.createElement("button");
    fechar.type = "button";
    fechar.className = "ilustracao-zoom__fechar";
    fechar.setAttribute("aria-label", "Fechar ilustração ampliada");
    fechar.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#ic-fechar"/></svg>';
    const img = document.createElement("img");
    img.className = "ilustracao-zoom__img";
    const legenda = document.createElement("p");
    legenda.className = "ilustracao-zoom__legenda";
    d.append(fechar, img, legenda);
    fechar.addEventListener("click", () => d.close());
    // Toque fora da imagem (no fundo do próprio dialog) também fecha.
    d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
    // As setas trocariam o card do leitor por trás da imagem ampliada.
    d.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") e.stopPropagation();
    });
    d.addEventListener("close", () => {
      if (origem && origem.isConnected) origem.focus();
      origem = null;
    });
    document.body.appendChild(d);
    return d;
  }

  function abrir(botao) {
    const img = botao.querySelector("img");
    if (!img) return;
    zoom = zoom || montarZoom();
    const grande = zoom.querySelector(".ilustracao-zoom__img");
    grande.src = img.currentSrc || img.src;
    grande.alt = img.alt;
    zoom.querySelector(".ilustracao-zoom__legenda").textContent = img.alt;
    origem = botao;
    zoom.showModal();
    zoom.querySelector(".ilustracao-zoom__fechar").focus();
  }

  function prepararFigura(fig) {
    const img = fig.querySelector("img");
    if (!img || img.closest(".ilustracao-ia__ampliar")) return;
    const botao = document.createElement("button");
    botao.type = "button";
    botao.className = "ilustracao-ia__ampliar";
    botao.setAttribute("aria-label", "Ampliar ilustração: " + (img.alt || ""));
    img.replaceWith(botao);
    botao.appendChild(img);
    botao.addEventListener("click", () => abrir(botao));
  }

  document.querySelectorAll("figure.ilustracao-ia").forEach(prepararFigura);

  /* ---- lugar reservado → imagem ----------------------------------------- */
  function figura(item) {
    const fig = document.createElement("figure");
    fig.className = "ilustracao-ia ilustracao-ia--chegou";
    fig.dataset.ilustracao = item.id;
    const img = document.createElement("img");
    img.src = item.src;
    img.alt = item.legenda;
    if (item.largura) img.width = item.largura;
    if (item.altura) img.height = item.altura;
    const cap = document.createElement("figcaption");
    const selo = document.createElement("small");
    selo.className = "ilustracao-ia__selo";
    selo.textContent = item.selo;
    cap.append(item.legenda + " ", selo);
    fig.append(img, cap);
    return fig;
  }

  function aplicar(dados) {
    const porId = new Map((dados.ilustracoes || []).map((i) => [i.id, i]));
    document.querySelectorAll(RESERVA).forEach((el) => {
      const item = porId.get(el.dataset.ilustracao);
      if (!item || item.status === "ausente") {
        el.remove();
      } else if (item.status === "pronta") {
        const fig = figura(item);
        el.replaceWith(fig);
        prepararFigura(fig);
      }
    });
  }

  const fonte = document.querySelector("[data-ilustracoes-estado]");
  if (!fonte || !document.querySelector(RESERVA)) return;
  const url = fonte.dataset.ilustracoesEstado;
  const inicio = Date.now();
  let espera = ESPERA_INICIAL;

  async function checar() {
    if (!document.hidden) {
      try {
        const r = await fetch(url, {
          headers: { "X-Requested-With": "XMLHttpRequest" },
          cache: "no-store",
        });
        if (r.ok) aplicar(await r.json());
      } catch (e) {
        // Offline ou servidor fora: tenta de novo mais tarde.
      }
    }
    if (!document.querySelector(RESERVA) || Date.now() - inicio > DESISTE_EM) return;
    espera = Math.min(Math.round(espera * 1.4), ESPERA_MAX);
    setTimeout(checar, espera);
  }

  setTimeout(checar, espera);
})();

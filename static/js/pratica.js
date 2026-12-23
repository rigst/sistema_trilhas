/* Exercícios (20) e revisão (25): a resposta vai para o servidor na hora e a
   correção aparece na própria questão. Nos exercícios a pessoa escolhe e
   toca em Responder; na revisão, tocar na alternativa já responde (no
   teclado, as setas só percorrem e o Enter confirma). */
(() => {
  const pagina = document.querySelector("#ex-page, #rev-page");
  if (!pagina) return;
  const csrf = pagina.querySelector("[name=csrfmiddlewaretoken]").value;
  const revisao = pagina.id === "rev-page";
  const numeros = Array.from(document.querySelectorAll(".nq [data-ir]"));
  const questoes = Array.from(pagina.querySelectorAll(".questao"));
  const contador = document.getElementById("rev-count");

  const marca = (alt, classe, texto) => {
    alt.classList.add(classe);
    const b = document.createElement("b");
    b.textContent = texto;
    alt.appendChild(b);
  };
  const corrigir = (card, escolha, d) => {
    card.dataset.answered = "1";
    card.querySelectorAll("input").forEach((i) => { i.disabled = true; });
    card.querySelectorAll("[data-descartar]").forEach((b) => b.remove());
    card.querySelectorAll(".alt").forEach((alt) => {
      alt.removeAttribute("data-descartavel");
      if (alt.dataset.letra === d.gabarito) marca(alt, "ok", revisao ? "Você acertou" : "Certa");
      else if (alt.dataset.letra === escolha && !d.correto) marca(alt, "er", "Sua escolha");
    });
    const why = card.querySelector(".why");
    why.innerHTML = "";
    const h = document.createElement("h2");
    h.textContent = d.correto ? "Correto" : "Não foi dessa vez";
    const corpo = document.createElement("div");
    corpo.className = "markdown-body";
    corpo.innerHTML = d.feedback_html || "";
    why.append(h, corpo);
    if (d.xp_ganho) {
      const xp = document.createElement("p");
      xp.className = "q";
      xp.textContent = `Mais ${d.xp_ganho} XP.`;
      why.appendChild(xp);
    }
    card.querySelector(".js-verify")?.remove();
    const prox = card.querySelector("[data-proxima]");
    if (prox && card !== questoes[questoes.length - 1]) prox.hidden = false;
    const n = numeros[questoes.indexOf(card)];
    n?.classList.add(d.correto ? "ok" : "no");
    if (contador) contador.textContent = pagina.querySelectorAll('.questao[data-answered="1"]').length;
  };

  const enviar = async (card, escolha) => {
    const r = await fetch(card.dataset.url, {
      method: "POST",
      headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" },
      body: new URLSearchParams({ alternativa: escolha }),
    });
    const d = await r.json();
    if (d.erro) throw new Error(d.erro);
    corrigir(card, escolha, d);
  };
  const avisar = (card, texto) => {
    const why = card.querySelector(".why");
    why.textContent = texto;
  };

  questoes.forEach((card) => {
    if (card.dataset.answered === "1") return;
    if (!revisao) {
      const botao = card.querySelector(".js-verify");
      botao?.addEventListener("click", async () => {
        const sel = card.querySelector("input[type=radio]:checked");
        if (!sel) { avisar(card, "Escolha uma alternativa."); return; }
        botao.disabled = true;
        try { await enviar(card, sel.value); } catch (e) { avisar(card, "Falha ao verificar. Tente de novo."); }
        botao.disabled = false;
      });
      return;
    }
    let enviando = false;
    const responder = async (escolha) => {
      if (enviando || card.dataset.answered === "1") return;
      enviando = true;
      try { await enviar(card, escolha); } catch (e) {
        enviando = false;
        card.querySelectorAll("input[type=radio]").forEach((i) => { i.checked = false; });
        avisar(card, "Falha ao enviar. Toque de novo na alternativa.");
      }
    };
    card.querySelectorAll("input[type=radio]").forEach((input) => {
      // detail === 0 é o clique sintético de mover a seleção pelo teclado.
      input.addEventListener("click", (e) => { if (e.detail !== 0) responder(input.value); });
      input.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        const marcado = card.querySelector("input[type=radio]:checked") || input;
        marcado.checked = true;
        responder(marcado.value);
      });
    });
  });
})();

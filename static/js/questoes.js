/* Questões uma por vez (20, 22, 25). Muda só a apresentação: na avaliação
   continua sendo um formulário só, com um envio, e as respostas ficam nos
   próprios campos, então trocar de questão não perde nada. Elas também vão
   para o sessionStorage, para sobreviver a uma recarga sem querer.
   Sem JavaScript, as questões aparecem todas em sequência.

   Descartar alternativa: botão visível em cada uma, e o duplo clique de
   antes continua valendo. */
(() => {
  const caixa = document.querySelector("[data-questoes]");
  if (!caixa) return;
  const questoes = Array.from(caixa.querySelectorAll(".questao"));
  const numeros = Array.from(document.querySelectorAll(".nq [data-ir]"));
  const form = caixa.tagName === "FORM" ? caixa : null;
  const pe = form ? {
    cancelar: form.querySelector("[data-cancelar]"),
    anterior: form.querySelector("[data-anterior]"),
    proxima: form.querySelector("[data-proxima]"),
    enviar: form.querySelector("[data-enviar]"),
  } : null;
  let atual = 0;

  const respondida = (q) => q.dataset.answered === "1" || !!q.querySelector("input:checked");
  const marcarNumeros = () => numeros.forEach((b, j) => {
    if (j === atual) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
    if (form) b.classList.toggle("ok", respondida(questoes[j]));
  });
  const ajustarPe = () => {
    if (!pe) return;
    const ultima = atual === questoes.length - 1;
    pe.cancelar.hidden = atual > 0;
    pe.anterior.hidden = atual === 0;
    pe.proxima.hidden = ultima;
    pe.enviar.hidden = !ultima;
  };
  const ir = (i, rolar = true) => {
    atual = Math.max(0, Math.min(questoes.length - 1, i));
    questoes.forEach((q, j) => {
      q.classList.toggle("atual", j === atual);
      q.querySelectorAll("[data-anterior]").forEach((b) => { b.hidden = atual === 0; });
    });
    marcarNumeros();
    ajustarPe();
    if (rolar) caixa.scrollIntoView({ block: "start" });
  };

  document.addEventListener("click", (e) => {
    const n = e.target.closest("[data-ir]");
    if (n) { ir(Number(n.dataset.ir)); return; }
    if (e.target.closest("[data-anterior]")) ir(atual - 1);
    else if (e.target.closest("[data-proxima]")) ir(atual + 1);
  });

  /* ---- descartar ---------------------------------------------------------- */
  const descartar = (alt) => {
    const input = alt.querySelector("input[type=radio]");
    const botao = alt.querySelector("[data-descartar]");
    if (!input || (input.disabled && !alt.classList.contains("no"))) return;
    const fora = alt.classList.toggle("no");
    if (fora) input.checked = false;
    input.disabled = fora;
    if (botao) {
      const letra = input.value;
      botao.setAttribute("aria-pressed", fora ? "true" : "false");
      botao.setAttribute("aria-label", fora ? `Voltar a considerar a alternativa ${letra}` : `Descartar a alternativa ${letra}`);
      const rotulo = botao.querySelector(".d");
      if (rotulo) rotulo.textContent = fora ? "Desfazer" : "Descartar";
    }
    guardar();
    marcarNumeros();
  };
  caixa.addEventListener("click", (e) => {
    const b = e.target.closest("[data-descartar]");
    if (b) descartar(b.closest(".alt"));
  });
  caixa.addEventListener("dblclick", (e) => {
    const alt = e.target.closest(".alt[data-descartavel]");
    if (!alt || caixa.hasAttribute("data-sem-descarte")) return;
    e.preventDefault();
    descartar(alt);
  });

  /* ---- guardar as respostas (avaliação) ----------------------------------- */
  const chave = form?.dataset.guardar ? "trilhas-" + form.dataset.guardar : "";
  function guardar() {
    if (!chave) return;
    const estado = {
      marcadas: Array.from(form.querySelectorAll("input:checked")).map((i) => [i.name, i.value]),
      fora: Array.from(form.querySelectorAll(".alt.no input")).map((i) => [i.name, i.value]),
    };
    try { sessionStorage.setItem(chave, JSON.stringify(estado)); } catch (e) { /* modo privado */ }
  }
  const restaurar = () => {
    let estado = null;
    try { estado = JSON.parse(sessionStorage.getItem(chave) || "null"); } catch (e) { estado = null; }
    if (!estado) return;
    const achar = ([nome, valor]) => form.querySelector(`input[name="${CSS.escape(nome)}"][value="${CSS.escape(valor)}"]`);
    (estado.fora || []).map(achar).forEach((i) => { if (i) descartar(i.closest(".alt")); });
    (estado.marcadas || []).map(achar).forEach((i) => { if (i) i.checked = true; });
  };
  if (form) {
    restaurar();
    form.addEventListener("change", () => { guardar(); marcarNumeros(); });
    // As questões escondidas não mostram o aviso de "obrigatório": leva a
    // pessoa à primeira sem resposta antes de o navegador reclamar.
    form.addEventListener("submit", (e) => {
      const falta = questoes.findIndex((q) => !respondida(q));
      if (falta >= 0) {
        e.preventDefault();
        ir(falta);
        form.reportValidity();
        return;
      }
      try { sessionStorage.removeItem(chave); } catch (err) { /* modo privado */ }
    });
  }
  // Na prática, abre na primeira ainda sem resposta; na avaliação, na primeira.
  const aberta = questoes.findIndex((q) => !respondida(q));
  ir(!form && aberta >= 0 ? aberta : 0, false);
})();

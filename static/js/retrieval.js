/* Questão de verificação do fim do tópico (14). A escolha já é a resposta:
   o servidor corrige, a alternativa certa fica marcada e a explicação
   aparece. Os botões de seguir esperam a resposta, como antes. */
(() => {
  document.querySelectorAll(".retrieval[data-verificar]").forEach((caixa) => {
    const seguir = caixa.closest(".sc-fim")?.querySelector("[data-apos-resposta]");
    if (caixa.hasAttribute("data-respondida")) return;
    if (seguir) seguir.hidden = true;
    const csrf = document.querySelector("[name=csrfmiddlewaretoken]");
    const marcas = { ok: "Certa", er: "Sua escolha" };
    const marcar = (alt, tipo) => {
      alt.classList.add(tipo);
      const b = document.createElement("b");
      b.textContent = marcas[tipo];
      alt.appendChild(b);
    };
    caixa.querySelectorAll("input[type=radio]").forEach((input) => {
      input.addEventListener("change", async () => {
        caixa.querySelectorAll("input").forEach((i) => { i.disabled = true; });
        try {
          const r = await fetch(caixa.dataset.verificar, {
            method: "POST",
            headers: { "X-CSRFToken": csrf ? csrf.value : "", "X-Requested-With": "XMLHttpRequest" },
            body: new URLSearchParams({ alternativa: input.value }),
          });
          const d = await r.json();
          caixa.querySelectorAll(".alt").forEach((alt) => {
            if (alt.dataset.letra === d.gabarito) marcar(alt, "ok");
            else if (alt.dataset.letra === input.value && !d.correto) marcar(alt, "er");
          });
          caixa.querySelector(".why").innerHTML = d.feedback_html || "";
        } catch (e) { /* falhou: libera o seguir mesmo assim */ }
        if (seguir) seguir.hidden = false;
      });
    });
  });
})();

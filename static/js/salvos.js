/* Salvos (34): Remover tira o card da lista depois que o servidor confirma. */
(() => {
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]")?.value;
  document.querySelectorAll(".js-remover").forEach((btn) => btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      const r = await fetch(btn.dataset.url, {
        method: "POST",
        headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" },
        body: new URLSearchParams({ subtopico: btn.dataset.sub, indice: btn.dataset.indice }),
      });
      const d = await r.json();
      if (d.salvo !== false) { btn.disabled = false; return; }
      const card = btn.closest(".cd");
      const grupo = card.closest(".gp");
      card.remove();
      if (grupo && !grupo.querySelector(".cd")) grupo.remove();
    } catch (e) {
      // Rede caiu: o card fica e o botão volta a valer.
      console.warn("[salvos] falhou ao remover:", e);
      btn.disabled = false;
    }
  }));
})();

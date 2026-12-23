/* Painel: busca nas trilhas e o "Para lembrar hoje".

   Os cards de revisão aparecem um por vez ("1 de 3"); respondido um, o botão
   Próxima mostra o seguinte. Questão objetiva: a escolha já é a resposta e
   reagenda a revisão (acertou = lembrou bem, errou = precisa rever). Card de
   recordação livre: vira, e a pessoa diz se lembrou. */
(() => {
  const busca = document.getElementById("trilha-search");
  if (busca) {
    const vazio = document.getElementById("trilha-search-empty");
    const linhas = Array.from(document.querySelectorAll(".tr[data-search]"));
    const pasta = document.querySelector(".dz");
    busca.addEventListener("input", () => {
      const q = busca.value.trim().toLowerCase();
      let visiveis = 0;
      linhas.forEach((l) => {
        l.hidden = !!q && !(l.dataset.search || "").includes(q);
        if (!l.hidden) visiveis++;
      });
      if (pasta && q && pasta.querySelector(".tr:not([hidden])")) pasta.open = true;
      if (vazio) vazio.hidden = visiveis !== 0;
    });
  }

  const feed = document.getElementById("feed-hoje");
  const cards = feed ? Array.from(feed.querySelectorAll(".flashcard")) : [];
  if (!cards.length) return;
  const csrf = feed.querySelector("[name=csrfmiddlewaretoken]");
  const contador = feed.querySelector("[data-contador]");

  const mostrar = (i) => {
    cards.forEach((c, j) => { c.hidden = j !== i; });
    if (contador) contador.textContent = `${i + 1} de ${cards.length}`;
  };
  mostrar(0);

  const reagendar = async (card, resposta) => {
    const corpo = new URLSearchParams({ resposta });
    try {
      const r = await fetch(card.dataset.url, {
        method: "POST",
        headers: { "X-CSRFToken": csrf.value, "X-Requested-With": "XMLHttpRequest" },
        body: corpo,
      });
      const d = await r.json();
      if (!d.ok) return false;
      const feito = card.querySelector(".fc-feito");
      const dias = d.proxima_em_dias;
      const unidade = dias > 1 ? "dias" : "dia";
      feito.textContent = resposta === "lembrei"
        ? `Próxima revisão em ${dias} ${unidade}.`
        : "Anotado. Este nível volta amanhã para reforçar.";
      feito.hidden = false;
      const prox = card.querySelector(".fc-proxima");
      const i = cards.indexOf(card);
      if (prox && i < cards.length - 1) {
        prox.hidden = false;
        prox.addEventListener("click", () => mostrar(i + 1), { once: true });
      }
      return true;
    } catch (e) {
      // Rede ou resposta inválida: quem chamou reabilita os botões.
      console.warn("[revisão] falhou ao reagendar:", e);
      return false;
    }
  };

  const responder = (card, opcao) => {
    if (card.classList.contains("virado")) return;
    card.classList.add("virado");
    const certa = (card.dataset.gabarito || "").toUpperCase();
    const acertou = opcao.dataset.letra === certa;
    card.querySelectorAll(".op").forEach((o) => {
      o.disabled = true;
      if (o.dataset.letra === certa) o.classList.add("certa");
    });
    if (!acertou) opcao.classList.add("errada");
    const res = card.querySelector(".fc-resultado");
    if (res) res.textContent = acertou ? "Acertou." : `Não foi dessa vez. A certa é a ${certa}.`;
    card.querySelector(".vr").hidden = false;
    void reagendar(card, acertou ? "lembrei" : "rever");
  };

  cards.forEach((card) => {
    card.querySelectorAll(".op").forEach((o) => o.addEventListener("click", () => responder(card, o)));
    const virar = card.querySelector(".fc-virar");
    virar?.addEventListener("click", () => {
      card.querySelector(".vr").hidden = false;
      virar.remove();
    });
    card.querySelectorAll(".fc-btn").forEach((btn) => btn.addEventListener("click", async () => {
      const botoes = card.querySelectorAll(".fc-btn");
      botoes.forEach((b) => { b.disabled = true; });
      if (!(await reagendar(card, btn.dataset.resposta))) botoes.forEach((b) => { b.disabled = false; });
    }));
  });
})();

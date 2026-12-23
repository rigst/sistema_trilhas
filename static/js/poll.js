/* Telas de espera: a cada 3 s pergunta o status da geração e recarrega a
   página quando ele sai do estado em que a página foi desenhada. */
(() => {
  const alvo = document.querySelector("[data-poll]");
  if (!alvo) return;
  const url = alvo.dataset.poll;
  const inicial = alvo.dataset.pollStatus;
  const tick = async () => {
    try {
      const r = await fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" } });
      const d = await r.json();
      if (d.status !== inicial) { location.reload(); return; }
    } catch (e) { /* rede oscilou: tenta de novo */ }
    setTimeout(tick, 3000);
  };
  setTimeout(tick, 3000);
})();

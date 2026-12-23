/* Vídeo do nível sendo gerado (11): etapa, barra e estimativa. Quando o
   status sai de "gerando", recarrega para mostrar o player ou o erro. */
(() => {
  const caixa = document.getElementById("video-box");
  if (!caixa) return;
  const barra = document.getElementById("tv-bar");
  const pct = document.getElementById("tv-pct");
  const etapa = document.getElementById("tv-etapa");
  const decorrido = document.getElementById("tv-decorrido");
  const restante = document.getElementById("tv-restante");

  // Arredonda para uma unidade legível: ninguém precisa de "4 min e 37 s".
  const duracao = (s) => {
    if (s < 60) return `${Math.max(1, Math.round(s))} s`;
    const min = Math.round(s / 60);
    return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`;
  };

  const pintar = (d) => {
    if (typeof d.progresso_pct === "number") {
      barra.value = d.progresso_pct;
      pct.textContent = d.progresso_pct + "%";
    }
    if (d.etapa) etapa.textContent = d.etapa;
    decorrido.textContent = d.decorrido_seg ? `${duracao(d.decorrido_seg)} decorridos` : "";
    restante.textContent = d.restante_seg === null || d.restante_seg === undefined
      ? "calculando o tempo restante"
      : `faltam uns ${duracao(d.restante_seg)}`;
  };

  const tick = async () => {
    try {
      const r = await fetch(caixa.dataset.poll, { headers: { "X-Requested-With": "XMLHttpRequest" } });
      const d = await r.json();
      if (d.status !== "gerando") { location.reload(); return; }
      pintar(d);
    } catch (e) { /* rede oscilou: tenta de novo no próximo ciclo */ }
    setTimeout(tick, 5000);
  };
  void tick();
})();

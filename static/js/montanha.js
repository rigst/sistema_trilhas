/* Ao concluir um tópico ou nível, o amarelo da trilha avança do ponto antigo
   ao novo em 600 ms, ease-out, uma vez. O ponto antigo é o da última visita,
   guardado no localStorage por trilha ou nível. Sem movimento
   (prefers-reduced-motion), nada se move: a posição só é registrada. */
(() => {
  const semMovimento = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const ler = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const gravar = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* modo privado */ } };

  document.querySelectorAll("[data-montanha]").forEach((cena) => {
    const chave = "trilhas-pos-" + cena.dataset.montanha;
    const agora = Number.parseFloat(cena.dataset.pos);
    const inicio = Number.parseFloat(cena.dataset.inicio) || 0;
    const antes = Number.parseFloat(ler(chave));
    gravar(chave, String(agora));
    if (semMovimento || Number.isNaN(antes) || Number.isNaN(agora) || antes >= agora || agora <= inicio) return;
    // O caminho amarelo tem pathLength=1: "f 1" mostra só a fração f dele.
    const de = Math.max(0, (antes - inicio) / (agora - inicio));
    cena.querySelectorAll("path.andou").forEach((p) => {
      p.animate(
        [{ strokeDasharray: `${de} 1` }, { strokeDasharray: "1 0" }],
        { duration: 600, easing: "ease-out" },
      );
    });
  });
})();

/* Tema e tamanho do texto salvos, aplicados antes da primeira pintura (por
   isso este arquivo vem no <head>, sem defer). As chaves são as de sempre:
   `trilhas-theme` (escuro, claro, papel, preto) e `trilhas-fscale`. */
(() => {
  // Com JS, o leitor e as questões mostram um card ou uma questão por vez.
  document.documentElement.classList.add("js");
  const TEMAS = ["escuro", "claro", "papel", "preto"];
  try {
    const t = localStorage.getItem("trilhas-theme");
    if (TEMAS.includes(t)) document.documentElement.dataset.theme = t;
    const f = Number.parseFloat(localStorage.getItem("trilhas-fscale"));
    if (f >= 0.9 && f <= 1.6) document.documentElement.style.setProperty("--fscale", String(f));
  } catch (e) {
    /* sem localStorage (modo privado): fica o tema escuro, o padrão */
  }
})();

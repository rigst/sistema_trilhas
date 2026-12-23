/* Conteúdo em Markdown (tópico, chat, salvos, questões): botão Copiar nos
   blocos de código, quiz que esconde a resposta, rótulo de coluna nas tabelas
   (modo empilhado do celular) e diagramas Mermaid.

   Expõe window.__armarCopiar, __mermaidRefresh e __carregarMermaid porque o
   chat injeta conteúdo depois do load e precisa do mesmo tratamento. */
(() => {
  const copiar = (btn, codigo) => {
    navigator.clipboard.writeText(codigo).then(() => {
      btn.textContent = "Copiado";
      setTimeout(() => { btn.textContent = "Copiar"; }, 1500);
    }).catch(() => { /* sem permissão de área de transferência: nada a fazer */ });
  };

  window.__armarCopiar = (escopo) => {
    const raiz = escopo || document;
    const alvo = raiz === document ? ".markdown-body .codehilite" : ".codehilite";
    raiz.querySelectorAll(alvo).forEach((bloco) => {
      if (bloco.querySelector(".copy-btn")) return;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "copy-btn";
      btn.textContent = "Copiar";
      btn.addEventListener("click", () => {
        copiar(btn, bloco.querySelector("pre")?.innerText || bloco.innerText);
      });
      bloco.appendChild(btn);
    });
  };
  window.__armarCopiar(document);

  // Caixas "!!! quiz": a resposta fica oculta até o aluno pedir para ver.
  document.querySelectorAll(".markdown-body .admonition.quiz").forEach((caixa) => {
    if (caixa.querySelector(".quiz-reveal")) return;
    const titulo = caixa.querySelector(".admonition-title");
    const resto = Array.from(caixa.children).filter((el) => el !== titulo);
    if (!titulo || !resto.length) return;
    const corpo = document.createElement("div");
    corpo.className = "quiz-body";
    resto.forEach((el) => corpo.appendChild(el));
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "quiz-reveal btn2";
    btn.textContent = "Pensou? Toque para ver a resposta";
    btn.addEventListener("click", () => { caixa.classList.add("revelado"); btn.remove(); });
    caixa.appendChild(btn);
    caixa.appendChild(corpo);
  });

  // Tabelas: cada célula ganha o rótulo da coluna, para o modo empilhado.
  const rotulosDa = (tabela) => {
    const cab = Array.from(tabela.querySelectorAll("thead th")).map((th) => th.textContent.trim()).filter(Boolean);
    if (cab.length) return { rotulos: cab, pular: null };
    const primeira = tabela.querySelector("tbody tr") || tabela.querySelector("tr");
    const rotulos = Array.from(primeira?.children || []).map((c) => c.textContent.trim()).filter(Boolean);
    return { rotulos, pular: primeira };
  };
  document.querySelectorAll(".markdown-body table").forEach((tabela) => {
    const { rotulos, pular } = rotulosDa(tabela);
    if (!rotulos.length) return;
    tabela.querySelectorAll("tbody tr").forEach((tr) => {
      if (tr === pular) return;
      Array.from(tr.children).forEach((td, i) => { if (rotulos[i]) td.dataset.label = rotulos[i]; });
    });
  });
})();

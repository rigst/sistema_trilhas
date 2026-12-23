/* Ações de formulário que antes eram atributos inline (onclick/onsubmit).
   A CSP do app só executa script do próprio domínio ou com nonce, e atributo
   de evento não aceita nonce: por isso o comportamento vem daqui, por delegação.

   - form[data-confirmar]: pede confirmação antes de enviar.
   - [data-recarregar]: recarrega a página (tela offline).

   Renomear e excluir trilha usam os diálogos da própria página (base.js). */
(() => {
  document.addEventListener("submit", (e) => {
    const form = e.target.closest("form[data-confirmar]");
    if (form && !globalThis.confirm(form.dataset.confirmar)) e.preventDefault();
  });

  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-recarregar]")) globalThis.location.reload();
  });
})();

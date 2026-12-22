"""Prompt final enviado ao gerador, a partir da descrição do autor.

Funções puras: o mesmo pedido sempre vira o mesmo texto, e o hash desse texto
é a chave do cache (Ilustracao.prompt_hash). Mudar o estilo exige subir
ESTILO_VERSAO, senão imagens no estilo antigo continuariam saindo do cache.
"""

from __future__ import annotations

import hashlib

ESTILO_VERSAO = 1
ASPECTO = "4:5"
MAX_DESCRICAO = 600
MAX_LEGENDA = 200

ESTILO = (
    "Ilustração didática para um card de celular, na proporção vertical 4:5.\n"
    "Estilo: fundo neutro e limpo (branco ou cinza bem claro), luz natural de dia, "
    "suave e uniforme, cores fiéis. Quando o assunto for técnica manual (pintura, "
    "desenho, artesanato, culinária), mostre o material real fotografado de cima, "
    "sobre a mesa, como numa foto de estúdio: papel, tinta, pincel e mãos reais, "
    "não um desenho vetorial.\n"
    "Composição: um assunto principal, sem elementos decorativos que distraiam; "
    "em comparações (certo x errado, antes x depois, A + B = C) e passo a passo, "
    "painéis do mesmo tamanho, alinhados e na ordem de leitura.\n"
    "Texto dentro da imagem: o mínimo possível, só rótulos curtos (uma a três "
    "palavras), em português do Brasil, com grafia e acentuação corretas, letra "
    "legível. Nada de parágrafos, nada de texto em outro idioma.\n"
    "Objetos de cena (pincéis, tubos, potes, ferramentas) sem marca, rótulo nem "
    "letra impressa: lisos ou de cor única. Os únicos textos da imagem são os "
    "rótulos didáticos.\n"
    "Proibido: marca d'água, logotipo, assinatura, moldura, borda e interface de "
    "aplicativo."
)


def normalizar(texto, limite):
    """Espaços colapsados e corte no limite (a descrição vem da IA, sem teto)."""
    return " ".join((texto or "").split())[:limite]


def montar_prompt(descricao: str, legenda: str = "") -> str:
    """Prompt base, estável: é dele que sai o hash do cache."""
    descricao = normalizar(descricao, MAX_DESCRICAO)
    legenda = normalizar(legenda, MAX_LEGENDA)
    partes = [ESTILO, "", f"O que a imagem deve mostrar: {descricao}"]
    if legenda:
        partes.append(f"Legenda que acompanha a imagem (ela precisa mostrar isto): {legenda}")
    return "\n".join(partes)


def prompt_com_correcoes(prompt_base: str, problemas) -> str:
    """Prompt da regeração: o base mais os problemas que a auditoria apontou."""
    itens = [normalizar(p, 300) for p in problemas or [] if normalizar(p, 300)]
    if not itens:
        return prompt_base
    lista = "\n".join(f"- {p}" for p in itens[:8])
    return (
        f"{prompt_base}\n\n"
        "Uma versão anterior desta imagem foi reprovada na revisão pelos problemas "
        f"abaixo. Corrija todos eles:\n{lista}"
    )


def hash_prompt(prompt_final: str) -> str:
    chave = f"v{ESTILO_VERSAO}|{ASPECTO}|{prompt_final}"
    return hashlib.sha256(chave.encode()).hexdigest()

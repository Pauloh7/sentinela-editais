"""Imprime, em Markdown, qual regra pegou cada mutação dos testes.

Uso: ``python scripts/tabela_mutacoes.py`` na raiz do projeto.
"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "tests")]

from conftest import como_pagina_unica, ler_fixture, ler_fixture_bytes, verificar_uma_pagina  # noqa: E402
from sentinela.instar import ErroEstrutura  # noqa: E402
from sentinela.modelos import Veredito  # noqa: E402
from test_mutacao import MUTACOES_PAGINA, MUTACOES_VAZIO, _vazio  # noqa: E402


def _regras(html: str, csv: bytes | None) -> tuple[str, str]:
    """Roda a verificação e resume o resultado.

    Args:
        html: Página mutada.
        csv: CSV mutado, ou ``None``.

    Returns:
        O veredito e as regras que acusaram, separadas por vírgula.
    """
    try:
        resultado = verificar_uma_pagina(html, csv)
    except ErroEstrutura as erro:
        return "erro", f"estrutura ({erro})"
    regras = sorted({a.regra for a in resultado.achados if a.gravidade != Veredito.OK})
    return resultado.veredito.value, ", ".join(regras)


def main() -> None:
    """Imprime a tabela."""
    pagina = como_pagina_unica(ler_fixture("andradina_p1.html"))
    csv = ler_fixture_bytes("andradina_p1.csv")
    cabecalho = csv.splitlines(keepends=True)[0]
    print("| Mutação | Veredito | Regras que acusaram |")
    print("|---|---|---|")
    for nome, mutacao in MUTACOES_PAGINA.items():
        veredito, regras = _regras(*mutacao(pagina, csv))
        print(f"| {nome} | {veredito} | {regras} |")
    for nome, mutacao in MUTACOES_VAZIO.items():
        veredito, regras = _regras(mutacao(_vazio()), cabecalho)
        print(f"| página vazia: {nome} | {veredito} | {regras} |")


if __name__ == "__main__":
    main()

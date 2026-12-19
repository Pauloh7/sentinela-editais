"""Confere se a tabela recebida na entrada padrão aparece, igual e inteira, num README.

Uso: ``python scripts/tabela_mutacoes.py --en | python scripts/confere_tabela.py README.md``. Sai com erro quando
o README não traz a tabela que o script gera hoje, para que a tabela publicada não fique para trás dos testes.
"""

from __future__ import annotations

import sys
from pathlib import Path


def main(readme: Path) -> None:
    """Compara a tabela da entrada padrão com o README.

    Args:
        readme: Arquivo Markdown que deve conter a tabela.
    """
    tabela = sys.stdin.read().replace("\r\n", "\n").strip()
    texto = readme.read_text(encoding="utf-8").replace("\r\n", "\n")
    if not tabela:
        sys.exit("tabela vazia na entrada")
    if tabela not in texto:
        sys.exit(f"{readme}: a tabela não confere com a saída do script")
    print(f"{readme}: tabela confere ({len(tabela.splitlines())} linhas)")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

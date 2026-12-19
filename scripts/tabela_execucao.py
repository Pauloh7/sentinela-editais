"""Imprime, em Markdown, o resumo de uma execução gravada.

Uso: ``python scripts/tabela_execucao.py data/execucoes/<data-hora>/resultado.json``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinela.painel import resumo_cruzamento  # noqa: E402
from sentinela.pncp import PREFIXOS_COMPETITIVOS  # noqa: E402


def _par(par: list[int] | None) -> str:
    """Formata ``[número, ano]`` como ``número/ano``.

    Args:
        par: Par gravado no JSON, ou ``None``.

    Returns:
        O texto, ou travessão quando não há par.
    """
    return "—" if not par else f"{par[0]}/{par[1]}"


def _pncp(cruzamento: dict | None) -> str:
    """Resume o cruzamento com o PNCP de uma cidade.

    Args:
        cruzamento: Bloco ``pncp`` do resultado, ou ``None``.

    Returns:
        Texto curto para a célula da tabela.
    """
    if cruzamento is None:
        return "sem CNPJ"
    if cruzamento["falhas"]:
        return f"falhou ({len(cruzamento['falhas'])} consultas)"
    return "; ".join(resumo_cruzamento(cruzamento))


def main(caminho: Path) -> None:
    """Imprime a tabela de cidades e a lista de achados.

    Args:
        caminho: Arquivo ``resultado.json`` da execução.
    """
    execucao = json.loads(caminho.read_text(encoding="utf-8"))
    print("| Cidade | Veredito | Total no portal | Extraídos | PNCP (60 dias) |")
    print("|---|---|---|---|---|")
    for cidade in execucao["cidades"]:
        print(
            f"| {cidade['cidade']} | `{cidade['veredito']}` | {cidade['total_informado']} | "
            f"{cidade['qtde_extraida']} | {_pncp(cidade.get('pncp'))} |"
        )
    print()
    for cidade in execucao["cidades"]:
        for achado in cidade["achados"]:
            print(f"- **{cidade['cidade']}** ({achado['gravidade']}, {achado['regra']}): {achado['detalhe']}")
        cruzamento = cidade.get("pncp") or {}
        for compra in cruzamento.get("ausentes", []):
            if compra["modalidade"].startswith(PREFIXOS_COMPETITIVOS):
                print(
                    f"- **{cidade['cidade']}** (PNCP): {compra['modalidade']} {_par(compra['numero'])}, "
                    f"processo {compra.get('processo_texto') or _par(compra['processo'])}, "
                    f"publicado em {compra['data_publicacao'][:10]}, "
                    f"não está na listagem do portal"
                )


if __name__ == "__main__":
    main(Path(sys.argv[1]))

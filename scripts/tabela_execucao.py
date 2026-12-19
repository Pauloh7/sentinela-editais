"""Imprime, em Markdown, o resumo de uma execução gravada.

Uso: ``python scripts/tabela_execucao.py data/execucoes/<data-hora>/resultado.json [--en]``. Com ``--en``, sai só a
tabela, em inglês, como no README; a lista de achados fica de fora porque o detalhe de cada um é texto livre em
português.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts")]

import traducao  # noqa: E402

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


def _pncp(cruzamento: dict | None, em_ingles: bool) -> str:
    """Resume o cruzamento com o PNCP de uma cidade.

    Args:
        cruzamento: Bloco ``pncp`` do resultado, ou ``None``.
        em_ingles: Traduz o texto (``scripts/traducao.py``).

    Returns:
        Texto curto para a célula da tabela.
    """
    if cruzamento is None:
        return "no CNPJ" if em_ingles else "sem CNPJ"
    if cruzamento["falhas"]:
        qtde = len(cruzamento["falhas"])
        return f"failed ({qtde} queries)" if em_ingles else f"falhou ({qtde} consultas)"
    grupos = resumo_cruzamento(cruzamento)
    return "; ".join(traducao.grupo_pncp(g) for g in grupos) if em_ingles else "; ".join(grupos)


def main(caminho: Path, em_ingles: bool) -> None:
    """Imprime a tabela de cidades e, em português, a lista de achados.

    Args:
        caminho: Arquivo ``resultado.json`` da execução.
        em_ingles: Imprime só a tabela, em inglês.
    """
    execucao = json.loads(caminho.read_text(encoding="utf-8"))
    if em_ingles:
        print("| City | Verdict | Total on the portal | Extracted | PNCP (60 days) |")
    else:
        print("| Cidade | Veredito | Total no portal | Extraídos | PNCP (60 dias) |")
    print("|---|---|---|---|---|")
    for cidade in execucao["cidades"]:
        print(
            f"| {cidade['cidade']} | `{cidade['veredito']}` | {cidade['total_informado']} | "
            f"{cidade['qtde_extraida']} | {_pncp(cidade.get('pncp'), em_ingles)} |"
        )
    if em_ingles:
        return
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
    main(Path(sys.argv[1]), "--en" in sys.argv[2:])

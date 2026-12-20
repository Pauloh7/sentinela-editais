"""Resume uma execução para o GitHub Actions e falha quando alguma cidade não saiu como certa.

Uso: ``python scripts/conferir_vereditos.py data/execucoes/<data-hora>/resultado.json``.

Imprime o veredito e o status do PNCP de cada cidade. Cidade com ``erro`` ou ``suspeito`` vira uma anotação de
erro do Actions e faz o script sair com 1, para que a execução agendada fique vermelha e o GitHub avise. Falha
do PNCP vira só aviso, porque o PNCP não entra no veredito da coleta, até ``LIMITE_FALHAS_PNCP`` execuções seguidas
na mesma cidade: a partir daí vira erro, para a falha não passar despercebida.

Com a variável ``GITHUB_STEP_SUMMARY`` (que o Actions define), grava também uma tabela no resumo da execução.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinela.executar import texto_custo_pncp  # noqa: E402
from sentinela.novidades import resumo as resumo_novidades  # noqa: E402
from sentinela.painel import situacao_pncp  # noqa: E402

CERTOS = ("ok", "vazio_confirmado")
LIMITE_FALHAS_PNCP = 3
"""Execuções seguidas com o PNCP falhando numa cidade a partir das quais a falha deixa a execução vermelha."""


def _celula(valor: Any) -> str:
    """Escapa um valor para uma célula de tabela em Markdown.

    Args:
        valor: Qualquer valor; ``None`` vira travessão.

    Returns:
        O texto, sem quebra de linha e com ``|`` escapado.
    """
    return "—" if valor is None else str(valor).replace("|", "\\|").replace("\n", " ")


def tabela_resumo(execucao: dict[str, Any]) -> str:
    """Tabela em Markdown com cada cidade: veredito, totais, PNCP, custo do PNCP e novidades.

    Args:
        execucao: Conteúdo do ``resultado.json``.

    Returns:
        O Markdown, com título.
    """
    consultado = execucao.get("janela_pncp") is not None
    linhas = [
        f"## Coleta {execucao['execucao']}",
        "",
        "| Cidade | Veredito | Total no portal | Extraídos | PNCP | Consultas ao PNCP | Novidades |",
        "|---|---|--:|--:|---|---|---|",
    ]
    for cidade in execucao["cidades"]:
        pncp = situacao_pncp(cidade.get("pncp"), consultado)
        seguidas = cidade.get("pncp_falhas_seguidas") or 0
        if seguidas > 1:
            pncp += f" ({seguidas} execuções seguidas)"
        custo = texto_custo_pncp(cidade.get("pncp_consultas")) if cidade.get("pncp") is not None else None
        novidades = resumo_novidades(cidade["novidades"]) if cidade.get("novidades") else None
        celulas = (
            cidade["cidade"], cidade["veredito"], cidade.get("total_informado"), cidade.get("qtde_extraida"),
            pncp, custo, novidades,
        )
        linhas.append("| " + " | ".join(_celula(c) for c in celulas) + " |")
    return "\n".join(linhas) + "\n"


def main(caminho: Path) -> None:
    """Imprime o resumo, grava a tabela no resumo do Actions e sai com 1 se algo pede atenção.

    Args:
        caminho: Arquivo ``resultado.json`` da execução.
    """
    execucao = json.loads(caminho.read_text(encoding="utf-8"))
    consultado = execucao.get("janela_pncp") is not None
    incertas = pncp_parado = 0
    for cidade in execucao["cidades"]:
        nome, veredito = cidade["cidade"], cidade["veredito"]
        situacao = situacao_pncp(cidade.get("pncp"), consultado)
        print(f"{nome}: {veredito}; PNCP: {situacao}")
        if veredito not in CERTOS:
            incertas += 1
            regras = sorted({a["regra"] for a in cidade["achados"] if a["gravidade"] != "ok"})
            print(f"::error title={nome}::veredito {veredito} (regras: {', '.join(regras) or 'nenhuma'})")
        seguidas = cidade.get("pncp_falhas_seguidas") or 0
        if seguidas >= LIMITE_FALHAS_PNCP:
            pncp_parado += 1
            print(f"::error title={nome}::PNCP falhou em {seguidas} execuções seguidas ({situacao})")
        elif situacao.startswith("falhou"):
            print(f"::warning title={nome}::PNCP {situacao}")
    resumo_actions = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo_actions:
        with open(resumo_actions, "a", encoding="utf-8") as saida:
            saida.write(tabela_resumo(execucao))
    total = len(execucao["cidades"])
    print(f"{total - incertas} de {total} cidades saíram como certas")
    if pncp_parado:
        print(f"{pncp_parado} cidade(s) com o PNCP falhando há {LIMITE_FALHAS_PNCP} execuções ou mais")
    sys.exit(1 if incertas or pncp_parado else 0)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

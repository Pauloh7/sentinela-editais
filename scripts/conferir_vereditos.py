"""Resume uma execução para o GitHub Actions e falha quando alguma cidade não saiu como certa.

Uso: ``python scripts/conferir_vereditos.py data/execucoes/<data-hora>/resultado.json``.

Imprime o veredito e o status do PNCP de cada cidade. Cidade com ``erro`` ou ``suspeito`` vira uma anotação de
erro do Actions e faz o script sair com 1, para que a execução agendada fique vermelha e o GitHub avise. Falha
do PNCP vira só aviso: o PNCP não entra no veredito da coleta.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinela.painel import situacao_pncp  # noqa: E402

CERTOS = ("ok", "vazio_confirmado")


def main(caminho: Path) -> None:
    """Imprime o resumo e sai com 1 se alguma cidade não saiu como certa.

    Args:
        caminho: Arquivo ``resultado.json`` da execução.
    """
    execucao = json.loads(caminho.read_text(encoding="utf-8"))
    consultado = execucao.get("janela_pncp") is not None
    incertas = 0
    for cidade in execucao["cidades"]:
        nome, veredito = cidade["cidade"], cidade["veredito"]
        situacao = situacao_pncp(cidade.get("pncp"), consultado)
        print(f"{nome}: {veredito}; PNCP: {situacao}")
        if veredito not in CERTOS:
            incertas += 1
            regras = sorted({a["regra"] for a in cidade["achados"] if a["gravidade"] != "ok"})
            print(f"::error title={nome}::veredito {veredito} (regras: {', '.join(regras) or 'nenhuma'})")
        if situacao.startswith("falhou"):
            print(f"::warning title={nome}::PNCP {situacao}")
    total = len(execucao["cidades"])
    print(f"{total - incertas} de {total} cidades saíram como certas")
    sys.exit(1 if incertas else 0)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

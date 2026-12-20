"""Lista as prefeituras com portal Instar a partir dos raspadores do Querido Diário.

O Querido Diário (okfn-brasil/querido-diario) tem um raspador por município; os que herdam de ``BaseInstarSpider``
leem o diário oficial num portal Instar e trazem o código IBGE (``TERRITORY_ID``) e o endereço (``base_url``). O
script acha esses arquivos pela busca de código do GitHub, que exige token, e grava o arquivo de candidatas do
comando ``candidatas``. O módulo de editais não é conferido aqui: é o que o comando ``candidatas`` testa.

Uso::

    GITHUB_TOKEN=$(gh auth token) python scripts/candidatas_querido_diario.py candidatas.yaml
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

REPOSITORIO = "okfn-brasil/querido-diario"
BUSCA = f"BaseInstarSpider repo:{REPOSITORIO} language:Python"
URL_BRUTA = f"https://raw.githubusercontent.com/{REPOSITORIO}/main/{{caminho}}"
_TERRITORIO = re.compile(r"""TERRITORY_ID\s*=\s*["'](\d{7})["']""")
_BASE_URL = re.compile(r"""base_url\s*=\s*["']([^"']+)["']""")


def caminhos_instar(cliente: httpx.Client) -> list[str]:
    """Caminhos dos raspadores que citam ``BaseInstarSpider``, sem a própria classe base.

    Args:
        cliente: Cliente HTTP com o token do GitHub.

    Returns:
        Os caminhos, em ordem alfabética.

    Raises:
        httpx.HTTPError: Em falha da API.
        RuntimeError: Se a busca devolveu menos itens do que o total que ela informa.
    """
    caminhos: set[str] = set()
    total = None
    pagina = 1
    while total is None or len(caminhos) < total:
        resposta = cliente.get(
            "https://api.github.com/search/code", params={"q": BUSCA, "per_page": 100, "page": pagina}
        )
        resposta.raise_for_status()
        dados = resposta.json()
        total = dados["total_count"]
        novos = {item["path"] for item in dados["items"]}
        if not novos:
            break
        caminhos |= novos
        pagina += 1
        time.sleep(2)
    if len(caminhos) < (total or 0):
        raise RuntimeError(f"a busca informa {total} arquivos e devolveu {len(caminhos)}")
    return sorted(c for c in caminhos if not c.endswith("/base/instar.py"))


def candidata(conteudo: str, caminho: str) -> dict[str, str] | None:
    """Código IBGE e host de um raspador.

    Args:
        conteudo: Código do raspador.
        caminho: Caminho do arquivo no repositório, guardado como origem.

    Returns:
        ``{host, ibge, origem}``, ou ``None`` se o arquivo não tem exatamente um de cada.
    """
    territorios, urls = _TERRITORIO.findall(conteudo), _BASE_URL.findall(conteudo)
    if len(territorios) != 1 or len(urls) != 1:
        return None
    partes = urlsplit(urls[0])
    return {"host": f"{partes.scheme}://{partes.netloc}", "ibge": territorios[0], "origem": caminho}


def main() -> None:
    """Grava o arquivo de candidatas no caminho dado na linha de comando."""
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("defina GITHUB_TOKEN (a busca de código do GitHub exige autenticação)")
    destino = Path(sys.argv[1])
    candidatas: list[dict[str, str]] = []
    ignorados: list[str] = []
    with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=60) as api:
        caminhos = caminhos_instar(api)
    with httpx.Client(timeout=60) as bruto:
        for caminho in caminhos:
            resposta = bruto.get(URL_BRUTA.format(caminho=caminho))
            resposta.raise_for_status()
            achada = candidata(resposta.text, caminho)
            if achada is None:
                ignorados.append(caminho)
            else:
                candidatas.append(achada)
    destino.write_text(
        f"# Raspadores Instar do Querido Diário ({REPOSITORIO}, ramo main), lidos por "
        "scripts/candidatas_querido_diario.py.\n"
        + yaml.safe_dump({"candidatas": candidatas}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    print(f"{len(candidatas)} candidatas em {destino}; {len(ignorados)} arquivos sem um TERRITORY_ID e um base_url")
    for caminho in ignorados:
        print(f"  {caminho}")


if __name__ == "__main__":
    main()

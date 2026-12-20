"""Página com todos os editais da base."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

import pytest

from sentinela.lista import COLUNAS, COLUNAS_CSV, data_iso, gerar_lista
from sentinela.novidades import gravar_base


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("25/08/2025 às 16h30", "2025-08-25 16:30"),
        ("09/04/2026", "2026-04-09 00:00"),
        (" 01/12/2026 às 09h05 ", "2026-12-01 09:05"),
        ("-", None),
        ("2026-12-01", None),
        (None, None),
    ],
)
def test_data_iso(texto: str | None, esperado: str | None) -> None:
    """Datas do portal viram texto que ordena; formato desconhecido fica sem data, sem inventar."""
    assert data_iso(texto) == esperado


def _dados_da_pagina(pagina: str) -> dict[str, Any]:
    """Extrai o JSON embutido na página.

    Args:
        pagina: HTML gerado.

    Returns:
        O conteúdo do ``<script id="dados">``.
    """
    bruto = re.search(r'<script type="application/json" id="dados">(.*?)</script>', pagina, re.S)
    assert bruto is not None
    conteudo: dict[str, Any] = json.loads(bruto.group(1))
    return conteudo


def test_lista_tem_todos_os_editais_com_link_e_escapa_o_fim_de_script(tmp_path: Path) -> None:
    """Cada edital da base entra na página; texto com ``</script>`` não fecha o bloco de dados."""
    cidades = tmp_path / "cidades.yaml"
    cidades.write_text('cidades:\n  - {nome: A, host: "https://a.sp.gov.br"}\n', encoding="utf-8")
    editais = [
        {"cidade": "A", "id_portal": 7, "titulo": "Pregão 7.2026", "descricao": "Objeto </script><b>x</b>",
         "campos": {"Nº Licitação": "7/2026", "Modalidade": "Pregão", "Postagem": "01/12/2026 às 10h00"},
         "situacao": "Aberto", "atualizado_em": "02/12/2026 às 08h00"},
        {"cidade": "B", "id_portal": 8, "titulo": "Dispensa 8.2026", "descricao": "",
         "campos": {"Modalidade": "Dispensa"}, "situacao": "Concluído", "atualizado_em": None},
    ]
    dados = tmp_path / "data"
    gravar_base(dados, ["A", "B"], {"A": "ok", "B": "ok"}, {"A": editais[:1], "B": editais[1:]}, "e1")
    pagina = gerar_lista(cidades, dados, tmp_path / "site").read_text(encoding="utf-8")
    conteudo = _dados_da_pagina(pagina)
    assert conteudo["colunas"] == list(COLUNAS)
    assert conteudo["base"] == {"A": "e1", "B": "e1"}
    linhas = [dict(zip(COLUNAS, linha)) for linha in conteudo["editais"]]
    assert linhas[0] == {
        "cidade": "A", "numero": "7/2026", "modalidade": "Pregão", "situacao": "Aberto",
        "objeto": "Objeto </script><b>x</b>", "postagem": "2026-12-01 10:00", "realizacao": None,
        "atualizado": "2026-12-02 08:00", "url": "https://a.sp.gov.br/portal/editais/0/1/7/",
    }
    assert linhas[1]["numero"] == "Dispensa 8.2026"
    assert linhas[1]["objeto"] == "Dispensa 8.2026"
    assert linhas[1]["url"] is None
    assert "2 editais da última coleta aprovada" in pagina
    with (tmp_path / "site" / "editais.csv").open(encoding="utf-8-sig", newline="") as arquivo:
        tabela = list(csv.DictReader(arquivo))
    assert list(tabela[0]) == list(COLUNAS_CSV)
    assert [(r["cidade"], r["id_portal"], r["execucao"]) for r in tabela] == [("A", "7", "e1"), ("B", "8", "e1")]
    assert tabela[0]["objeto"] == "Objeto </script><b>x</b>"
    assert tabela[0]["postagem"] == "01/12/2026 às 10h00"
    assert tabela[1]["url"] == ""


def test_lista_sem_base_e_erro(tmp_path: Path) -> None:
    """Sem a base das novidades não há o que listar: a página não sai vazia como se não houvesse editais."""
    cidades = tmp_path / "cidades.yaml"
    cidades.write_text("cidades: []\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        gerar_lista(cidades, tmp_path / "data", tmp_path / "site")

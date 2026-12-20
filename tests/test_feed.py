"""Feed Atom das novidades."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from sentinela import feed
from sentinela.feed import ATOM, data_da_execucao, gerar_feed

A = f"{{{ATOM}}}"


def _gravar(pasta_dados: Path, execucao: str, cidades: list[dict[str, Any]]) -> None:
    """Grava um ``resultado.json`` mínimo na pasta de execuções.

    Args:
        pasta_dados: Pasta ``data``.
        execucao: Nome da execução.
        cidades: Blocos das cidades.
    """
    pasta = pasta_dados / "execucoes" / execucao
    pasta.mkdir(parents=True)
    (pasta / "resultado.json").write_text(json.dumps({"execucao": execucao, "cidades": cidades}), encoding="utf-8")


def _cidade(nome: str, novidades: dict[str, Any] | None) -> dict[str, Any]:
    """Uma cidade do ``resultado.json`` com o bloco de novidades.

    Args:
        nome: Nome da cidade.
        novidades: Bloco ``novidades``, ou ``None`` para imitar resultado de antes das novidades.

    Returns:
        O bloco da cidade.
    """
    cidade: dict[str, Any] = {"cidade": nome, "host": f"https://www.{nome.lower().replace(' ', '')}.sp.gov.br"}
    if novidades is not None:
        cidade["novidades"] = novidades
    return cidade


def _novidades(novos: list[dict[str, Any]], alterados: list[dict[str, Any]], comparada: bool = True) -> dict[str, Any]:
    """Bloco ``novidades`` no formato gravado pela coleta.

    Args:
        novos: Editais novos, compactos.
        alterados: Editais alterados.
        comparada: Se houve comparação com a base.

    Returns:
        O bloco.
    """
    return {
        "comparada": comparada, "desde": "20261219T001341" if comparada else None,
        "motivo": None if comparada else "coleta com veredito erro",
        "novos": novos, "alterados": alterados, "atualizados": [], "removidos": [],
    }


NOVO = {
    "id_portal": 1700, "numero": "93/2026", "modalidade": "Pregão Eletrônico", "situacao": "Aberto",
    "titulo": "Pregão Eletrônico 93.2026", "descricao": "Aquisição de <cestas> & kits", "atualizado_em": None,
}
ALTERADO = {
    "id_portal": 1600, "titulo": "Pregão Eletrônico 80.2026",
    "mudancas": [{"campo": "situacao", "antes": "Aberto", "depois": "Encerrado"}],
}


def _ler(caminho: Path) -> ElementTree.Element:
    """Lê o feed gravado.

    Args:
        caminho: Arquivo do feed.

    Returns:
        O elemento raiz.
    """
    return ElementTree.parse(caminho).getroot()


def test_feed_com_novo_e_alterado(tmp_path: Path) -> None:
    """Cada edital novo ou alterado vira uma entrada com link para o edital no portal, mais recente primeiro."""
    _gravar(tmp_path, "20261219T061700", [_cidade("Andradina", _novidades([], [ALTERADO]))])
    _gravar(tmp_path, "20261220T061700", [_cidade("Belford Roxo", _novidades([NOVO], []))])
    raiz = _ler(gerar_feed(tmp_path, tmp_path / "site", "https://exemplo.github.io/s/"))
    assert raiz.tag == f"{A}feed"
    assert raiz.findtext(f"{A}updated") == "2026-12-20T06:17:00-03:00"
    proprio = raiz.find(f"{A}link[@rel='self']")
    assert proprio is not None and proprio.get("href") == "https://exemplo.github.io/s/novidades.xml"
    itens = raiz.findall(f"{A}entry")
    assert [i.findtext(f"{A}title") for i in itens] == [
        "Belford Roxo: Pregão Eletrônico 93/2026: Pregão Eletrônico 93.2026",
        "Andradina (alterado): Pregão Eletrônico 80.2026",
    ]
    link = itens[0].find(f"{A}link")
    assert link is not None and link.get("href") == "https://www.belfordroxo.sp.gov.br/portal/editais/0/1/1700/"
    assert itens[0].findtext(f"{A}summary") == "situação: Aberto; Aquisição de <cestas> & kits"
    assert itens[1].findtext(f"{A}summary") == "situacao: Aberto → Encerrado"
    assert itens[0].findtext(f"{A}id") == (
        "tag:pauloh7.github.io,2026:sentinela-editais/20261220T061700/Belford%20Roxo/1700/novo"
    )
    assert len({i.findtext(f"{A}id") for i in itens}) == 2


def test_cidade_nao_comparada_e_resultado_antigo_nao_geram_entradas(tmp_path: Path) -> None:
    """Coleta não comparada (erro, sem base) e resultado de antes das novidades não viram edital novo no feed."""
    _gravar(tmp_path, "20261220T061700", [
        _cidade("Andradina", _novidades([NOVO], [], comparada=False)),
        _cidade("Aparecida", None),
    ])
    raiz = _ler(gerar_feed(tmp_path, tmp_path / "site"))
    assert raiz.findall(f"{A}entry") == []
    assert raiz.findtext(f"{A}updated") == "2026-12-20T06:17:00-03:00"


def test_feed_le_so_as_execucoes_mais_recentes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Execuções além do limite ficam de fora, e o teto de entradas corta as mais antigas."""
    for dia in (18, 19, 20):
        _gravar(tmp_path, f"202612{dia}T061700", [_cidade("Andradina", _novidades([{**NOVO, "id_portal": dia}], []))])
    assert [e["link"][-3:-1] for e in feed.entradas(tmp_path, execucoes=2)] == ["20", "19"]
    monkeypatch.setattr(feed, "MAXIMO_ENTRADAS", 1)
    assert [e["link"][-3:-1] for e in feed.entradas(tmp_path)] == ["20"]


def test_sem_execucoes_e_erro(tmp_path: Path) -> None:
    """Sem execuções gravadas não há feed: ele não sai vazio como se não houvesse novidades."""
    with pytest.raises(FileNotFoundError):
        gerar_feed(tmp_path, tmp_path / "site")


@pytest.mark.parametrize(
    ("edital", "esperado"),
    [
        ({"modalidade": "Pregão Eletrônico", "numero": "51/2026", "titulo": "Pregão Eletrônico nº 51/2026 - SRP"},
         "Pregão Eletrônico nº 51/2026 - SRP"),
        ({"modalidade": "Pregão Eletrônico", "numero": "93/2026", "titulo": "Pregão Eletrônico 93.2026"},
         "Pregão Eletrônico 93/2026: Pregão Eletrônico 93.2026"),
        ({"modalidade": "Dispensa", "numero": None, "titulo": "Dispensa 8.2026"}, "Dispensa 8.2026"),
        ({"modalidade": "Dispensa", "numero": "8/2026", "titulo": None}, "Dispensa 8/2026"),
    ],
)
def test_titulo_nao_repete_o_numero(edital: dict[str, Any], esperado: str) -> None:
    """O título do portal vai sozinho quando já traz o número da licitação (títulos reais de Costa Rica e Andradina)."""
    assert feed._titulo_edital(edital) == esperado


def test_data_da_execucao_no_horario_de_brasilia() -> None:
    """O nome da execução está no horário de Brasília."""
    assert data_da_execucao("20261220T083545").isoformat() == "2026-12-20T08:35:45-03:00"

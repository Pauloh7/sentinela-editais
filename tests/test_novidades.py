"""Novidades entre execuções: editais novos, alterados e removidos, e quando a comparação não vale."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from sentinela.novidades import (
    ARQUIVO_BASE,
    ARQUIVO_EDITAIS_ANTIGO,
    PASTA_EDITAIS,
    arquivo_da_cidade,
    comparar_cidade,
    gravar_base,
    ler_base,
    resumo,
)
from sentinela.painel import gerar_painel, secao_novidades


def _edital(
    id_portal: int, situacao: str = "Aberto", atualizado: str = "01/12/2026 às 10h00", **campos: str
) -> dict[str, Any]:
    """Monta um edital como gravado no ``editais.jsonl``.

    Args:
        id_portal: Id do edital no portal.
        situacao: Situação mostrada na listagem.
        atualizado: Data de atualização do portal.
        **campos: Rótulos extras de ``campos``.

    Returns:
        O edital.
    """
    return {
        "cidade": "Andradina",
        "id_portal": id_portal,
        "titulo": f"Pregão {id_portal}.2026",
        "descricao": f"Objeto do edital {id_portal}",
        "campos": {
            "Nº Licitação": f"{id_portal}/2026", "Modalidade": "Pregão Eletrônico", "Situação": situacao, **campos
        },
        "situacao": situacao,
        "atualizado_em": atualizado,
        "restrito": False,
        "rotulos_desconhecidos": [],
        "valor_estimado": None,
        "valor_homologado": None,
        "numero_edital_csv": None,
        "confirmado_csv": True,
    }


def test_novo_alterado_removido_e_so_atualizado() -> None:
    """Cada tipo de diferença cai na lista certa; edital igual não aparece em nenhuma."""
    base = [_edital(1), _edital(2), _edital(3), _edital(4)]
    atuais = [
        _edital(1),
        _edital(2, situacao="Encerrado"),
        _edital(4, atualizado="05/12/2026 às 09h00"),
        _edital(5),
    ]
    novidades = comparar_cidade("ok", atuais, base, "20261219T204129")
    assert novidades.comparada
    assert [e["id_portal"] for e in novidades.novos] == [5]
    assert [(a.id_portal, [(m.campo, m.antes, m.depois) for m in a.mudancas]) for a in novidades.alterados] == [
        (2, [("situacao", "Aberto", "Encerrado"), ("Situação", "Aberto", "Encerrado")])
    ]
    assert [e["id_portal"] for e in novidades.removidos] == [3]
    assert [e["id_portal"] for e in novidades.atualizados] == [4]


def test_rotulo_que_aparece_ou_some_e_mudanca() -> None:
    """Um rótulo novo em ``campos`` (ex. data de realização publicada) é mudança, com antes vazio."""
    novidades = comparar_cidade("ok", [_edital(1, Realização="20/12/2026 às 09h00")], [_edital(1)], "x")
    assert [(m.campo, m.antes, m.depois) for m in novidades.alterados[0].mudancas] == [
        ("Realização", None, "20/12/2026 às 09h00")
    ]


@pytest.mark.parametrize("veredito", ["erro", "suspeito"])
def test_coleta_nao_aprovada_nao_e_comparada(veredito: str) -> None:
    """Coleta com erro ou suspeita pode ter lido só parte da lista: nada vira removido."""
    novidades = comparar_cidade(veredito, [_edital(1)], [_edital(1), _edital(2)], "x")
    assert not novidades.comparada
    assert novidades.motivo == f"coleta com veredito {veredito}"
    assert (novidades.novos, novidades.removidos) == ([], [])


def test_sem_base_nao_e_comparada() -> None:
    """Primeira coleta aprovada da cidade: não há com o que comparar, e nada aparece como novo."""
    novidades = comparar_cidade("ok", [_edital(1)], None, None)
    assert not novidades.comparada
    assert novidades.motivo == "sem coleta aprovada anterior"
    assert novidades.novos == []


def test_ids_repetidos_nao_sao_comparados() -> None:
    """Dois editais com o mesmo id não se resolvem pelo id: a cidade fica sem comparação."""
    novidades = comparar_cidade("ok", [_edital(1), _edital(1, situacao="Encerrado")], [_edital(1)], "x")
    assert not novidades.comparada
    assert novidades.motivo == "ids repetidos na execução atual: [1]"


def test_vazio_confirmado_remove_tudo() -> None:
    """Lista vazia confirmada pela mensagem do portal: todos os editais da base saem como removidos."""
    novidades = comparar_cidade("vazio_confirmado", [], [_edital(1), _edital(2)], "x")
    assert novidades.comparada
    assert [e["id_portal"] for e in novidades.removidos] == [1, 2]


def _gravar(pasta: Path, editais: list[dict[str, Any]], origem: dict[str, str]) -> None:
    """Grava uma base de comparação na pasta de dados, no arquivo único antigo.

    Args:
        pasta: Pasta ``data``.
        editais: Editais da base.
        origem: Cidade → execução.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / ARQUIVO_EDITAIS_ANTIGO).write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in editais), encoding="utf-8"
    )
    (pasta / ARQUIVO_BASE).write_text(json.dumps(origem), encoding="utf-8")


def test_gravar_base_troca_so_as_cidades_aprovadas(tmp_path: Path) -> None:
    """Cidade aprovada troca de base; cidade com erro ou que não rodou mantém a anterior; cidade fora do YAML sai.

    A base anterior está no arquivo único antigo: depois da gravação ela fica em um arquivo por cidade e ele some.
    """
    base_b = {**_edital(20), "cidade": "B"}
    base_c = {**_edital(30), "cidade": "C"}
    _gravar(
        tmp_path,
        [{**_edital(1), "cidade": "A"}, base_b, base_c, {**_edital(40), "cidade": "Antiga"}],
        {"A": "e1", "B": "e1", "C": "e2", "Antiga": "e1"},
    )
    atuais = {"A": [{**_edital(2), "cidade": "A"}], "B": [{**_edital(21), "cidade": "B"}]}
    gravar_base(tmp_path, ["A", "B", "C"], {"A": "ok", "B": "erro"}, atuais, "e3")
    editais, origem = ler_base(tmp_path)
    assert origem == {"A": "e3", "B": "e1", "C": "e2"}
    assert {cidade: [e["id_portal"] for e in lista] for cidade, lista in editais.items()} == {
        "A": [2], "B": [20], "C": [30]
    }
    assert editais["B"] == [base_b]
    assert not (tmp_path / ARQUIVO_EDITAIS_ANTIGO).exists()
    assert sorted(a.name for a in (tmp_path / PASTA_EDITAIS).iterdir()) == ["a.jsonl", "b.jsonl", "c.jsonl"]


def test_cidade_que_sai_tem_o_arquivo_apagado_e_a_que_nao_mudou_fica_igual(tmp_path: Path) -> None:
    """Na base por cidade, a cidade fora do YAML perde o arquivo e a que manteve a base fica com os mesmos bytes."""
    atuais = {"São Paulo": [{**_edital(1), "cidade": "São Paulo"}], "Antiga": [{**_edital(2), "cidade": "Antiga"}]}
    gravar_base(tmp_path, ["São Paulo", "Antiga"], {"São Paulo": "ok", "Antiga": "ok"}, atuais, "e1")
    arquivo = arquivo_da_cidade(tmp_path, "São Paulo")
    assert arquivo.name == "saopaulo.jsonl"
    antes = arquivo.read_bytes()
    gravar_base(tmp_path, ["São Paulo"], {"São Paulo": "erro"}, {}, "e2")
    assert arquivo.read_bytes() == antes
    assert not arquivo_da_cidade(tmp_path, "Antiga").exists()
    assert ler_base(tmp_path)[1] == {"São Paulo": "e1"}
    assert [a.name for a in (tmp_path / PASTA_EDITAIS).iterdir()] == ["saopaulo.jsonl"]


def test_cidade_com_origem_e_sem_arquivo_e_erro(tmp_path: Path) -> None:
    """Sem o arquivo da cidade, a leitura falha: base vazia faria todos os editais dela saírem como novos."""
    gravar_base(tmp_path, ["A", "B"], {"A": "ok", "B": "ok"}, {"A": [], "B": [{**_edital(1), "cidade": "B"}]}, "e1")
    arquivo_da_cidade(tmp_path, "B").unlink()
    with pytest.raises(FileNotFoundError, match="base de B"):
        ler_base(tmp_path)


def test_arquivo_com_edital_de_outra_cidade_e_erro(tmp_path: Path) -> None:
    """Um arquivo de cidade com edital de outra é recusado, em vez de misturar as duas bases."""
    gravar_base(tmp_path, ["A"], {"A": "ok"}, {"A": [{**_edital(1), "cidade": "A"}]}, "e1")
    arquivo_da_cidade(tmp_path, "A").write_text(json.dumps({**_edital(1), "cidade": "B"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="outra cidade"):
        ler_base(tmp_path)


def test_duas_cidades_com_o_mesmo_arquivo_e_erro(tmp_path: Path) -> None:
    """Nomes que só diferem em acento ou espaço dariam o mesmo arquivo: a gravação para antes de sobrescrever."""
    with pytest.raises(ValueError, match="mesmo arquivo"):
        gravar_base(tmp_path, ["Vera Cruz", "Veracruz"], {"Vera Cruz": "ok", "Veracruz": "ok"}, {}, "e1")
    assert not (tmp_path / ARQUIVO_BASE).exists()


def test_gravar_base_sem_base_anterior_so_grava_as_aprovadas(tmp_path: Path) -> None:
    """Sem base anterior, cidade com erro não entra: na próxima execução ela também fica sem comparação."""
    gravar_base(tmp_path, ["A", "B"], {"A": "ok", "B": "erro"}, {"A": [{**_edital(1), "cidade": "A"}], "B": []}, "e1")
    editais, origem = ler_base(tmp_path)
    assert origem == {"A": "e1"}
    assert list(editais) == ["A"]


def test_resumo() -> None:
    """O resumo conta cada lista e diz a execução de origem, ou o motivo de não ter comparado."""
    novidades = comparar_cidade("ok", [_edital(1, atualizado="02/12/2026"), _edital(2)], [_edital(1)], "e1")
    assert resumo(asdict(novidades)) == (
        "1 novo(s), 0 alterado(s), 0 removido(s), 1 só com data de atualização nova (desde e1)"
    )
    assert resumo(asdict(comparar_cidade("erro", [], None, None))) == "não comparado (coleta com veredito erro)"


def test_painel_mostra_link_e_escapa_o_texto() -> None:
    """O painel liga o edital novo à página dele no portal e escapa o texto vindo do portal."""
    novo = _edital(7)
    novo["descricao"] = "<script>alert(1)</script>"
    novidades = asdict(comparar_cidade("ok", [novo], [], "e1"))
    execucao: dict[str, Any] = {
        "execucao": "e2",
        "janela_pncp": None,
        "cidades": [{"cidade": "Andradina", "host": "https://www.andradina.sp.gov.br", "veredito": "ok",
                     "total_informado": 1, "qtde_extraida": 1, "qtde_paginas": 1, "achados": [], "pncp": None,
                     "novidades": novidades}],
    }
    painel = gerar_painel(execucao)
    assert "href='https://www.andradina.sp.gov.br/portal/editais/0/1/7/'" in painel
    assert "<script>" not in painel
    assert "&lt;script&gt;" in painel


def test_execucao_sem_novidades_nao_tem_secao() -> None:
    """``resultado.json`` de antes das novidades gera o painel sem a seção."""
    execucao = {"execucao": "e1", "janela_pncp": None, "cidades": [{"cidade": "A", "host": "https://a"}]}
    assert secao_novidades(execucao) == ""


def test_base_vazia_confirmada_e_comparada_na_execucao_seguinte(tmp_path: Path) -> None:
    """Cidade aprovada com zero editais (vazio confirmado) tem base vazia: na seguinte, um edital entra como novo.

    Em 20/12/2026 Belford Roxo, com a lista vazia confirmada, saía como "sem coleta aprovada anterior".
    """
    gravar_base(tmp_path, ["Belford Roxo"], {"Belford Roxo": "vazio_confirmado"}, {"Belford Roxo": []}, "e1")
    editais, origem = ler_base(tmp_path)
    assert (editais, origem) == ({"Belford Roxo": []}, {"Belford Roxo": "e1"})
    novidades = comparar_cidade("ok", [_edital(9)], editais["Belford Roxo"], origem["Belford Roxo"])
    assert novidades.comparada
    assert [e["id_portal"] for e in novidades.novos] == [9]

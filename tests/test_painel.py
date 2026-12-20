"""Como o painel e a linha de comando mostram o cruzamento com o PNCP.

Em 19/12/2026, às 15h33, todas as consultas ao PNCP falharam por certificado e o cruzamento ficou com zero
compras. Estes testes travam que falha, total ou parcial, nunca aparece como contagem de compras, e que
"não consultado" diz o motivo certo.
"""

from __future__ import annotations

from typing import Any

import pytest

from sentinela.executar import _imprimir_pncp
from sentinela.painel import gerar_painel, situacao_pncp

FALHA_CERTIFICADO = (
    "modalidade 1, página 1: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
    "Hostname mismatch, certificate is not valid for 'pncp.gov.br'. (_ssl.c:1010)"
)


def _cruzamento(compras: int, casadas: int, falhas: list[str]) -> dict[str, Any]:
    """Monta um bloco ``pncp`` mínimo, no formato gravado em ``resultado.json``.

    Args:
        compras: Total de compras lidas.
        casadas: Quantas casaram pelo número e processo.
        falhas: Mensagens das consultas que falharam.

    Returns:
        O bloco ``pncp`` de uma cidade.
    """
    return {
        "janela": ["2026-10-20", "2026-12-19"],
        "compras": compras,
        "casadas": [[f"44428506000171-1-{i:06d}/2026", 1000 + i] for i in range(casadas)],
        "casadas_aproximadas": [],
        "so_processo": [],
        "sem_chave": [],
        "ausentes": [],
        "ausentes_competitivas": 0,
        "falhas": falhas,
    }


def _execucao(cruzamento: dict[str, Any] | None, consultado: bool) -> dict[str, Any]:
    """Monta um ``resultado.json`` com uma cidade.

    Args:
        cruzamento: Bloco ``pncp`` da cidade, ou ``None``.
        consultado: Se a execução consultou o PNCP.

    Returns:
        O conteúdo do ``resultado.json``.
    """
    return {
        "execucao": "20261219T153309",
        "janela_pncp": "2026-10-20 a 2026-12-19" if consultado else None,
        "cidades": [
            {
                "cidade": "Andradina",
                "veredito": "ok",
                "total_informado": 952,
                "qtde_extraida": 952,
                "qtde_paginas": 20,
                "achados": [],
                "pncp": cruzamento,
            }
        ],
    }


def test_todas_as_consultas_falharam_nao_vira_zero_compras() -> None:
    """Caso de 19/12/2026: 20 consultas com erro de certificado e zero compras saem como "falhou"."""
    cruzamento = _cruzamento(compras=0, casadas=0, falhas=[FALHA_CERTIFICADO] * 20)
    assert situacao_pncp(cruzamento, consultado=True) == "falhou (20 consultas)"
    painel = gerar_painel(_execucao(cruzamento, consultado=True))
    assert "falhou (20 consultas)" in painel
    assert "compras: 0" not in painel


def test_falha_parcial_esconde_a_contagem_incompleta() -> None:
    """Uma consulta falhou e as outras trouxeram compras: a contagem incompleta não aparece."""
    cruzamento = _cruzamento(compras=5, casadas=3, falhas=[FALHA_CERTIFICADO])
    assert situacao_pncp(cruzamento, consultado=True) == "falhou (1 consulta)"
    painel = gerar_painel(_execucao(cruzamento, consultado=True))
    assert "falhou (1 consulta)" in painel
    assert "compras: 5" not in painel
    assert "achadas pelo número e processo" not in painel


def test_sem_falha_mostra_os_grupos() -> None:
    """Sem falha, o resumo traz o total de compras e os grupos do cruzamento."""
    cruzamento = _cruzamento(compras=3, casadas=3, falhas=[])
    assert situacao_pncp(cruzamento, consultado=True) == "compras: 3; achadas pelo número e processo: 3"


@pytest.mark.parametrize(
    ("consultado", "esperado"),
    [
        (False, "não consultado (coleta com --sem-pncp)"),
        (True, "não consultado (sem CNPJ)"),
    ],
)
def test_nao_consultado_diz_o_motivo(consultado: bool, esperado: str) -> None:
    """Sem cruzamento, o texto distingue coleta com ``--sem-pncp`` de cidade sem CNPJ."""
    assert situacao_pncp(None, consultado) == esperado
    assert esperado in gerar_painel(_execucao(None, consultado))


def test_coleta_sem_pncp_nao_diz_sem_cnpj() -> None:
    """Inocência tem CNPJ; coletada com ``--sem-pncp`` em 19/12/2026, o painel dizia "sem CNPJ"."""
    assert "sem CNPJ" not in gerar_painel(_execucao(None, consultado=False))


def test_linha_de_comando_mostra_a_falha(capsys: pytest.CaptureFixture[str]) -> None:
    """O terminal mostra o status e a primeira falha, que antes só apareciam no painel."""
    _imprimir_pncp(_cruzamento(compras=0, casadas=0, falhas=[FALHA_CERTIFICADO] * 20), consultado=True)
    saida = capsys.readouterr().out
    assert "PNCP: falhou (20 consultas)" in saida
    assert "CERTIFICATE_VERIFY_FAILED" in saida


def test_linha_de_comando_sem_falha_mostra_os_grupos(capsys: pytest.CaptureFixture[str]) -> None:
    """Sem falha, o terminal mostra o mesmo resumo do painel, numa linha."""
    _imprimir_pncp(_cruzamento(compras=3, casadas=3, falhas=[]), consultado=True)
    assert capsys.readouterr().out == "    PNCP: compras: 3; achadas pelo número e processo: 3\n"


def _ausente(numero: int, modalidade: str, sistema: str | None) -> dict[str, Any]:
    """Uma compra do PNCP que não está no portal, como gravada em ``resultado.json``.

    Args:
        numero: Número da compra.
        modalidade: Modalidade no PNCP.
        sistema: Sistema que enviou a compra ao PNCP; ``None`` imita resultado gravado antes do campo existir.

    Returns:
        A compra.
    """
    compra: dict[str, Any] = {
        "numero_controle": f"03342938000188-1-{numero:06d}/2026", "numero": [numero, 2026],
        "processo": [numero + 100, 2026], "modalidade": modalidade, "objeto": "obra",
        "data_publicacao": "2026-11-03T10:09:37", "processo_texto": f"{numero + 100}/2026",
    }
    if sistema is not None:
        compra["sistema"] = sistema
    return compra


def test_nao_achadas_com_disputa_mostram_o_sistema_de_origem() -> None:
    """O painel conta as não achadas com disputa por sistema de origem; dispensa não entra na contagem.

    Os nomes imitam o campo ``usuarioNome`` do ``pncp.json.gz`` de Inocência na execução 20261220T083545.
    """
    cruzamento = _cruzamento(4, 0, [])
    cruzamento["ausentes"] = [
        _ausente(1, "Concorrência - Eletrônica", "AZ INFORMATICA LTDA"),
        _ausente(2, "Pregão - Eletrônico", "AZ INFORMATICA LTDA"),
        _ausente(3, "Pregão - Eletrônico", "Licitar Digital"),
        _ausente(4, "Dispensa", "Fiorilli Software"),
    ]
    cruzamento["ausentes_competitivas"] = 3
    pagina = gerar_painel(_execucao(cruzamento, consultado=True))
    assert "enviadas ao PNCP por: AZ INFORMATICA LTDA (2), Licitar Digital (1)<ul>" in pagina
    assert "Fiorilli" not in pagina


def test_resultado_antigo_sem_sistema_nao_quebra_o_painel() -> None:
    """Resultado gravado antes do campo ``sistema`` mostra "não informado" em vez de falhar."""
    cruzamento = _cruzamento(1, 0, [])
    cruzamento["ausentes"] = [_ausente(1, "Pregão - Eletrônico", None)]
    cruzamento["ausentes_competitivas"] = 1
    assert "enviadas ao PNCP por: não informado (1)" in gerar_painel(_execucao(cruzamento, consultado=True))

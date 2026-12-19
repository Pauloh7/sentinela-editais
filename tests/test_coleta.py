"""Coleta com HTTP falso: robots, redirecionamento e falhas de rede."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx

from conftest import ler_fixture, ler_fixture_bytes
from sentinela.coleta import coletar_cidade
from sentinela.modelos import Veredito
from sentinela.verificacao import verificar_cidade

HOST = "https://exemplo.sp.gov.br"


def _cliente(responder: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    """Cliente HTTP com transporte falso.

    Args:
        responder: Função que recebe o pedido e devolve a resposta.

    Returns:
        O cliente.
    """
    return httpx.Client(transport=httpx.MockTransport(responder), follow_redirects=True)


def _portal_inocencia(pedido: httpx.Request) -> httpx.Response:
    """Portal falso com a página real de Inocência e um CSV coerente com ela.

    Args:
        pedido: Pedido HTTP.

    Returns:
        A resposta.
    """
    if pedido.url.path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nDisallow: /editais/\n")
    if pedido.url.path.startswith("/portal/editais/1/"):
        return httpx.Response(200, text=ler_fixture("inocencia_p1.html"))
    if pedido.url.path == "/csv.php":
        cabecalho = ler_fixture_bytes("andradina_p1.csv").splitlines(keepends=True)[0]
        linha = (
            "Contratação de diversos profissionais para ministrar aulas para crianças, adolescentes "
            "e idosos incluídos no programa ;;;;36/2016;10/03/2016;10/03/2016;Pregão Presencial;-;;;;\r\n"
        )
        return httpx.Response(200, content=cabecalho + linha.encode("utf-8"))
    return httpx.Response(404)


def test_coleta_de_uma_pagina_real(tmp_path: Path) -> None:
    """Página e CSV coerentes saem ``ok`` e as respostas ficam guardadas."""
    with _cliente(_portal_inocencia) as cliente:
        coleta = coletar_cidade(HOST, tmp_path, pausa=0, cliente=cliente)
    resultado = verificar_cidade("Inocência", HOST, coleta.paginas, coleta.csvs, achados_coleta=coleta.achados)
    assert resultado.veredito == Veredito.OK, resultado.achados
    assert sorted(p.name for p in tmp_path.iterdir()) == ["csv_001.csv.gz", "pagina_001.html.gz"]


def test_robots_que_proibe_a_listagem_para_a_coleta(tmp_path: Path) -> None:
    """Se o robots.txt proibir a listagem, nada é baixado e a cidade sai com erro."""
    def responder(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /portal/\n")
        raise AssertionError(f"não devia pedir {pedido.url}")

    with _cliente(responder) as cliente:
        coleta = coletar_cidade(HOST, tmp_path, pausa=0, cliente=cliente)
    assert [a.regra for a in coleta.achados] == ["robots"]
    resultado = verificar_cidade("X", HOST, coleta.paginas, coleta.csvs, achados_coleta=coleta.achados)
    assert resultado.veredito == Veredito.ERRO


def test_redirecionamento_para_pagina_404_e_erro(tmp_path: Path) -> None:
    """Portal sem o módulo redireciona para ``/?pagina=404`` com 200; isso é erro, não lista vazia."""
    def responder(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path == "/robots.txt":
            return httpx.Response(404)
        if pedido.url.path.startswith("/portal/editais/"):
            return httpx.Response(302, headers={"Location": f"{HOST}/?pagina=404"})
        return httpx.Response(200, text="<html>Página não encontrada</html>")

    with _cliente(responder) as cliente:
        coleta = coletar_cidade(HOST, tmp_path, pausa=0, cliente=cliente)
    assert [a.regra for a in coleta.achados] == ["coleta"]
    assert "redirecionado" in coleta.achados[0].detalhe


def test_erro_de_servidor_e_erro(tmp_path: Path) -> None:
    """HTTP 500 na listagem para a coleta com erro."""
    def responder(pedido: httpx.Request) -> httpx.Response:
        return httpx.Response(404 if pedido.url.path == "/robots.txt" else 500)

    with _cliente(responder) as cliente:
        coleta = coletar_cidade(HOST, tmp_path, pausa=0, cliente=cliente)
    resultado = verificar_cidade("X", HOST, coleta.paginas, coleta.csvs, achados_coleta=coleta.achados)
    assert resultado.veredito == Veredito.ERRO

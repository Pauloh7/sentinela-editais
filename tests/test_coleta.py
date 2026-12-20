"""Coleta com HTTP falso: robots, redirecionamento e falhas de rede."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from conftest import ler_fixture, ler_fixture_bytes
from sentinela.coleta import Coleta, coletar_cidade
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


def _derruba(caminho: str, vezes: int) -> tuple[Callable[[httpx.Request], httpx.Response], list[str]]:
    """Portal de Inocência em que as primeiras ``vezes`` conexões a um caminho caem sem resposta.

    Reproduz a falha da coleta agendada de 19/12/2026, em que o CSV da página 14 de Candeias veio como
    "Server disconnected without sending a response".

    Args:
        caminho: Caminho cuja conexão cai (``/csv.php``, ``/robots.txt`` ou o prefixo da listagem).
        vezes: Quantas vezes a conexão cai antes de o portal responder.

    Returns:
        A função de resposta e a lista dos caminhos pedidos, em ordem.
    """
    pedidos: list[str] = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido.url.path)
        if pedido.url.path.startswith(caminho) and pedidos.count(pedido.url.path) <= vezes:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=pedido)
        return _portal_inocencia(pedido)

    return responder, pedidos


def _verificar(coleta: Coleta) -> Veredito:
    """Veredito da coleta falsa de Inocência.

    Args:
        coleta: Resultado de ``coletar_cidade``.

    Returns:
        O veredito da verificação.
    """
    return verificar_cidade("Inocência", HOST, coleta.paginas, coleta.csvs, achados_coleta=coleta.achados).veredito


@pytest.mark.parametrize(
    ("caminho", "rotulo"),
    [("/csv.php", "CSV da página 1"), ("/portal/editais/1/", "página 1"), ("/robots.txt", "robots.txt")],
)
def test_queda_de_conexao_tem_uma_nova_tentativa_com_nota(tmp_path: Path, caminho: str, rotulo: str) -> None:
    """Conexão que cai uma vez é pedida de novo; a cidade sai ``ok`` e a nota diz o que aconteceu."""
    responder, pedidos = _derruba(caminho, vezes=1)
    with _cliente(responder) as cliente:
        coleta = coletar_cidade(HOST, tmp_path, pausa=0, cliente=cliente)
    assert _verificar(coleta) == Veredito.OK
    assert sum(p.startswith(caminho) for p in pedidos) == 2
    assert [(a.gravidade, a.regra) for a in coleta.achados] == [(Veredito.OK, "coleta")]
    assert coleta.achados[0].detalhe.startswith(f"{rotulo}: baixado na 2ª tentativa (Server disconnected")


def test_queda_de_conexao_duas_vezes_e_erro(tmp_path: Path) -> None:
    """Se a segunda tentativa também cair, não há terceira: o CSV fica sem baixar e a cidade sai com erro."""
    responder, pedidos = _derruba("/csv.php", vezes=2)
    with _cliente(responder) as cliente:
        coleta = coletar_cidade(HOST, tmp_path, pausa=0, cliente=cliente)
    assert pedidos.count("/csv.php") == 2
    assert coleta.achados == []
    assert _verificar(coleta) == Veredito.ERRO


def test_status_http_nao_tem_nova_tentativa(tmp_path: Path) -> None:
    """HTTP 500 é resposta do portal, não queda de conexão: um pedido só, e a cidade sai com erro."""
    pedidos: list[str] = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido.url.path)
        return httpx.Response(500) if pedido.url.path == "/csv.php" else _portal_inocencia(pedido)

    with _cliente(responder) as cliente:
        coleta = coletar_cidade(HOST, tmp_path, pausa=0, cliente=cliente)
    assert pedidos.count("/csv.php") == 1
    assert _verificar(coleta) == Veredito.ERRO

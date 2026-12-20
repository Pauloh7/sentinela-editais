"""Coleta das páginas da listagem e dos CSVs de um portal Instar.

Uma cidade é coletada em sequência, com uma única sessão: o ``/csv.php`` exporta
a última listagem aberta na sessão, então cada CSV é pedido logo depois da sua
página. Tudo o que chega é guardado compactado, para reproduzir uma falha depois.

Uma queda de conexão (conexão fechada sem resposta, recusada ou tempo esgotado) ganha
uma única nova tentativa, depois da pausa, e fica registrada como nota. Status HTTP,
redirecionamento e conteúdo fora do formato não têm nova tentativa.
"""

from __future__ import annotations

import gzip
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from sentinela.instar import ITENS_POR_PAGINA, ErroEstrutura, ler_csv, ler_pagina, url_pagina
from sentinela.modelos import Achado, LinhaCsv, PaginaLida, Veredito

AGENTE = "sentinela-editais/0.1 (projeto de portfolio; coleta de dados publicos)"
PAUSA_PADRAO = 2.0
"""Segundos entre duas requisições ao mesmo portal."""

QUEDAS_DE_CONEXAO = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)
"""Falhas de rede que ganham uma nova tentativa: nenhuma delas traz resposta do portal."""

T = TypeVar("T")


@dataclass
class Coleta:
    """O que saiu da coleta de uma cidade, antes da verificação."""

    paginas: list[PaginaLida] = field(default_factory=list)
    csvs: list[list[LinhaCsv] | ErroEstrutura] = field(default_factory=list)
    achados: list[Achado] = field(default_factory=list)


def _guardar(pasta: Path, nome: str, conteudo: bytes) -> None:
    """Grava a resposta bruta compactada.

    Args:
        pasta: Pasta da cidade nesta execução.
        nome: Nome do arquivo, sem o ``.gz``.
        conteudo: Bytes recebidos.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{nome}.gz").write_bytes(gzip.compress(conteudo))


def _robots(cliente: httpx.Client, host: str) -> RobotFileParser | None:
    """Baixa e interpreta o robots.txt do portal.

    Args:
        cliente: Cliente HTTP da coleta.
        host: Esquema e domínio do portal.

    Returns:
        O robots interpretado, ou ``None`` quando o portal não tem robots.txt (HTTP 404).

    Raises:
        httpx.HTTPError: Em falha de rede ou status diferente de 200 e 404.
    """
    resposta = cliente.get(f"{host}/robots.txt")
    if resposta.status_code == 404:
        return None
    resposta.raise_for_status()
    robots = RobotFileParser()
    robots.parse(resposta.text.splitlines())
    return robots


def _baixar(cliente: httpx.Client, url: str) -> httpx.Response:
    """Faz um GET e exige 200 sem redirecionamento para outro caminho.

    Os portais respondem ``200`` em ``/?pagina=404`` quando o módulo não existe,
    por isso o caminho final é comparado com o pedido.

    Args:
        cliente: Cliente HTTP da coleta.
        url: URL pedida.

    Returns:
        A resposta.

    Raises:
        httpx.HTTPError: Em falha de rede, status diferente de 200 ou redirecionamento.
    """
    resposta = cliente.get(url)
    resposta.raise_for_status()
    pedido, final = urlparse(url), urlparse(str(resposta.url))
    if (pedido.path.rstrip("/"), pedido.query) != (final.path.rstrip("/"), final.query):
        raise httpx.HTTPError(f"redirecionado para {resposta.url}")
    return resposta


def _com_nova_tentativa(pedir: Callable[[], T], pausa: float, achados: list[Achado], rotulo: str) -> T:
    """Faz um pedido e, se a conexão cair, espera a pausa e tenta uma segunda e última vez.

    Args:
        pedir: Função que faz o pedido.
        pausa: Segundos de espera antes da segunda tentativa.
        achados: Lista onde entra a nota quando a segunda tentativa dá certo.
        rotulo: O que foi pedido, para a nota (ex. ``página 14``).

    Returns:
        O que ``pedir`` devolveu.

    Raises:
        httpx.HTTPError: Se a segunda tentativa também falhar, ou se a primeira falhar por outro motivo.
    """
    try:
        return pedir()
    except QUEDAS_DE_CONEXAO as erro:
        time.sleep(pausa)
        resultado = pedir()
        achados.append(Achado(Veredito.OK, "coleta", f"{rotulo}: baixado na 2ª tentativa ({erro})"))
        return resultado


def coletar_cidade(
    host: str,
    pasta: Path,
    pausa: float = PAUSA_PADRAO,
    cliente: httpx.Client | None = None,
) -> Coleta:
    """Coleta todas as páginas da listagem de editais de um portal e o CSV de cada uma.

    Args:
        host: Esquema e domínio do portal, sem barra no fim.
        pasta: Onde guardar as respostas brutas.
        pausa: Segundos entre requisições; o ``Crawl-delay`` do robots.txt prevalece se for maior.
        cliente: Cliente HTTP a usar (os testes passam um com transporte falso).

    Returns:
        As páginas, os CSVs e as falhas da coleta. A coleta para na primeira falha.
    """
    coleta = Coleta()
    proprio = cliente is None
    cliente = cliente or httpx.Client(
        headers={"User-Agent": AGENTE}, timeout=60, follow_redirects=True
    )
    try:
        try:
            robots = _com_nova_tentativa(lambda: _robots(cliente, host), pausa, coleta.achados, "robots.txt")
        except httpx.HTTPError as erro:
            coleta.achados.append(Achado(Veredito.ERRO, "robots", f"robots.txt ilegível: {erro}"))
            return coleta
        if robots is not None:
            atraso = robots.crawl_delay(AGENTE)
            if atraso is not None:
                pausa = max(pausa, float(atraso))

        numero_pagina, total_paginas = 1, 1
        while numero_pagina <= total_paginas:
            url = url_pagina(host, numero_pagina)
            url_csv = f"{host}/csv.php"
            for alvo in (url, url_csv):
                if robots is not None and not robots.can_fetch(AGENTE, alvo):
                    coleta.achados.append(Achado(Veredito.ERRO, "robots", f"robots.txt não permite {alvo}"))
                    return coleta
            try:
                if numero_pagina > 1:
                    time.sleep(pausa)
                resposta = _com_nova_tentativa(
                    lambda: _baixar(cliente, url), pausa, coleta.achados, f"página {numero_pagina}"
                )
                _guardar(pasta, f"pagina_{numero_pagina:03d}.html", resposta.content)
                pagina = ler_pagina(resposta.text, url, numero_pagina)
            except httpx.HTTPError as erro:
                coleta.achados.append(Achado(Veredito.ERRO, "coleta", f"página {numero_pagina}: {erro}"))
                return coleta
            except ErroEstrutura as erro:
                coleta.achados.append(Achado(Veredito.ERRO, "estrutura", f"página {numero_pagina}: {erro}"))
                return coleta
            coleta.paginas.append(pagina)

            try:
                time.sleep(pausa)
                resposta_csv = _com_nova_tentativa(
                    lambda: _baixar(cliente, url_csv), pausa, coleta.achados, f"CSV da página {numero_pagina}"
                )
                _guardar(pasta, f"csv_{numero_pagina:03d}.csv", resposta_csv.content)
                coleta.csvs.append(ler_csv(resposta_csv.content))
            except httpx.HTTPError as erro:
                coleta.csvs.append(ErroEstrutura(f"CSV não baixado: {erro}"))
            except ErroEstrutura as erro:
                coleta.csvs.append(erro)

            if numero_pagina == 1 and pagina.total_informado is not None:
                total_paginas = max(1, math.ceil(pagina.total_informado / ITENS_POR_PAGINA))
            numero_pagina += 1
    finally:
        if proprio:
            cliente.close()
    return coleta


def ler_guardados(pasta: Path, host: str) -> Coleta:
    """Relê as respostas brutas de uma coleta anterior, sem acessar a rede.

    Serve para aplicar as regras atuais a uma coleta já feita: cada página
    guardada passa de novo pelo leitor, com o CSV da mesma posição.

    Args:
        pasta: Pasta da cidade dentro da execução.
        host: Portal de onde vieram as páginas.

    Returns:
        A coleta remontada. Falhas de rede da coleta original não estão nos
        arquivos; quem chama deve trazê-las do resultado gravado.
    """
    coleta = Coleta()
    for arquivo in sorted(pasta.glob("pagina_*.html.gz")):
        numero_pagina = int(arquivo.name.split("_")[1].split(".")[0])
        try:
            html = gzip.decompress(arquivo.read_bytes()).decode("utf-8")
            pagina = ler_pagina(html, url_pagina(host, numero_pagina), numero_pagina)
        except (UnicodeDecodeError, ErroEstrutura) as erro:
            coleta.achados.append(Achado(Veredito.ERRO, "estrutura", f"página {numero_pagina}: {erro}"))
            return coleta
        coleta.paginas.append(pagina)
        arquivo_csv = pasta / f"csv_{numero_pagina:03d}.csv.gz"
        if not arquivo_csv.exists():
            coleta.csvs.append(ErroEstrutura("CSV não baixado na coleta original"))
            continue
        try:
            coleta.csvs.append(ler_csv(gzip.decompress(arquivo_csv.read_bytes())))
        except ErroEstrutura as erro:
            coleta.csvs.append(erro)
    return coleta

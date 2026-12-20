"""Feed Atom com os editais novos e alterados das últimas execuções.

O feed sai dos ``resultado.json`` guardados na pasta de dados: cada execução traz, por cidade, a comparação com a
última coleta aprovada. Uma cidade não comparada (coleta com erro, sem base) não gera entradas, então o feed nunca
anuncia como novo um edital que só reapareceu depois de uma leitura parcial.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree

from sentinela.painel import url_edital

ARQUIVO_FEED = "novidades.xml"
"""Nome do feed gerado na pasta de destino."""
URL_SITE = "https://pauloh7.github.io/sentinela-editais/"
"""Endereço do site publicado, base dos links do feed."""
EXECUCOES_NO_FEED = 30
"""Quantas execuções, das mais recentes, entram no feed (uma por dia: cerca de um mês)."""
MAXIMO_ENTRADAS = 500
"""Teto de entradas, para o feed não crescer sem limite num dia com muitos editais."""
FUSO_EXECUCAO = timezone(timedelta(hours=-3))
"""Fuso do nome da execução (``AAAAMMDDTHHMMSS``, horário de Brasília)."""
ATOM = "http://www.w3.org/2005/Atom"


def data_da_execucao(execucao: str) -> datetime:
    """Converte o nome da execução na data e hora em que ela começou.

    Args:
        execucao: Nome da execução, ``AAAAMMDDTHHMMSS`` no horário de Brasília.

    Returns:
        A data e hora com fuso.

    Raises:
        ValueError: Se o nome não está nesse formato.
    """
    return datetime.strptime(execucao, "%Y%m%dT%H%M%S").replace(tzinfo=FUSO_EXECUCAO)


def _titulo_edital(edital: dict[str, Any]) -> str:
    """Título do edital no portal, com modalidade e número à frente quando o título não traz o número.

    Args:
        edital: Edital como ``novidades.novos`` o guarda.

    Returns:
        O texto do título.
    """
    numero = edital.get("numero")
    cabeca = " ".join(str(p) for p in (edital.get("modalidade"), numero) if p)
    titulo = edital.get("titulo") or ""
    if not titulo:
        return cabeca
    return titulo if not numero or str(numero) in titulo else f"{cabeca}: {titulo}"


def entradas(pasta_dados: Path, execucoes: int = EXECUCOES_NO_FEED) -> list[dict[str, Any]]:
    """Lê as entradas do feed nas execuções mais recentes, da mais nova para a mais antiga.

    Args:
        pasta_dados: Pasta ``data``, com ``execucoes/<nome>/resultado.json``.
        execucoes: Quantas execuções ler.

    Returns:
        Entradas com ``id``, ``titulo``, ``link``, ``data`` e ``resumo``, no máximo ``MAXIMO_ENTRADAS``.
    """
    pastas = sorted((pasta_dados / "execucoes").glob("*/resultado.json"), reverse=True)[:execucoes]
    lidas: list[dict[str, Any]] = []
    for arquivo in pastas:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        nome = dados["execucao"]
        data = data_da_execucao(nome)
        for cidade in dados["cidades"]:
            novidades = cidade.get("novidades")
            if not novidades or not novidades.get("comparada"):
                continue
            host = cidade["host"]
            prefixo = f"tag:pauloh7.github.io,2026:sentinela-editais/{nome}/{quote(cidade['cidade'])}"
            for edital in novidades["novos"]:
                lidas.append({
                    "id": f"{prefixo}/{edital['id_portal']}/novo",
                    "titulo": f"{cidade['cidade']}: {_titulo_edital(edital)}",
                    "link": url_edital(host, edital["id_portal"]),
                    "data": data,
                    "resumo": "; ".join(
                        str(p) for p in (f"situação: {edital.get('situacao')}", edital.get("descricao")) if p
                    ),
                })
            for alterado in novidades["alterados"]:
                lidas.append({
                    "id": f"{prefixo}/{alterado['id_portal']}/alterado",
                    "titulo": f"{cidade['cidade']} (alterado): {alterado['titulo']}",
                    "link": url_edital(host, alterado["id_portal"]),
                    "data": data,
                    "resumo": "; ".join(f"{m['campo']}: {m['antes']} → {m['depois']}" for m in alterado["mudancas"]),
                })
    return lidas[:MAXIMO_ENTRADAS]


def gerar_feed(pasta_dados: Path, destino: Path, url_site: str = URL_SITE) -> Path:
    """Grava o feed Atom das novidades.

    Args:
        pasta_dados: Pasta ``data`` com as execuções.
        destino: Pasta onde gravar ``novidades.xml``.
        url_site: Endereço do site publicado, terminado em ``/``.

    Returns:
        O caminho do feed gerado.

    Raises:
        FileNotFoundError: Se a pasta de dados não tem nenhuma execução.
    """
    if not any((pasta_dados / "execucoes").glob("*/resultado.json")):
        raise FileNotFoundError(f"sem execuções em {pasta_dados / 'execucoes'}")
    ultima = sorted((pasta_dados / "execucoes").glob("*/resultado.json"))[-1].parent.name
    ElementTree.register_namespace("", ATOM)

    def filho(pai: ElementTree.Element, nome: str, texto: str | None = None, **atributos: str) -> ElementTree.Element:
        """Cria um elemento Atom dentro de ``pai``."""
        elemento = ElementTree.SubElement(pai, f"{{{ATOM}}}{nome}", atributos)
        if texto is not None:
            elemento.text = texto
        return elemento

    feed = ElementTree.Element(f"{{{ATOM}}}feed")
    filho(feed, "title", "Sentinela de editais: novidades")
    filho(feed, "subtitle", "Editais novos e alterados nos portais das prefeituras, desde a última coleta aprovada.")
    filho(feed, "id", url_site + ARQUIVO_FEED)
    filho(feed, "link", href=url_site + ARQUIVO_FEED, rel="self", type="application/atom+xml")
    filho(feed, "link", href=url_site, rel="alternate", type="text/html")
    filho(feed, "updated", data_da_execucao(ultima).isoformat())
    autor = filho(feed, "author")
    filho(autor, "name", "sentinela-editais")
    for entrada in entradas(pasta_dados):
        item = filho(feed, "entry")
        filho(item, "id", entrada["id"])
        filho(item, "title", entrada["titulo"])
        filho(item, "link", href=entrada["link"], rel="alternate")
        filho(item, "updated", entrada["data"].isoformat())
        if entrada["resumo"]:
            filho(item, "summary", entrada["resumo"])
    destino.mkdir(parents=True, exist_ok=True)
    caminho = destino / ARQUIVO_FEED
    ElementTree.ElementTree(feed).write(caminho, encoding="utf-8", xml_declaration=True)
    return caminho

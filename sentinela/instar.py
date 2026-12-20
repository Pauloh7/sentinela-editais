"""Leitura da listagem de editais e do CSV de exportação dos portais Instar.

O leitor só extrai; quem decide se a extração é confiável é ``verificacao``.
Tudo o que não bate com a estrutura conhecida vira um texto em ``problemas``,
nunca um item silenciosamente descartado.
"""

from __future__ import annotations

import html
import re

from parsel import Selector

from sentinela.modelos import Edital, LinhaCsv, PaginaLida
from sentinela.texto import normalizar

ITENS_POR_PAGINA = 50
"""Tamanho de página observado nos portais Instar em 18/12/2026."""

ROTULOS_CONHECIDOS: frozenset[str] = frozenset(
    {
        "Nº Licitação",
        "Nº Edital",
        "Nº Processo",
        "Postagem",
        "Realização",
        "Modalidade",
        "Situação",
        "Valor Estimado",
        "Valor Homologado",
    }
)
"""Rótulos vistos nas listagens.

Os dois de valor aparecem em parte dos portais (14 das 99 candidatas testadas em
20/12/2026); quando aparecem, são comparados com as colunas do CSV.
"""

CABECALHO_CSV: tuple[str, ...] = (
    "Título",
    "Descrição",
    "Nº Licitação",
    "Nº Edital",
    "Nº Processo",
    "Postagem",
    "Realização",
    "Modalidade",
    "Situação",
    "Valor Estimado",
    "Valor Homologado",
    "Data Atualização",
    "",
)
"""Cabeçalho do CSV, já normalizado (o original tem espaço antes de ``Nº Edital``)."""

_COLUNAS_FIXAS_CSV = len(CABECALHO_CSV) - 2
_LINK_DETALHE = re.compile(r"^/portal/editais/0/1/(\d+)/?$")
_LINK_DETALHE_QUALQUER = re.compile(r"^(?:https?://[^/]+)?/portal/editais/0/1/(\d+)/?$")
_ID_ITEM = re.compile(r"^ed(\d+)$")
_DATA_CSV = re.compile(r"^\d{2}/\d{2}/\d{4}")


class ErroEstrutura(Exception):
    """A página ou o CSV não têm a estrutura mínima para qualquer leitura."""


def url_pagina(host: str, numero_pagina: int) -> str:
    """Monta a URL de uma página da listagem completa, sem filtros.

    Args:
        host: Esquema e domínio do portal, sem barra no fim.
        numero_pagina: Página, a partir de 1.

    Returns:
        A URL da página.
    """
    return f"{host}/portal/editais/{numero_pagina}/1/0/0/0/0/0/0/0/data-realizacao-decrescente/0"


def _texto(seletor: Selector) -> str:
    """Junta e normaliza todo o texto de um nó.

    Args:
        seletor: Nó já selecionado.

    Returns:
        Texto normalizado.
    """
    return normalizar(" ".join(seletor.xpath(".//text()").getall()))


def _ler_campos(item: Selector) -> tuple[dict[str, str], list[str]]:
    """Lê os pares rótulo → valor de um item da listagem.

    Args:
        item: O ``div.ed_edital``.

    Returns:
        Os campos e a lista de problemas encontrados (linha sem rótulo, rótulo repetido).
    """
    campos: dict[str, str] = {}
    problemas: list[str] = []
    for linha in item.css("div.ed_info_edital > div"):
        rotulos = linha.css("span.sw_lato_bold")
        if not rotulos:
            problemas.append(f"linha de informação sem rótulo: {_texto(linha)[:80]!r}")
            continue
        rotulo = _texto(rotulos[0]).rstrip(":").strip()
        valor = normalizar(
            " ".join(
                _texto(span)
                for span in linha.xpath("./span")
                if span.root is not rotulos[0].root
            )
        )
        if rotulo in campos:
            problemas.append(f"rótulo repetido no item: {rotulo!r}")
            continue
        campos[rotulo] = valor
    return campos, problemas


def _ler_item(item: Selector) -> tuple[Edital | None, list[str]]:
    """Lê um item da listagem.

    Args:
        item: O ``div.ed_edital``.

    Returns:
        O edital (ou ``None`` se nem o identificador pôde ser lido) e os problemas do item.
    """
    problemas: list[str] = []
    casamento_id = _ID_ITEM.match(item.attrib.get("id", ""))
    if not casamento_id:
        return None, [f"item sem id reconhecível: {item.attrib.get('id')!r}"]
    id_portal = int(casamento_id.group(1))

    ids_links = {
        int(m.group(1))
        for href in item.css("a::attr(href)").getall()
        if (m := _LINK_DETALHE.match(href))
    }
    if ids_links != {id_portal}:
        problemas.append(f"ed{id_portal}: link de detalhe aponta para {sorted(ids_links)}")

    titulos = item.css(".ed_titulo_edital")
    if len(titulos) != 1:
        problemas.append(f"ed{id_portal}: {len(titulos)} nós de título")
    titulo = _texto(titulos[0]) if titulos else ""

    descricoes = item.css(".ed_descricao_edital")
    if len(descricoes) != 1:
        problemas.append(f"ed{id_portal}: {len(descricoes)} nós de descrição")
    descricao = _texto(descricoes[0]) if descricoes else ""

    campos, problemas_campos = _ler_campos(item)
    problemas.extend(f"ed{id_portal}: {p}" for p in problemas_campos)

    atualizacao = item.css(".ed_atualizacao_edital")
    atualizado_em = None
    if atualizacao:
        atualizado_em = re.sub(r"^Atualizado em:\s*", "", _texto(atualizacao[0]))

    edital = Edital(
        id_portal=id_portal,
        titulo=titulo,
        descricao=descricao,
        campos=campos,
        situacao=campos.get("Situação"),
        atualizado_em=atualizado_em,
        restrito=bool(item.css(".ed_restricao_edital")),
        rotulos_desconhecidos=sorted(set(campos) - ROTULOS_CONHECIDOS),
    )
    return edital, problemas


def _estrutura(area: Selector, editais: list[Edital]) -> list[str]:
    """Lista os elementos estruturais da listagem, sem o conteúdo dos editais.

    Entram as classes ``ed_*``/``sw_*`` usadas dentro da área de listagem
    (prefixo ``classe:``) e os rótulos dos campos (prefixo ``rotulo:``).

    Args:
        area: A ``div.ed_area_listagem_editais``.
        editais: Editais lidos da página.

    Returns:
        Os elementos, em ordem alfabética.
    """
    classes = {
        f"classe:{token}"
        for valor in area.xpath(".//@class").getall()
        for token in valor.split()
        if token.startswith(("ed_", "sw_"))
    }
    rotulos = {f"rotulo:{rotulo}" for edital in editais for rotulo in edital.campos}
    return sorted(classes | rotulos)


def ler_pagina(html: str, url: str, numero_pagina: int) -> PaginaLida:
    """Lê uma página da listagem de editais.

    Args:
        html: HTML da página, já decodificado.
        url: URL de onde a página veio.
        numero_pagina: Número da página pedida.

    Returns:
        O conteúdo lido e os problemas de leitura.

    Raises:
        ErroEstrutura: Se a área de listagem não existir ou existir mais de uma vez.
    """
    seletor = Selector(text=html)
    areas = seletor.css("div.ed_area_listagem_editais")
    if len(areas) != 1:
        raise ErroEstrutura(f"{len(areas)} áreas de listagem na página")
    area = areas[0]
    problemas: list[str] = []

    textos_total = area.css("span.sw_qtde_resultados::text").getall()
    total_informado: int | None = None
    if len(textos_total) == 1 and normalizar(textos_total[0]).isdigit():
        total_informado = int(normalizar(textos_total[0]))
    else:
        problemas.append(f"total de resultados ilegível: {textos_total!r}")

    mensagem = normalizar(
        " ".join(
            area.css("div.sw_info_resultado_busca span:not(.sw_qtde_resultados)::text").getall()
        )
    )

    total_paginas: int | None = None
    atributo_paginas = seletor.css("#campoPaginacao::attr(data-total-paginas)").get()
    if atributo_paginas is not None:
        if atributo_paginas.isdigit():
            total_paginas = int(atributo_paginas)
        else:
            problemas.append(f"total de páginas ilegível: {atributo_paginas!r}")

    editais: list[Edital] = []
    for item in area.css("div.ed_edital"):
        edital, problemas_item = _ler_item(item)
        problemas.extend(problemas_item)
        if edital is not None:
            editais.append(edital)

    ids_ancoras = {
        int(m.group(1))
        for href in area.css("a::attr(href)").getall()
        if (m := _LINK_DETALHE_QUALQUER.match(href))
    }
    ids_na_pagina = {
        int(m.group(1))
        for href in seletor.css("a::attr(href)").getall()
        if (m := _LINK_DETALHE_QUALQUER.match(href))
    }
    itens_fora = len(seletor.css("div.ed_edital")) - len(area.css("div.ed_edital"))
    if ids_na_pagina != ids_ancoras or itens_fora:
        fora = sorted(ids_na_pagina - ids_ancoras)
        problemas.append(f"edital fora da área de listagem: links {fora[:10]}, {itens_fora} item(ns)")

    ids_itens = {e.id_portal for e in editais}
    if ids_ancoras != ids_itens:
        so_ancora = sorted(ids_ancoras - ids_itens)
        so_item = sorted(ids_itens - ids_ancoras)
        problemas.append(
            f"links de detalhe e itens não batem: só link {so_ancora[:10]}, só item {so_item[:10]}"
        )

    return PaginaLida(
        url=url,
        numero_pagina=numero_pagina,
        total_informado=total_informado,
        mensagem_resultado=mensagem,
        total_paginas_informado=total_paginas,
        editais=editais,
        qtde_ancoras=len(ids_ancoras),
        estrutura=_estrutura(area, editais),
        problemas=problemas,
    )


def _registros_csv(texto: str) -> list[list[str]]:
    """Remonta os registros do CSV, que pode ter quebra de linha dentro da descrição.

    O portal não põe aspas: uma descrição com quebra de linha parte o registro
    em várias linhas físicas. Um registro só termina quando juntou ao menos as
    13 colunas, acaba em ``;`` e tem a coluna de postagem vazia ou com data.

    Args:
        texto: Conteúdo do CSV, já decodificado.

    Returns:
        Os registros (cabeçalho incluído), cada um como lista de campos.

    Raises:
        ErroEstrutura: Se o arquivo terminar no meio de um registro.
    """
    registros: list[list[str]] = []
    pendente: list[str] = []
    for fisica in texto.split("\n"):
        fisica = fisica.rstrip("\r")
        if not pendente and not fisica:
            continue
        pendente.append(fisica)
        campos = "\n".join(pendente).split(";")
        if not registros:
            registros.append(campos)
            pendente = []
            continue
        if len(campos) < len(CABECALHO_CSV) or campos[-1] != "":
            continue
        postagem = normalizar(campos[-_COLUNAS_FIXAS_CSV + 3])
        if postagem and not _DATA_CSV.match(postagem):
            continue
        registros.append(campos)
        pendente = []
    if pendente:
        raise ErroEstrutura(f"CSV termina no meio de um registro: {pendente[0][:80]!r}")
    return registros


def ler_csv(conteudo: bytes) -> list[LinhaCsv]:
    """Lê o CSV de exportação de uma página.

    O portal não põe aspas, a descrição pode conter ``;`` e quebra de linha, e os
    textos vêm com entidades HTML (``&#39;``). Por isso os registros são remontados,
    as 11 colunas da direita são lidas pela posição a partir do fim, o que sobra à
    esquerda fica junto como "título;descrição", e as entidades são desfeitas.

    Args:
        conteudo: Bytes do ``/csv.php``.

    Returns:
        As linhas de dados, na ordem do arquivo.

    Raises:
        ErroEstrutura: Se a codificação, o cabeçalho ou algum registro não tiver o formato esperado.
    """
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError as erro:
        raise ErroEstrutura(f"CSV não é UTF-8: {erro}") from erro
    registros = _registros_csv(texto)
    if not registros:
        raise ErroEstrutura("CSV vazio, sem cabeçalho")
    cabecalho = tuple(normalizar(c) for c in registros[0])
    if cabecalho != CABECALHO_CSV:
        raise ErroEstrutura(f"cabeçalho do CSV diferente do conhecido: {cabecalho!r}")

    resultado: list[LinhaCsv] = []
    for registro in registros[1:]:
        fixas = [normalizar(html.unescape(c)) for c in registro[-_COLUNAS_FIXAS_CSV:]]
        resultado.append(
            LinhaCsv(
                titulo_e_descricao=normalizar(html.unescape(";".join(registro[:-_COLUNAS_FIXAS_CSV]))),
                numero_licitacao=fixas[0],
                numero_edital=fixas[1],
                numero_processo=fixas[2],
                postagem=fixas[3],
                realizacao=fixas[4],
                modalidade=fixas[5],
                situacao=fixas[6],
                valor_estimado=fixas[7],
                valor_homologado=fixas[8],
                atualizado_em=fixas[9],
            )
        )
    return resultado

"""Teste de mutação: alterações plausíveis do portal nunca podem sair como sucesso.

Cada mutação parte da página e do CSV reais (Andradina, 18/12/2026, ajustados
para página única) ou da página vazia real de Belford Roxo, e muda uma coisa só.
O teste exige que o veredito não seja ``ok`` nem ``vazio_confirmado``: se uma
mutação passar, o raspador entregaria dado errado como certo.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest

from conftest import como_pagina_unica, ler_fixture, ler_fixture_bytes, verificar_uma_pagina
from sentinela.instar import ErroEstrutura
from sentinela.modelos import Veredito

Mutacao = Callable[[str, bytes], tuple[str, bytes | None]]

_INICIO_ITEM = re.compile(r'<div\s+class="ed_edital"')
_TAG_DIV = re.compile(r"<div\b|</div>")


def _blocos(html: str) -> list[tuple[int, int]]:
    """Acha início e fim de cada ``div.ed_edital``, casando as tags ``div``.

    Args:
        html: HTML da listagem.

    Returns:
        Pares (início, fim) de cada item, na ordem.
    """
    blocos = []
    for inicio in _INICIO_ITEM.finditer(html):
        profundidade = 0
        for tag in _TAG_DIV.finditer(html, inicio.start()):
            profundidade += 1 if tag.group(0) == "<div" else -1
            if profundidade == 0:
                blocos.append((inicio.start(), tag.end()))
                break
    return blocos


def _no_item(indice: int, troca: Callable[[str], str]) -> Callable[[str], str]:
    """Aplica uma troca de texto só dentro de um item.

    Args:
        indice: Posição do item (negativo conta do fim).
        troca: Função que recebe e devolve o HTML do item.

    Returns:
        Função que recebe e devolve o HTML da página inteira.
    """
    def aplicar(html: str) -> str:
        inicio, fim = _blocos(html)[indice]
        return html[:inicio] + troca(html[inicio:fim]) + html[fim:]
    return aplicar


def _sem_item(indice: int) -> Callable[[str], str]:
    """Remove um item da listagem.

    Args:
        indice: Posição do item (negativo conta do fim).

    Returns:
        Função que recebe e devolve o HTML da página.
    """
    def aplicar(html: str) -> str:
        inicio, fim = _blocos(html)[indice]
        return html[:inicio] + html[fim:]
    return aplicar


def _troca_itens(a: int, b: int) -> Callable[[str], str]:
    """Troca dois itens de lugar.

    Args:
        a: Posição do primeiro item.
        b: Posição do segundo item (maior que ``a``).

    Returns:
        Função que recebe e devolve o HTML da página.
    """
    def aplicar(html: str) -> str:
        blocos = _blocos(html)
        (ia, fa), (ib, fb) = blocos[a], blocos[b]
        return html[:ia] + html[ib:fb] + html[fa:ib] + html[ia:fa] + html[fb:]
    return aplicar


def _duplica_primeiro_no_segundo(html: str) -> str:
    """Põe uma cópia do primeiro item no lugar do segundo.

    Args:
        html: HTML da página.

    Returns:
        O HTML com o item repetido.
    """
    (i1, f1), (i2, f2) = _blocos(html)[:2]
    return html[:i2] + html[i1:f1] + html[f2:]


def _valor_do_rotulo(rotulo: str, novo: str) -> Callable[[str], str]:
    """Troca o valor que acompanha um rótulo dentro de um item.

    Args:
        rotulo: Texto do rótulo, como ``Nº Processo``.
        novo: Valor que entra no lugar.

    Returns:
        Função que recebe e devolve o HTML do item.
    """
    padrao = re.compile(rf"({re.escape(rotulo)}:</span>\s*<span[^>]*>)[^<]*(</span>)")
    return lambda bloco: padrao.sub(rf"\g<1>{novo}\g<2>", bloco, count=1)


def _so_html(troca: Callable[[str], str]) -> Mutacao:
    """Mutação que mexe só no HTML e mantém o CSV real.

    Args:
        troca: Função que altera o HTML.

    Returns:
        A mutação.
    """
    return lambda html, csv: (troca(html), csv)


def _so_csv(troca: Callable[[list[str]], list[str]]) -> Mutacao:
    """Mutação que mexe só nas linhas do CSV e mantém o HTML real.

    Args:
        troca: Função que recebe e devolve as linhas físicas do CSV.

    Returns:
        A mutação.
    """
    def aplicar(html: str, csv: bytes) -> tuple[str, bytes]:
        linhas = csv.decode("utf-8-sig").split("\n")
        return html, "\n".join(troca(linhas)).encode("utf-8")
    return aplicar


def _troca_campos_csv(linhas: list[str], a: int, b: int) -> list[str]:
    """Troca dois campos de lugar em todas as linhas de dados do CSV.

    Args:
        linhas: Linhas físicas do CSV.
        a: Índice do primeiro campo, contado do fim.
        b: Índice do segundo campo, contado do fim.

    Returns:
        As linhas alteradas.
    """
    saida = [linhas[0]]
    for linha in linhas[1:]:
        campos = linha.split(";")
        if len(campos) > 12:
            campos[a], campos[b] = campos[b], campos[a]
        saida.append(";".join(campos))
    return saida


MUTACOES_PAGINA: dict[str, Mutacao] = {
    "sem o primeiro item": _so_html(_sem_item(0)),
    "sem um item do meio": _so_html(_sem_item(25)),
    "sem o último item": _so_html(_sem_item(-1)),
    "classe dos itens trocada": _so_html(lambda h: h.replace('class="ed_edital"', 'class="ed_edital_v2"')),
    "classe do título trocada": _so_html(lambda h: h.replace("ed_titulo_edital", "ed_titulo")),
    "total some da página": _so_html(lambda h: re.sub(r'<span class="sw_qtde_resultados">\d+</span>', "", h)),
    "total informado menor": _so_html(lambda h: h.replace('sw_qtde_resultados">50<', 'sw_qtde_resultados">49<')),
    "mensagem de vazio com itens na página": _so_html(
        lambda h: h.replace("<span>editais encontrados</span>", "<span>Nenhum edital foi encontrado</span>")
    ),
    "rótulo Situação vira Status no item do meio": _so_html(
        _no_item(25, lambda b: b.replace("Situação:</span>", "Status:</span>"))
    ),
    "Nº Processo vazio no último item": _so_html(_no_item(-1, _valor_do_rotulo("Nº Processo", ""))),
    "Situação vazia no primeiro item": _so_html(_no_item(0, _valor_do_rotulo("Situação", ""))),
    "postagem em formato novo no primeiro item": _so_html(
        _no_item(0, _valor_do_rotulo("Postagem", "2025-08-25T16:30"))
    ),
    "item repetido no lugar do seguinte": _so_html(_duplica_primeiro_no_segundo),
    "dois itens trocados de lugar": _so_html(_troca_itens(10, 11)),
    "link de detalhe aponta para outro edital": _so_html(
        _no_item(5, lambda b: re.sub(r'href="/portal/editais/0/1/\d+/"', 'href="/portal/editais/0/1/1/"', b, count=1))
    ),
    "título vazio no último item": _so_html(
        _no_item(-1, lambda b: re.sub(r'(class="ed_titulo_edital[^"]*">)[^<]*', r"\g<1>", b, count=1))
    ),
    "título do item do meio ganha uma palavra": _so_html(
        _no_item(25, lambda b: re.sub(r'(class="ed_titulo_edital[^"]*">)', r"\g<1>NOVO ", b, count=1))
    ),
    "descrição alterada no item do meio": _so_html(
        _no_item(25, lambda b: re.sub(r'(class="ed_descricao_edital[^"]*">)', r"\g<1>ALTERADO ", b, count=1))
    ),
    "CSV sem a última linha": _so_csv(lambda ls: [linha for linha in ls if linha.strip()][:-1]),
    "CSV com título trocado no meio": _so_csv(lambda ls: ls[:26] + ["X" + ls[26]] + ls[27:]),
    "CSV com postagem e realização trocadas": _so_csv(lambda ls: _troca_campos_csv(ls, -8, -7)),
    "CSV cortado no meio de um registro": lambda h, c: (h, c[: len(c) // 2]),
    "CSV só com o cabeçalho": _so_csv(lambda ls: ls[:1]),
    "CSV não baixado": lambda h, c: (h, None),
}


@pytest.mark.parametrize("nome", list(MUTACOES_PAGINA))
def test_mutacao_da_pagina_cheia_nao_sai_ok(nome: str, pagina_unica: str, csv_pagina_unica: bytes) -> None:
    """Nenhuma mutação da página com 50 editais pode sair como sucesso."""
    html, csv = MUTACOES_PAGINA[nome](pagina_unica, csv_pagina_unica)
    try:
        resultado = verificar_uma_pagina(html, csv)
    except ErroEstrutura:
        return
    assert resultado.veredito not in (Veredito.OK, Veredito.VAZIO_CONFIRMADO), nome
    assert any(a.gravidade == Veredito.ERRO for a in resultado.achados), resultado.achados


def _vazio() -> str:
    """Página vazia real de Belford Roxo (18/12/2026)."""
    return ler_fixture("belfordroxo_p1.html")


def _item_real() -> str:
    """Um item real (Inocência, 18/12/2026) para injetar numa página vazia."""
    html = ler_fixture("inocencia_p1.html")
    inicio, fim = _blocos(html)[0]
    return html[inicio:fim]


MUTACOES_VAZIO: dict[str, Callable[[str], str]] = {
    "sem a mensagem de vazio": lambda h: h.replace("<span>Nenhum edital foi encontrado</span>", ""),
    "mensagem de indisponibilidade no lugar": lambda h: h.replace(
        "Nenhum edital foi encontrado", "Serviço temporariamente indisponível"
    ),
    "total 0 com um item na página": lambda h: h.replace(
        "<!-- FIM LISTAGENS DOS EDITIAS -->", _item_real() + "<!-- FIM LISTAGENS DOS EDITIAS -->"
    ),
    "frase de vazio solta fora da área de resultado": lambda h: h.replace(
        "<span>Nenhum edital foi encontrado</span>", ""
    ).replace("<body", "<p>Nenhum edital foi encontrado</p><body", 1),
    "área de listagem ausente": lambda h: h.replace("ed_area_listagem_editais", "ed_area_aviso"),
}


@pytest.mark.parametrize("nome", list(MUTACOES_VAZIO))
def test_mutacao_da_pagina_vazia_nao_vira_vazio_confirmado(nome: str) -> None:
    """Nenhuma mutação da página vazia pode sair como vazio confirmado."""
    cabecalho = ler_fixture_bytes("andradina_p1.csv").splitlines(keepends=True)[0]
    html = MUTACOES_VAZIO[nome](_vazio())
    assert html != _vazio(), "a mutação não alterou nada"
    try:
        resultado = verificar_uma_pagina(html, cabecalho)
    except ErroEstrutura:
        return
    assert resultado.veredito not in (Veredito.OK, Veredito.VAZIO_CONFIRMADO), nome


def test_mutacoes_alteram_a_pagina(pagina_unica: str, csv_pagina_unica: bytes) -> None:
    """Toda mutação muda de fato a página ou o CSV (uma troca que não casou passaria em branco)."""
    for nome, mutacao in MUTACOES_PAGINA.items():
        assert mutacao(pagina_unica, csv_pagina_unica) != (pagina_unica, csv_pagina_unica), nome


def test_pagina_unica_e_coerente() -> None:
    """O ajuste para página única deixa a página com total 50 e sem paginação."""
    html = como_pagina_unica(ler_fixture("andradina_p1.html"))
    assert 'sw_qtde_resultados">50<' in html
    assert 'id="campoPaginacao"' not in html

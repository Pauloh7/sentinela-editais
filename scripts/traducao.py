"""Rótulos em inglês para as tabelas do README.

O código, a linha de comando e o painel falam português; o README principal é em inglês. Os scripts que geram as
tabelas traduzem cada rótulo pelos dicionários abaixo. Rótulo que não está neles levanta ``KeyError``: mutação ou
regra nova precisa ganhar tradução antes de a tabela ser gerada de novo, em vez de sair em português.
"""

from __future__ import annotations

import re

MUTACOES: dict[str, str] = {
    "sem o primeiro item": "first item removed",
    "sem um item do meio": "a middle item removed",
    "sem o último item": "last item removed",
    "classe dos itens trocada": "item class renamed",
    "classe do título trocada": "title class renamed",
    "total some da página": "total removed from the page",
    "total informado menor": "reported total lowered",
    "mensagem de vazio com itens na página": "\"no results\" message with items on the page",
    "rótulo Situação vira Status no item do meio": "label \"Situação\" becomes \"Status\" in a middle item",
    "Nº Processo vazio no último item": "empty \"Nº Processo\" in the last item",
    "Situação vazia no primeiro item": "empty \"Situação\" in the first item",
    "postagem em formato novo no primeiro item": "new posting date format in the first item",
    "item repetido no lugar do seguinte": "item duplicated over the next one",
    "dois itens trocados de lugar": "two items swapped",
    "link de detalhe aponta para outro edital": "detail link points to another notice",
    "título vazio no último item": "empty title in the last item",
    "título do item do meio ganha uma palavra": "extra word in a middle item's title",
    "descrição alterada no item do meio": "description changed in a middle item",
    "CSV sem a última linha": "CSV missing its last row",
    "CSV com título trocado no meio": "CSV with a changed title in the middle",
    "CSV com postagem e realização trocadas": "CSV with posting and opening dates swapped",
    "CSV cortado no meio de um registro": "CSV cut in the middle of a record",
    "CSV só com o cabeçalho": "CSV with only the header",
    "CSV não baixado": "CSV not downloaded",
    "sem a mensagem de vazio": "\"no results\" message removed",
    "mensagem de indisponibilidade no lugar": "\"unavailable\" message instead",
    "total 0 com um item na página": "total 0 with one item on the page",
    "frase de vazio solta fora da área de resultado": "\"no results\" phrase outside the result area",
    "área de listagem ausente": "listing area missing",
}

REGRAS: dict[str, str] = {
    "CSV": "CSV",
    "coleta": "collection",
    "contrato": "contract",
    "estrutura": "structure",
    "histórico": "history",
    "itens por página": "items per page",
    "leitura": "parsing",
    "mensagem": "message",
    "paginação": "pagination",
    "robots": "robots.txt",
    "total": "total",
    "unicidade": "uniqueness",
    "vazio": "empty",
}

DETALHES_ESTRUTURA: dict[str, str] = {
    "0 áreas de listagem na página": "0 listing areas on the page",
}

PADROES_PNCP: dict[str, str] = {
    "processo sem ano": "process without the year",
    "números trocados": "numbers swapped",
    "processo repete o número": "process repeats the number",
}

GRUPOS_PNCP: dict[str, str] = {
    "compras": "purchases",
    "achadas pelo número e processo": "matched by number and process",
    "mesmo processo, outro número no portal": "same process, another number on the portal",
    "sem chave para casar": "no key to match",
    "não achadas com disputa (pregão, concorrência…)": "not found, competitive (pregão, concorrência…)",
    "não achadas diretas (dispensa, inexigibilidade…)": "not found, direct awards (dispensa, inexigibilidade…)",
}

_APROXIMADA = re.compile(r"achadas com processo sem ano \((?P<padrao>.+)\)")


def regra(texto: str) -> str:
    """Traduz o rótulo de uma regra, junto com o detalhe que a regra de estrutura traz entre parênteses.

    Args:
        texto: Rótulo como a verificação informa, ex. ``estrutura (0 áreas de listagem na página)``.

    Returns:
        O rótulo em inglês.
    """
    nome, _, detalhe = texto.partition(" (")
    if not detalhe:
        return REGRAS[nome]
    return f"{REGRAS[nome]} ({DETALHES_ESTRUTURA[detalhe.removesuffix(')')]})"


def grupo_pncp(texto: str) -> str:
    """Traduz uma frase ``grupo: quantidade`` do resumo do cruzamento com o PNCP.

    Args:
        texto: Frase gerada por ``resumo_cruzamento``, ex. ``compras: 260``.

    Returns:
        A frase em inglês.
    """
    rotulo, _, qtde = texto.rpartition(": ")
    aproximada = _APROXIMADA.fullmatch(rotulo)
    if aproximada:
        return f"matched with process lacking the year ({PADROES_PNCP[aproximada['padrao']]}): {qtde}"
    return f"{GRUPOS_PNCP[rotulo]}: {qtde}"


SITUACOES_PNCP: dict[str, str] = {
    "não consultado (coleta com --sem-pncp)": "not queried (collected with --sem-pncp)",
    "não consultado (sem CNPJ)": "not queried (no CNPJ)",
}

_FALHOU = re.compile(r"falhou \((?P<qtde>\d+) consultas?\)")


def situacao_pncp(texto: str) -> str:
    """Traduz o resumo do PNCP de uma cidade, como ``situacao_pncp`` do painel o escreve.

    Args:
        texto: Resumo: não consultado, falhou ou os grupos do cruzamento separados por ``; ``.

    Returns:
        O resumo em inglês.
    """
    if texto in SITUACOES_PNCP:
        return SITUACOES_PNCP[texto]
    falhou = _FALHOU.fullmatch(texto)
    if falhou:
        qtde = int(falhou["qtde"])
        return f"failed ({qtde} quer{'ies' if qtde > 1 else 'y'})"
    return "; ".join(grupo_pncp(grupo) for grupo in texto.split("; "))

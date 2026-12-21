"""Portuguese labels for the tables of README.pt-BR.md and docs/*.pt-BR.md.

The code, the CLI and the panel are in English; the Portuguese documents translate each label of the generated
tables with the dictionaries below. A label missing from them raises ``KeyError``: a new mutation or rule needs a
translation before the table is generated again, instead of coming out in English.
"""

from __future__ import annotations

import re

MUTATIONS: dict[str, str] = {
    "first item removed": "sem o primeiro item",
    "a middle item removed": "sem um item do meio",
    "last item removed": "sem o último item",
    "item class renamed": "classe dos itens trocada",
    "title class renamed": "classe do título trocada",
    "total removed from the page": "total some da página",
    "reported total lowered": "total informado menor",
    '"no results" message with items on the page': "mensagem de vazio com itens na página",
    'label "Situação" becomes "Status" in a middle item': "rótulo Situação vira Status no item do meio",
    'empty "Nº Processo" in the last item': "Nº Processo vazio no último item",
    'empty "Situação" in the first item': "Situação vazia no primeiro item",
    "new posting date format in the first item": "postagem em formato novo no primeiro item",
    "item duplicated over the next one": "item repetido no lugar do seguinte",
    "two items swapped": "dois itens trocados de lugar",
    "detail link points to another notice": "link de detalhe aponta para outro edital",
    "empty title in the last item": "título vazio no último item",
    "extra word in a middle item's title": "título do item do meio ganha uma palavra",
    "description changed in a middle item": "descrição alterada no item do meio",
    "CSV missing its last row": "CSV sem a última linha",
    "CSV with a changed title in the middle": "CSV com título trocado no meio",
    "CSV with posting and opening dates swapped": "CSV com postagem e realização trocadas",
    "CSV cut in the middle of a record": "CSV cortado no meio de um registro",
    "CSV with only the header": "CSV só com o cabeçalho",
    "CSV not downloaded": "CSV não baixado",
    '"no results" message removed': "sem a mensagem de vazio",
    '"unavailable" message instead': "mensagem de indisponibilidade no lugar",
    "total 0 with one item on the page": "total 0 com um item na página",
    '"no results" phrase outside the result area': "frase de vazio solta fora da área de resultado",
    "listing area missing": "área de listagem ausente",
}

RULES: dict[str, str] = {
    "CSV": "CSV",
    "collection": "coleta",
    "contract": "contrato",
    "structure": "estrutura",
    "history": "histórico",
    "items per page": "itens por página",
    "parsing": "leitura",
    "message": "mensagem",
    "pagination": "paginação",
    "robots": "robots",
    "total": "total",
    "uniqueness": "unicidade",
    "empty": "vazio",
}

STRUCTURE_DETAILS: dict[str, str] = {
    "0 listing areas on the page": "0 áreas de listagem na página",
}

PNCP_PATTERNS: dict[str, str] = {
    "process without the year": "processo sem ano",
    "numbers swapped": "números trocados",
    "process repeats the number": "processo repete o número",
    "one number and the subject": "um número e o objeto",
}

PNCP_GROUPS: dict[str, str] = {
    "purchases": "compras",
    "matched by number and process": "achadas pelo número e processo",
    "same process, another number on the portal": "mesmo processo, outro número no portal",
    "no key to match": "sem chave para casar",
    "not found, competitive (pregão, concorrência…)": "não achadas com disputa (pregão, concorrência…)",
    "not found, direct awards (dispensa, inexigibilidade…)": "não achadas diretas (dispensa, inexigibilidade…)",
}

PNCP_STATUSES: dict[str, str] = {
    "not queried (collected with --no-pncp)": "não consultado (coleta com --no-pncp)",
    "not queried (no CNPJ)": "não consultado (sem CNPJ)",
}

_LOOSE = re.compile(r"matched by a looser key \((?P<pattern>.+)\)")
_FAILED = re.compile(r"failed \((?P<count>\d+) quer(?:y|ies)\)")


def rule(text: str) -> str:
    """Translates a rule name, along with the detail the structure rule carries in parentheses.

    Args:
        text: Rule as the verification reports it, e.g. ``structure (0 listing areas on the page)``.

    Returns:
        The label in Portuguese.
    """
    name, _, detail = text.partition(" (")
    if not detail:
        return RULES[name]
    return f"{RULES[name]} ({STRUCTURE_DETAILS[detail.removesuffix(')')]})"


def pncp_group(text: str) -> str:
    """Translates one ``group: count`` phrase of the PNCP cross-check summary.

    Args:
        text: Phrase written by ``cross_check_summary``, e.g. ``purchases: 260``.

    Returns:
        The phrase in Portuguese.
    """
    label, _, count = text.rpartition(": ")
    loose = _LOOSE.fullmatch(label)
    if loose:
        return f"achadas por chave mais fraca ({PNCP_PATTERNS[loose['pattern']]}): {count}"
    return f"{PNCP_GROUPS[label]}: {count}"


def pncp_status(text: str) -> str:
    """Translates a city's PNCP summary, as ``pncp_status`` of the panel writes it.

    Args:
        text: Summary: not queried, failed, or the cross-check groups separated by ``; ``.

    Returns:
        The summary in Portuguese.
    """
    if text in PNCP_STATUSES:
        return PNCP_STATUSES[text]
    failed = _FAILED.fullmatch(text)
    if failed:
        count = int(failed["count"])
        return f"falhou ({count} consulta{'s' if count > 1 else ''})"
    return "; ".join(pncp_group(group) for group in text.split("; "))

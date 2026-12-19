"""Páginas reais salvas e montagem de uma cidade de uma página para os testes."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from sentinela.instar import ErroEstrutura, ler_csv, ler_pagina
from sentinela.modelos import LinhaCsv, ResultadoCidade
from sentinela.verificacao import verificar_cidade

FIXTURES = Path(__file__).parent / "fixtures"


def ler_fixture(nome: str) -> str:
    """Lê uma página salva como texto.

    Args:
        nome: Nome do arquivo em ``tests/fixtures``.

    Returns:
        O conteúdo decodificado em UTF-8.
    """
    return (FIXTURES / nome).read_text(encoding="utf-8")


def ler_fixture_bytes(nome: str) -> bytes:
    """Lê um arquivo salvo como bytes.

    Args:
        nome: Nome do arquivo em ``tests/fixtures``.

    Returns:
        Os bytes do arquivo.
    """
    return (FIXTURES / nome).read_bytes()


def como_pagina_unica(html: str) -> str:
    """Transforma uma página cheia (50 itens) numa listagem de página única.

    Troca o total informado por 50 e tira o campo de paginação, para que a
    página real sozinha forme uma cidade coerente.

    Args:
        html: HTML da página 1 de uma listagem maior.

    Returns:
        O HTML ajustado.
    """
    html = re.sub(r'(<span class="sw_qtde_resultados">)\d+(</span>)', r"\g<1>50\g<2>", html, count=1)
    return re.sub(r'<input type="number"[^>]*id="campoPaginacao"[^>]*>', "", html, count=1)


def verificar_uma_pagina(html: str, csv: bytes | None) -> ResultadoCidade:
    """Lê e verifica uma cidade de uma página só.

    Args:
        html: HTML da única página.
        csv: Bytes do CSV da página, ou ``None`` para simular CSV ausente.

    Returns:
        O resultado da verificação.

    Raises:
        ErroEstrutura: Se a página não tiver a área de listagem.
    """
    pagina = ler_pagina(html, "https://exemplo/portal/editais/1", 1)
    linhas: list[LinhaCsv] | ErroEstrutura
    if csv is None:
        linhas = ErroEstrutura("CSV não baixado")
    else:
        try:
            linhas = ler_csv(csv)
        except ErroEstrutura as erro:
            linhas = erro
    return verificar_cidade("Teste", "https://exemplo", [pagina], [linhas])


@pytest.fixture
def pagina_unica() -> str:
    """Página 1 real de Andradina (18/12/2026), ajustada para página única."""
    return como_pagina_unica(ler_fixture("andradina_p1.html"))


@pytest.fixture
def csv_pagina_unica() -> bytes:
    """CSV real da página 1 de Andradina, baixado na mesma sessão da página."""
    return ler_fixture_bytes("andradina_p1.csv")

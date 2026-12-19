"""Leitura das páginas e dos CSVs reais, sem mutação."""

from __future__ import annotations

import pytest

from conftest import ler_fixture, ler_fixture_bytes, verificar_uma_pagina
from sentinela.instar import ErroEstrutura, ler_csv, ler_pagina
from sentinela.modelos import Veredito
from sentinela.texto import normalizar, numero_e_ano
from sentinela.verificacao import _comparar_csv


def test_pagina_cheia_le_os_50_itens_e_o_total() -> None:
    """A página 1 de Andradina tem 952 editais em 20 páginas e 50 itens."""
    pagina = ler_pagina(ler_fixture("andradina_p1.html"), "", 1)
    assert pagina.total_informado == 952
    assert pagina.total_paginas_informado == 20
    assert len(pagina.editais) == 50 == pagina.qtde_ancoras
    assert pagina.problemas == []
    primeiro = pagina.editais[0]
    assert primeiro.id_portal == 1692
    assert primeiro.campos["Nº Processo"] == "105/2025"
    assert primeiro.situacao == "Aberto"


def test_ultima_pagina_tem_o_resto() -> None:
    """A página 20 tem os 2 editais que sobram de 952."""
    pagina = ler_pagina(ler_fixture("andradina_p20.html"), "", 20)
    assert len(pagina.editais) == 2
    assert pagina.problemas == []


@pytest.mark.parametrize("numero", [1, 2, 14, 20])
def test_csv_real_bate_com_a_pagina(numero: int) -> None:
    """Cada CSV real bate linha a linha com a página da mesma sessão.

    A página 1 tem ``;`` dentro da descrição, a 2 tem quebra de linha dentro da
    descrição e a 14 tem ``&#39;`` no lugar do apóstrofo.
    """
    pagina = ler_pagina(ler_fixture(f"andradina_p{numero}.html"), "", numero)
    linhas = ler_csv(ler_fixture_bytes(f"andradina_p{numero}.csv"))
    assert _comparar_csv(pagina, linhas) == []
    assert all(e.confirmado_csv for e in pagina.editais)


def test_pagina_unica_real_sai_ok(pagina_unica: str, csv_pagina_unica: bytes) -> None:
    """Sem mutação, a página real ajustada para página única passa em tudo."""
    resultado = verificar_uma_pagina(pagina_unica, csv_pagina_unica)
    assert resultado.veredito == Veredito.OK, resultado.achados
    assert resultado.qtde_extraida == 50


def test_vazio_real_de_belford_roxo_e_confirmado() -> None:
    """Belford Roxo mostra 0 editais com a mensagem do portal: é vazio confirmado."""
    cabecalho = ler_fixture_bytes("andradina_p1.csv").splitlines(keepends=True)[0]
    resultado = verificar_uma_pagina(ler_fixture("belfordroxo_p1.html"), cabecalho)
    assert resultado.veredito == Veredito.VAZIO_CONFIRMADO, resultado.achados


def test_pagina_sem_area_de_listagem_e_erro_de_estrutura() -> None:
    """Uma página de manutenção, sem a área de listagem, não é lida como vazia."""
    with pytest.raises(ErroEstrutura):
        ler_pagina("<html><body><h1>Em manutenção</h1></body></html>", "", 1)


def test_normalizar_tira_controle_e_junta_espacos() -> None:
    """``\\x02`` some, nbsp vira espaço, espaços se juntam e as pontas são aparadas."""
    assert normalizar(" FÍSICO\x02FINANCEIRO\xa0 \r\n X ") == "FÍSICOFINANCEIRO X"


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("97/2026", (97, 2026)),
        ("PC 000212/2026", (212, 2026)),
        ("104/2026", (104, 2026)),
        ("39.16", None),
        ("36/16", None),
        ("1/2025 e 2/2025", None),
        ("4.849/2026", (4849, 2026)),
        ("130/12994/2026", None),
        ("56/0204/2025", None),
        ("", None),
        (None, None),
    ],
)
def test_numero_e_ano(texto: str | None, esperado: tuple[int, int] | None) -> None:
    """Só um par número/ano de quatro dígitos é aceito."""
    assert numero_e_ano(texto) == esperado

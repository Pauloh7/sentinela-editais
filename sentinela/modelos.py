"""Estruturas de dados compartilhadas pela coleta, pela verificação e pelo painel."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Veredito(str, Enum):
    """Resultado de uma execução numa cidade.

    A ordem de gravidade é ``ERRO`` > ``SUSPEITO`` > ``VAZIO_CONFIRMADO`` > ``OK``.
    """

    OK = "ok"
    VAZIO_CONFIRMADO = "vazio_confirmado"
    SUSPEITO = "suspeito"
    ERRO = "erro"


GRAVIDADE: dict[Veredito, int] = {
    Veredito.OK: 0,
    Veredito.VAZIO_CONFIRMADO: 1,
    Veredito.SUSPEITO: 2,
    Veredito.ERRO: 3,
}


@dataclass
class Edital:
    """Um edital como aparece num item da listagem do portal.

    ``campos`` guarda cada par rótulo → valor exatamente como lido; os rótulos
    que o leitor não conhece ficam em ``rotulos_desconhecidos`` para a
    verificação acusar, em vez de serem descartados. ``confirmado_csv`` indica que a
    linha do CSV na mesma posição bateu campo a campo com o item.
    """

    id_portal: int
    titulo: str
    descricao: str
    campos: dict[str, str]
    situacao: str | None
    atualizado_em: str | None
    restrito: bool
    rotulos_desconhecidos: list[str] = field(default_factory=list)
    valor_estimado: str | None = None
    valor_homologado: str | None = None
    numero_edital_csv: str | None = None
    confirmado_csv: bool = False


@dataclass
class PaginaLida:
    """O que foi lido de uma página da listagem, antes de qualquer julgamento.

    ``qtde_ancoras`` conta os links de detalhe dentro da área de listagem por um
    caminho que não depende da classe dos itens; serve para pegar item que o
    seletor principal deixou de enxergar. ``estrutura`` lista as classes
    ``ed_*``/``sw_*`` da área de listagem e os rótulos dos campos, para comparar
    com a execução anterior.
    """

    url: str
    numero_pagina: int
    total_informado: int | None
    mensagem_resultado: str
    total_paginas_informado: int | None
    editais: list[Edital]
    qtde_ancoras: int
    estrutura: list[str]
    problemas: list[str] = field(default_factory=list)


@dataclass
class LinhaCsv:
    """Uma linha do CSV de exportação do portal, lida pelas colunas fixas."""

    titulo_e_descricao: str
    numero_licitacao: str
    numero_edital: str
    numero_processo: str
    postagem: str
    realizacao: str
    modalidade: str
    situacao: str
    valor_estimado: str
    valor_homologado: str
    atualizado_em: str


@dataclass
class Achado:
    """Uma constatação da verificação, com a gravidade que ela impõe.

    Gravidade ``OK`` é nota informativa: aparece no relatório e não piora o veredito.
    """

    gravidade: Veredito
    regra: str
    detalhe: str


@dataclass
class ResultadoCidade:
    """Resultado consolidado de uma cidade numa execução."""

    cidade: str
    host: str
    veredito: Veredito
    total_informado: int | None
    qtde_extraida: int
    qtde_paginas: int
    achados: list[Achado]
    estrutura: list[str]
    editais: list[Edital] = field(default_factory=list)

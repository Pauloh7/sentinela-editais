"""Contrato de um edital: o que precisa existir e em que formato.

A lista de situações é positiva: só entra o que foi visto no portal. Situação
fora da lista não é encaixada em nenhuma categoria; ela vira achado.
"""

from __future__ import annotations

import re
from collections import defaultdict

from sentinela.modelos import Achado, Edital, Veredito

SITUACOES_CONHECIDAS: frozenset[str] = frozenset(
    {
        "Aberto",
        "Adiado",
        "Adjudicado",
        "Anulado",
        "Cancelada",
        "Concluído",
        "Deserta",
        "Em Andamento",
        "Encerrada",
        "Em Julgamento",
        "Fracassada",
        "Homologado",
        "Ratificada",
        "Redesignado",
        "Retificado",
        "Revogado",
        "Suspenso",
    }
)
"""Situações vistas nas listagens em 18 e 19/12/2026.

Andradina deu as primeiras onze; Cancelada, Retificado, Adiado e Ratificada
apareceram na rodada das 11 cidades de 19/12/2026 (Alto Alegre, Arapeí, Candeias,
Costa Rica, Itapuí e Januária) e só entraram depois de vistas. Redesignado
(Carmo do Rio Claro, Itaúna, Parisi) e Encerrada (Santa Ernestina) apareceram
no teste das candidatas de 20/12/2026.
"""

SITUACAO_NAO_INFORMADA = "-"
"""O portal mostra ``-`` quando o edital não tem situação (visto em Inocência, 18/12/2026)."""

_DATA = re.compile(r"^\d{2}/\d{2}/\d{4}( às \d{2}h\d{2})?$")
_CAMPOS_OBRIGATORIOS = ("Postagem", "Modalidade", "Situação")
_CAMPOS_DE_DATA = ("Postagem", "Realização")


def violacoes_do_edital(edital: Edital) -> list[tuple[Veredito, str]]:
    """Confere um edital contra o contrato.

    Título vazio, campo obrigatório que falta na página ou rótulo sem valor só é aceito
    se o CSV, lido à parte, também vier vazio para o mesmo edital: aí é o portal
    que não informa, e a violação vira nota (gravidade ``OK``).

    Args:
        edital: Edital lido da listagem.

    Returns:
        Pares (gravidade, regra) para cada violação; lista vazia quando o edital cumpre o contrato.
    """
    violacoes: list[tuple[Veredito, str]] = []
    if not edital.titulo:
        if edital.confirmado_csv:
            violacoes.append((Veredito.OK, "o portal mostra o título vazio (página e CSV vazios)"))
        else:
            violacoes.append((Veredito.ERRO, "título vazio"))
    for campo in _CAMPOS_OBRIGATORIOS:
        if campo in edital.campos:
            continue
        if edital.confirmado_csv:
            violacoes.append((Veredito.OK, f"o portal não informa {campo} (página e CSV vazios)"))
        else:
            violacoes.append((Veredito.ERRO, f"campo obrigatório ausente: {campo}"))
    for campo, valor in edital.campos.items():
        if valor:
            continue
        if edital.confirmado_csv:
            violacoes.append((Veredito.OK, f"o portal mostra {campo} sem valor (página e CSV vazios)"))
        else:
            violacoes.append((Veredito.ERRO, f"rótulo sem valor: {campo}"))
    for campo in _CAMPOS_DE_DATA:
        valor = edital.campos.get(campo)
        if valor and not _DATA.match(valor):
            violacoes.append((Veredito.ERRO, f"data em formato desconhecido em {campo}"))
    situacao = edital.situacao
    if situacao and situacao != SITUACAO_NAO_INFORMADA and situacao not in SITUACOES_CONHECIDAS:
        violacoes.append((Veredito.SUSPEITO, f"situação desconhecida: {situacao}"))
    for rotulo in edital.rotulos_desconhecidos:
        violacoes.append((Veredito.SUSPEITO, f"rótulo desconhecido: {rotulo}"))
    return violacoes


def achados_do_contrato(editais: list[Edital], exemplos: int = 3) -> list[Achado]:
    """Agrupa as violações de contrato de vários editais, uma constatação por regra.

    Args:
        editais: Editais da cidade.
        exemplos: Quantos ids de exemplo citar em cada constatação.

    Returns:
        Uma constatação por regra violada, com a contagem e ids de exemplo.
    """
    por_regra: dict[tuple[Veredito, str], list[int]] = defaultdict(list)
    for edital in editais:
        for gravidade, regra in violacoes_do_edital(edital):
            por_regra[(gravidade, regra)].append(edital.id_portal)
    return [
        Achado(
            gravidade=gravidade,
            regra="contrato",
            detalhe=f"{regra}: {len(ids)} edital(is), ex. {['ed%d' % i for i in ids[:exemplos]]}",
        )
        for (gravidade, regra), ids in sorted(por_regra.items(), key=lambda par: par[0][1])
    ]

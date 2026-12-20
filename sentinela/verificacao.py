"""Regras que decidem se a coleta de uma cidade pode ser dada como certa.

Nenhuma regra presume sucesso: a cidade só sai ``ok`` se todas as checagens
passarem, e só sai ``vazio_confirmado`` se o próprio portal disser que não há
edital, com a mensagem dele, na área de resultado.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from sentinela.contrato import achados_do_contrato
from sentinela.instar import ITENS_POR_PAGINA, ErroEstrutura
from sentinela.modelos import (
    GRAVIDADE,
    Achado,
    Edital,
    LinhaCsv,
    PaginaLida,
    ResultadoCidade,
    Veredito,
)
from sentinela.texto import normalizar

MENSAGEM_VAZIO = "Nenhum edital foi encontrado"
QUEDA_SUSPEITA = 0.5
"""Fração de queda do total, em relação à execução anterior, que torna a cidade suspeita."""
MINIMO_PARA_QUEDA = 20
"""Total anterior mínimo para a regra de queda valer (abaixo disso a oscilação é normal)."""


def mensagem_esperada(total: int) -> str:
    """Texto que o portal mostra ao lado do total de resultados.

    Args:
        total: Total informado.

    Returns:
        A mensagem que acompanha esse total nos portais Instar.
    """
    if total == 0:
        return MENSAGEM_VAZIO
    if total == 1:
        return "edital encontrado"
    return "editais encontrados"


def _regras_de_paginas(paginas: list[PaginaLida]) -> tuple[int | None, list[Achado]]:
    """Confere total, paginação e quantidade de itens em cada página.

    Args:
        paginas: Páginas lidas, na ordem.

    Returns:
        O total informado (``None`` se ilegível ou instável) e as constatações.
    """
    achados: list[Achado] = []
    lidos = {p.total_informado for p in paginas}
    if None in lidos:
        achados.append(Achado(Veredito.ERRO, "total", "total de resultados ilegível em alguma página"))
        return None, achados
    totais = {t for t in lidos if t is not None}
    if len(totais) != 1:
        achados.append(
            Achado(Veredito.ERRO, "total", f"total mudou durante a coleta: {sorted(totais)}")
        )
        return None, achados
    total = totais.pop()

    for pagina in paginas:
        if normalizar(pagina.mensagem_resultado) != mensagem_esperada(total):
            achados.append(
                Achado(
                    Veredito.ERRO,
                    "mensagem",
                    f"página {pagina.numero_pagina}: mensagem {pagina.mensagem_resultado!r} "
                    f"não acompanha o total {total}",
                )
            )

    esperadas = max(1, math.ceil(total / ITENS_POR_PAGINA))
    if len(paginas) != esperadas:
        achados.append(
            Achado(Veredito.ERRO, "paginação", f"{len(paginas)} páginas lidas, {esperadas} esperadas")
        )
    for pagina in paginas:
        informado = pagina.total_paginas_informado
        if esperadas > 1 and informado != esperadas:
            achados.append(
                Achado(
                    Veredito.ERRO,
                    "paginação",
                    f"página {pagina.numero_pagina}: portal informa {informado} páginas, "
                    f"o total pede {esperadas}",
                )
            )
        restante = total - ITENS_POR_PAGINA * (pagina.numero_pagina - 1)
        esperado = max(0, min(ITENS_POR_PAGINA, restante))
        if len(pagina.editais) != esperado:
            achados.append(
                Achado(
                    Veredito.ERRO,
                    "itens por página",
                    f"página {pagina.numero_pagina}: {len(pagina.editais)} itens lidos, "
                    f"{esperado} esperados",
                )
            )
        for problema in pagina.problemas:
            achados.append(Achado(Veredito.ERRO, "leitura", f"página {pagina.numero_pagina}: {problema}"))
    return total, achados


def _comparar_csv(pagina: PaginaLida, linhas: list[LinhaCsv]) -> list[Achado]:
    """Compara a página com o CSV que o portal gerou para ela e copia os valores do CSV.

    Os valores estimado e homologado e o número do edital só existem no CSV; são
    copiados para o edital apenas quando a linha inteira bateu com a página.

    Args:
        pagina: Página lida.
        linhas: Linhas do CSV da mesma página.

    Returns:
        Constatações de divergência.
    """
    if len(linhas) != len(pagina.editais):
        return [
            Achado(
                Veredito.ERRO,
                "CSV",
                f"página {pagina.numero_pagina}: CSV com {len(linhas)} linhas, "
                f"página com {len(pagina.editais)} itens",
            )
        ]
    divergencias: list[str] = []
    for posicao, (edital, linha) in enumerate(zip(pagina.editais, linhas), start=1):
        diferencas = _diferencas(edital, linha)
        if diferencas:
            divergencias.append(f"item {posicao} (ed{edital.id_portal}): {', '.join(diferencas)}")
            continue
        edital.valor_estimado = linha.valor_estimado or None
        edital.valor_homologado = linha.valor_homologado or None
        edital.numero_edital_csv = linha.numero_edital or None
        edital.confirmado_csv = True
    if not divergencias:
        return []
    return [
        Achado(
            Veredito.ERRO,
            "CSV",
            f"página {pagina.numero_pagina}: {len(divergencias)} linha(s) diferentes da página, "
            f"ex. {divergencias[:3]}",
        )
    ]


def _chave_texto(texto: str) -> str:
    """Normaliza "título;descrição" para comparar a página com o CSV.

    A página apara o espaço no fim do título e o CSV não; por isso os espaços em
    volta de ``;`` saem dos dois lados antes de comparar.

    Args:
        texto: Título e descrição separados por ``;``.

    Returns:
        O texto normalizado.
    """
    return re.sub(r"\s*;\s*", ";", normalizar(texto))


def _diferencas(edital: Edital, linha: LinhaCsv) -> list[str]:
    """Lista os campos em que a linha do CSV não bate com o item da página.

    Os valores estimado e homologado só entram na comparação quando a página
    mostra o rótulo; nos portais que não mostram, eles existem só no CSV.

    Args:
        edital: Item da página.
        linha: Linha do CSV na mesma posição.

    Returns:
        Nomes dos campos divergentes.
    """
    pares = {
        "título/descrição": (
            _chave_texto(f"{edital.titulo};{edital.descricao}"),
            _chave_texto(linha.titulo_e_descricao),
        ),
        "nº licitação": (edital.campos.get("Nº Licitação", ""), linha.numero_licitacao),
        "nº edital": (edital.campos.get("Nº Edital", ""), linha.numero_edital),
        "nº processo": (edital.campos.get("Nº Processo", ""), linha.numero_processo),
        "postagem": (edital.campos.get("Postagem", ""), linha.postagem),
        "realização": (edital.campos.get("Realização", ""), linha.realizacao),
        "modalidade": (edital.campos.get("Modalidade", ""), linha.modalidade),
        "situação": (edital.situacao or "", linha.situacao),
    }
    for rotulo, do_csv in (
        ("Valor Estimado", linha.valor_estimado),
        ("Valor Homologado", linha.valor_homologado),
    ):
        if rotulo in edital.campos:
            pares[rotulo.lower()] = (edital.campos[rotulo], do_csv)
    return [nome for nome, (da_pagina, do_csv) in pares.items() if da_pagina != do_csv]


def verificar_cidade(
    cidade: str,
    host: str,
    paginas: list[PaginaLida],
    csvs: list[list[LinhaCsv] | ErroEstrutura],
    estrutura_anterior: list[str] | None = None,
    total_anterior: int | None = None,
    achados_coleta: list[Achado] | None = None,
) -> ResultadoCidade:
    """Aplica todas as regras à coleta de uma cidade.

    Args:
        cidade: Nome da cidade, para o relatório.
        host: Portal de onde vieram as páginas.
        paginas: Páginas lidas, na ordem (vazia se a coleta falhou antes da primeira).
        csvs: Para cada página, as linhas do CSV ou o erro ao lê-lo.
        estrutura_anterior: Estrutura da execução anterior, se houver.
        total_anterior: Total informado na execução anterior, se houver.
        achados_coleta: Falhas da etapa de coleta (HTTP, robots, redirecionamento).

    Returns:
        O resultado da cidade com o veredito e todas as constatações.
    """
    achados: list[Achado] = list(achados_coleta or [])
    editais = [e for p in paginas for e in p.editais]
    estrutura = sorted({elemento for p in paginas for elemento in p.estrutura})

    if not paginas:
        achados.append(Achado(Veredito.ERRO, "coleta", "nenhuma página lida"))
        return ResultadoCidade(cidade, host, Veredito.ERRO, None, 0, 0, achados, estrutura, editais)

    total, achados_paginas = _regras_de_paginas(paginas)
    achados.extend(achados_paginas)

    ids = [e.id_portal for e in editais]
    repetidos = sorted(i for i, vezes in Counter(ids).items() if vezes > 1)
    if repetidos:
        achados.append(
            Achado(Veredito.ERRO, "unicidade", f"ids repetidos entre páginas: {repetidos[:10]}")
        )
    if total is not None and len(set(ids)) != total:
        achados.append(
            Achado(Veredito.ERRO, "total", f"{len(set(ids))} editais distintos extraídos, portal informa {total}")
        )

    vazio_confirmado = (
        total == 0
        and len(paginas) == 1
        and paginas[0].mensagem_resultado == MENSAGEM_VAZIO
        and not editais
        and paginas[0].qtde_ancoras == 0
    )

    if len(csvs) != len(paginas):
        achados.append(Achado(Veredito.ERRO, "CSV", f"{len(csvs)} CSVs para {len(paginas)} páginas"))
    for pagina, csv_pagina in zip(paginas, csvs):
        if isinstance(csv_pagina, ErroEstrutura):
            achados.append(
                Achado(Veredito.ERRO, "CSV", f"página {pagina.numero_pagina}: {csv_pagina}")
            )
            continue
        achados.extend(_comparar_csv(pagina, csv_pagina))

    achados.extend(achados_do_contrato(editais))

    if estrutura_anterior is not None:
        novos = sorted(set(estrutura) - set(estrutura_anterior))
        if novos:
            achados.append(
                Achado(Veredito.SUSPEITO, "estrutura", f"elementos novos na listagem: {novos[:10]}")
            )
    if (
        total is not None
        and total_anterior is not None
        and total_anterior >= MINIMO_PARA_QUEDA
        and total < total_anterior * (1 - QUEDA_SUSPEITA)
    ):
        achados.append(
            Achado(Veredito.SUSPEITO, "histórico", f"total caiu de {total_anterior} para {total}")
        )

    graves = [a for a in achados if a.gravidade != Veredito.OK]
    if graves:
        veredito = max((a.gravidade for a in graves), key=GRAVIDADE.__getitem__)
    elif vazio_confirmado:
        veredito = Veredito.VAZIO_CONFIRMADO
    elif total == 0:
        veredito = Veredito.ERRO
        achados.append(Achado(Veredito.ERRO, "vazio", "total 0 sem a mensagem de vazio do portal"))
    else:
        veredito = Veredito.OK
    return ResultadoCidade(cidade, host, veredito, total, len(set(ids)), len(paginas), achados, estrutura, editais)

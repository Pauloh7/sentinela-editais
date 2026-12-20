"""Página HTML estática com a saúde de cada cidade numa execução."""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

from sentinela.novidades import resumo as resumo_novidades
from sentinela.pncp import PREFIXOS_COMPETITIVOS

ROTULO_GRAVIDADE = {"ok": "nota", "suspeito": "suspeito", "erro": "erro"}

ITENS_POR_LISTA = 30
"""Editais mostrados em cada lista de novidades; o resto fica só na contagem e no ``resultado.json``."""

CORES = {
    "ok": "#1f7a3a",
    "vazio_confirmado": "#4a6fa5",
    "suspeito": "#b26b00",
    "erro": "#b3261e",
}


def _celula(valor: Any) -> str:
    """Escapa um valor para uma célula da tabela.

    Args:
        valor: Qualquer valor; ``None`` vira travessão.

    Returns:
        HTML escapado.
    """
    return "—" if valor is None else html.escape(str(valor))


def _numero(par: list[int] | None) -> str:
    """Formata um par (número, ano) do cruzamento.

    Args:
        par: ``[número, ano]`` como gravado no JSON, ou ``None``.

    Returns:
        ``número/ano`` escapado, ou travessão.
    """
    return "—" if not par else _celula(f"{par[0]}/{par[1]}")


def _aproximadas(casadas: list[list[Any]]) -> list[tuple[int, str]]:
    """Conta as compras casadas com processo sem ano, por padrão.

    Args:
        casadas: Itens ``[numero_controle, id_portal, padrão]``.

    Returns:
        Pares (quantidade, descrição), um por padrão presente.
    """
    contagem = Counter(item[2] for item in casadas)
    return [(qtde, f"achadas com processo sem ano ({padrao})") for padrao, qtde in sorted(contagem.items())]


def resumo_cruzamento(cruzamento: dict[str, Any]) -> list[str]:
    """Descreve cada grupo do cruzamento com o PNCP; os números somam o total de compras.

    Args:
        cruzamento: Bloco ``pncp`` do resultado de uma cidade.

    Returns:
        Frases curtas no formato ``grupo: quantidade``, uma por grupo não vazio, começando pelo total.
    """
    ausentes = len(cruzamento["ausentes"])
    competitivas = cruzamento["ausentes_competitivas"]
    grupos = [
        (len(cruzamento["casadas"]), "achadas pelo número e processo"),
        *_aproximadas(cruzamento.get("casadas_aproximadas", [])),
        (len(cruzamento["so_processo"]), "mesmo processo, outro número no portal"),
        (len(cruzamento["sem_chave"]), "sem chave para casar"),
        (competitivas, "não achadas com disputa (pregão, concorrência…)"),
        (ausentes - competitivas, "não achadas diretas (dispensa, inexigibilidade…)"),
    ]
    return [f"compras: {cruzamento['compras']}"] + [f"{texto}: {qtde}" for qtde, texto in grupos if qtde]


def sistemas_de_origem(compras: list[dict[str, Any]]) -> str:
    """Conta os sistemas que enviaram as compras ao PNCP, do mais frequente ao menos.

    Quando as licitações com disputa não estão no portal, o sistema de origem diz onde a prefeitura as publica.

    Args:
        compras: Compras do bloco ``pncp`` do resultado.

    Returns:
        ``"Sistema A (3), Sistema B (1)"``; compras sem sistema (resultados antigos) contam como "não informado".
    """
    contagem = Counter(c.get("sistema") or "não informado" for c in compras)
    return ", ".join(f"{sistema} ({qtde})" for sistema, qtde in sorted(contagem.items(), key=lambda i: (-i[1], i[0])))


def situacao_pncp(cruzamento: dict[str, Any] | None, consultado: bool) -> str:
    """Resume numa linha o cruzamento de uma cidade com o PNCP.

    Uma consulta que falhou basta para o resumo dizer "falhou": com qualquer falha, a contagem de compras está
    incompleta e não aparece, para que zero compras nunca seja lido como "o PNCP não tem nada".

    Args:
        cruzamento: Bloco ``pncp`` do resultado da cidade, ou ``None`` quando o PNCP não foi consultado para ela.
        consultado: Se a execução consultou o PNCP (``False`` quando a coleta rodou com ``--sem-pncp``).

    Returns:
        O resumo: não consultado (e por quê), falhou (com o número de consultas) ou os grupos do cruzamento.
    """
    if not consultado:
        return "não consultado (coleta com --sem-pncp)"
    if cruzamento is None:
        return "não consultado (sem CNPJ)"
    falhas = len(cruzamento["falhas"])
    if falhas:
        return f"falhou ({falhas} consulta{'s' if falhas > 1 else ''})"
    return "; ".join(resumo_cruzamento(cruzamento))


def url_edital(host: str, id_portal: int) -> str:
    """Endereço da página de um edital no portal Instar, no formato do link de detalhe da listagem.

    Args:
        host: URL base do portal.
        id_portal: Id do edital.

    Returns:
        A URL, ex. ``https://www.andradina.sp.gov.br/portal/editais/0/1/1692/``.
    """
    return f"{host}/portal/editais/0/1/{id_portal}/"


def _edital_curto(host: str, edital: dict[str, Any], com_link: bool) -> str:
    """Um edital das novidades numa linha: número e modalidade (com link), situação e objeto.

    Args:
        host: URL base do portal.
        edital: Edital compacto das novidades.
        com_link: Se o número leva à página do edital (não para os removidos).

    Returns:
        O item ``<li>`` em HTML.
    """
    rotulo = _celula(f"{edital.get('modalidade') or 'Edital'} {edital.get('numero') or edital['titulo']}")
    if com_link:
        rotulo = f"<a href='{_celula(url_edital(host, edital['id_portal']))}'>{rotulo}</a>"
    situacao = f" ({_celula(edital['situacao'])})" if edital.get("situacao") else ""
    return f"<li>{rotulo}{situacao}: {_celula(edital.get('descricao') or edital.get('titulo'))}</li>"


def _lista(titulo: str, itens: list[str]) -> str:
    """Uma lista de novidades com no máximo ``ITENS_POR_LISTA`` itens.

    Args:
        titulo: Nome da lista.
        itens: Itens ``<li>`` já montados.

    Returns:
        O HTML da lista, ou vazio se não há itens.
    """
    if not itens:
        return ""
    resto = len(itens) - ITENS_POR_LISTA
    mais = f"<li>e mais {resto}, no resultado.json</li>" if resto > 0 else ""
    return f"<p><b>{_celula(titulo)}</b></p><ul>{''.join(itens[:ITENS_POR_LISTA])}{mais}</ul>"


def secao_novidades(execucao: dict[str, Any]) -> str:
    """Seção do painel com o que mudou em cada cidade desde a última coleta aprovada.

    Args:
        execucao: Conteúdo do ``resultado.json``.

    Returns:
        O HTML da seção, ou vazio se a execução é de antes das novidades.
    """
    blocos: list[str] = []
    for cidade in execucao["cidades"]:
        novidades = cidade.get("novidades")
        if novidades is None:
            continue
        host = cidade["host"]
        corpo = "".join([
            _lista("Novos", [_edital_curto(host, e, True) for e in novidades["novos"]]),
            _lista("Alterados", [
                f"<li><a href='{_celula(url_edital(host, a['id_portal']))}'>{_celula(a['titulo'])}</a>: "
                + "; ".join(
                    f"{_celula(m['campo'])}: {_celula(m['antes'])} → {_celula(m['depois'])}" for m in a["mudancas"]
                )
                + "</li>"
                for a in novidades["alterados"]
            ]),
            _lista("Removidos do portal", [_edital_curto(host, e, False) for e in novidades["removidos"]]),
        ])
        cabecalho = f"<b>{_celula(cidade['cidade'])}</b>: {_celula(resumo_novidades(novidades))}"
        blocos.append(f"<details><summary>{cabecalho}</summary>{corpo}</details>" if corpo else f"<p>{cabecalho}</p>")
    if not blocos:
        return ""
    return "<h2>Novidades desde a última coleta aprovada</h2>" + "".join(blocos) + "<h2>Saúde da coleta</h2>"


def gerar_painel(execucao: dict[str, Any], com_lista: bool = False) -> str:
    """Monta o HTML do painel a partir do ``resultado.json`` de uma execução.

    Args:
        execucao: Conteúdo do ``resultado.json``.
        com_lista: Se o painel leva o link para a lista de editais (``editais.html``, na mesma pasta), como na
            página publicada.

    Returns:
        O documento HTML completo.
    """
    linhas: list[str] = []
    lista = (
        " <a href='editais.html'>Lista de todos os editais</a> ·"
        " <a href='novidades.xml'>Assinar as novidades (Atom)</a>."
        if com_lista else ""
    )
    assinatura = (
        "<link rel='alternate' type='application/atom+xml' title='Novidades' href='novidades.xml'>"
        if com_lista else ""
    )
    consultado = execucao.get("janela_pncp") is not None
    for cidade in execucao["cidades"]:
        cor = CORES.get(cidade["veredito"], "#555")
        cruzamento = cidade.get("pncp")
        pncp = _celula(situacao_pncp(cruzamento, consultado))
        if consultado and cruzamento is not None and not cruzamento["falhas"]:
            nao_achadas = [c for c in cruzamento["ausentes"] if c["modalidade"].startswith(PREFIXOS_COMPETITIVOS)]
            if nao_achadas:
                itens = "".join(
                    f"<li>{_celula(c['modalidade'])} {_numero(c['numero'])}, "
                    f"processo {_celula(c.get('processo_texto') or _numero(c['processo']))}, "
                    f"publicado em {_celula(c['data_publicacao'][:10])}: {_celula(c['objeto'][:90])}</li>"
                    for c in nao_achadas
                )
                pncp += (
                    f"<br>Não achadas com disputa, enviadas ao PNCP por: {_celula(sistemas_de_origem(nao_achadas))}"
                    f"<ul>{itens}</ul>"
                )
        achados = "".join(
            f"<li><b>{_celula(ROTULO_GRAVIDADE.get(a['gravidade'], a['gravidade']))}</b> "
            f"[{_celula(a['regra'])}] {_celula(a['detalhe'])}</li>"
            for a in cidade["achados"]
        )
        linhas.append(
            "<tr>"
            f"<td>{_celula(cidade['cidade'])}</td>"
            f"<td><span class='v' style='background:{cor}'>{_celula(cidade['veredito'])}</span></td>"
            f"<td class='n'>{_celula(cidade['total_informado'])}</td>"
            f"<td class='n'>{_celula(cidade['qtde_extraida'])}</td>"
            f"<td class='n'>{_celula(cidade['qtde_paginas'])}</td>"
            f"<td>{pncp}</td>"
            f"<td><ul>{achados or '<li>nenhum</li>'}</ul></td>"
            "</tr>"
        )
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Sentinela de editais: execução {_celula(execucao['execucao'])}</title>{assinatura}
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #222; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border-bottom: 1px solid #ddd; padding: .5rem; vertical-align: top; text-align: left; }}
td.n {{ text-align: right; font-variant-numeric: tabular-nums; }}
.v {{ color: #fff; padding: .15rem .5rem; border-radius: .3rem; font-size: .85rem; }}
ul {{ margin: 0; padding-left: 1.1rem; font-size: .85rem; }}
details {{ margin: .4rem 0; }}
summary {{ cursor: pointer; }}
</style></head><body>
<h1>Sentinela de editais</h1>
<p>Execução {_celula(execucao['execucao'])}. Janela do PNCP: {_celula(execucao.get('janela_pncp'))}.{lista}</p>
{secao_novidades(execucao)}
<table>
<thead><tr><th>Cidade</th><th>Veredito</th><th>Total no portal</th><th>Extraídos</th>
<th>Páginas</th><th>PNCP</th><th>Achados</th></tr></thead>
<tbody>
{''.join(linhas)}
</tbody></table>
</body></html>
"""

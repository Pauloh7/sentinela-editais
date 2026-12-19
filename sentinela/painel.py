"""Página HTML estática com a saúde de cada cidade numa execução."""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

from sentinela.pncp import PREFIXOS_COMPETITIVOS

ROTULO_GRAVIDADE = {"ok": "nota", "suspeito": "suspeito", "erro": "erro"}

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


def gerar_painel(execucao: dict[str, Any]) -> str:
    """Monta o HTML do painel a partir do ``resultado.json`` de uma execução.

    Args:
        execucao: Conteúdo do ``resultado.json``.

    Returns:
        O documento HTML completo.
    """
    linhas: list[str] = []
    consultado = execucao.get("janela_pncp") is not None
    for cidade in execucao["cidades"]:
        cor = CORES.get(cidade["veredito"], "#555")
        cruzamento = cidade.get("pncp")
        pncp = _celula(situacao_pncp(cruzamento, consultado))
        if consultado and cruzamento is not None and not cruzamento["falhas"]:
            competitivas = "".join(
                f"<li>{_celula(c['modalidade'])} {_numero(c['numero'])}, "
                f"processo {_celula(c.get('processo_texto') or _numero(c['processo']))}, "
                f"publicado em {_celula(c['data_publicacao'][:10])}: {_celula(c['objeto'][:90])}</li>"
                for c in cruzamento["ausentes"]
                if c["modalidade"].startswith(PREFIXOS_COMPETITIVOS)
            )
            if competitivas:
                pncp += f"<ul>{competitivas}</ul>"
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
<title>Sentinela de editais: execução {_celula(execucao['execucao'])}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #222; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border-bottom: 1px solid #ddd; padding: .5rem; vertical-align: top; text-align: left; }}
td.n {{ text-align: right; font-variant-numeric: tabular-nums; }}
.v {{ color: #fff; padding: .15rem .5rem; border-radius: .3rem; font-size: .85rem; }}
ul {{ margin: 0; padding-left: 1.1rem; font-size: .85rem; }}
</style></head><body>
<h1>Sentinela de editais</h1>
<p>Execução {_celula(execucao['execucao'])}. Janela do PNCP: {_celula(execucao.get('janela_pncp'))}.</p>
<table>
<thead><tr><th>Cidade</th><th>Veredito</th><th>Total no portal</th><th>Extraídos</th>
<th>Páginas</th><th>PNCP</th><th>Achados</th></tr></thead>
<tbody>
{''.join(linhas)}
</tbody></table>
</body></html>
"""

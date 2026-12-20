"""Novidades de cada cidade desde a última coleta aprovada: editais novos, alterados e removidos.

A base de comparação fica na pasta de dados: ``editais/<cidade>.jsonl``, um arquivo por cidade com os editais da
última coleta aprovada dela, e ``editais_base.json``, com a execução de onde veio a lista de cada cidade. Só uma coleta
com veredito ``ok`` ou ``vazio_confirmado`` é comparada e substitui a base da cidade: as outras podem ter lido só
parte da listagem, e cada edital que faltasse sairia como removido. Nesses casos a cidade fica "não comparada" e a
base dela continua a anterior.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from sentinela.texto import slug

PASTA_EDITAIS = "editais"
"""Pasta, na pasta de dados, com um ``<cidade>.jsonl`` por cidade: os editais da última coleta aprovada, um por linha.

Um arquivo por cidade deixa cada um pequeno e mantém no git o mesmo conteúdo para a cidade que não mudou. O arquivo
único tinha 5.952.886 bytes com 8.564 editais em 20/12/2026; as 12 cidades do arquivo e as 63 candidatas aprovadas
naquele dia somam uns 85 mil editais, e na mesma proporção ele passaria dos 50 MiB a partir dos quais o GitHub
avisa no push.
"""
ARQUIVO_EDITAIS_ANTIGO = "editais.jsonl"
"""Arquivo único da base, de antes de ``PASTA_EDITAIS``: lido se a pasta não existe e apagado na gravação seguinte."""
ARQUIVO_BASE = "editais_base.json"
"""Cidade → execução de onde vieram os editais dela."""
VEREDITOS_COMPARAVEIS = frozenset({"ok", "vazio_confirmado"})
"""Vereditos em que a listagem foi lida inteira e conferida."""
CAMPOS_COMPARADOS = ("titulo", "descricao", "situacao", "restrito", "valor_estimado", "valor_homologado")
"""Campos do edital comparados entre execuções, além de cada rótulo de ``campos``."""
CAMPO_ATUALIZACAO = "atualizado_em"
"""Data de atualização que o portal mostra; muda também quando só o que não está na listagem muda (ex. anexos)."""
TAMANHO_DESCRICAO = 200
"""Caracteres da descrição guardados em cada edital das novidades."""


@dataclass
class Mudanca:
    """Um campo de um edital que mudou entre a base e a execução atual."""

    campo: str
    antes: Any
    depois: Any


@dataclass
class Alterado:
    """Um edital presente nas duas execuções, com o que mudou nele."""

    id_portal: int
    titulo: str
    mudancas: list[Mudanca]


@dataclass
class Novidades:
    """Comparação de uma cidade com a sua base.

    ``comparada`` é ``False`` quando não houve comparação; ``motivo`` diz por quê, e as listas ficam vazias.
    ``atualizados`` são editais em que só a data de atualização do portal mudou.
    """

    comparada: bool
    desde: str | None = None
    motivo: str | None = None
    novos: list[dict[str, Any]] = field(default_factory=list)
    alterados: list[Alterado] = field(default_factory=list)
    atualizados: list[dict[str, Any]] = field(default_factory=list)
    removidos: list[dict[str, Any]] = field(default_factory=list)


def arquivo_da_cidade(pasta_dados: Path, cidade: str) -> Path:
    """Arquivo da base de uma cidade.

    Args:
        pasta_dados: Pasta ``data``.
        cidade: Nome da cidade.

    Returns:
        ``<pasta_dados>/editais/<slug da cidade>.jsonl``.
    """
    return pasta_dados / PASTA_EDITAIS / f"{slug(cidade)}.jsonl"


def _ler_linhas(arquivo: Path) -> list[dict[str, Any]]:
    """Lê um arquivo JSON Lines.

    Args:
        arquivo: Arquivo com um edital por linha.

    Returns:
        Os editais, na ordem do arquivo.
    """
    with arquivo.open(encoding="utf-8") as linhas:
        return [json.loads(linha) for linha in linhas if linha.strip()]


def ler_base(pasta_dados: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    """Lê a base de comparação da pasta de dados.

    Lê ``editais/<cidade>.jsonl`` de cada cidade de ``editais_base.json``; sem a pasta, lê o arquivo único antigo.

    Args:
        pasta_dados: Pasta ``data``.

    Returns:
        Cidade → editais da base (na ordem gravada) e cidade → execução de origem. Vazios se não houver base.
        Cidade com origem e sem nenhum edital (lista vazia confirmada) tem base vazia, não ausente.

    Raises:
        FileNotFoundError: Se uma cidade com origem não tem arquivo na pasta (a base dela sumiu e todos os editais
            sairiam como novos).
        ValueError: Se um arquivo de cidade traz edital de outra cidade.
    """
    arquivo_base, pasta = pasta_dados / ARQUIVO_BASE, pasta_dados / PASTA_EDITAIS
    antigo = pasta_dados / ARQUIVO_EDITAIS_ANTIGO
    if not arquivo_base.exists() or not (pasta.is_dir() or antigo.exists()):
        return {}, {}
    origem: dict[str, str] = json.loads(arquivo_base.read_text(encoding="utf-8"))
    editais: dict[str, list[dict[str, Any]]] = {cidade: [] for cidade in origem}
    if not pasta.is_dir():
        for edital in _ler_linhas(antigo):
            editais.setdefault(edital["cidade"], []).append(edital)
        return editais, origem
    for cidade in origem:
        arquivo = arquivo_da_cidade(pasta_dados, cidade)
        if not arquivo.exists():
            raise FileNotFoundError(f"base de {cidade} sem arquivo: {arquivo}")
        editais[cidade] = _ler_linhas(arquivo)
        outras = {e.get("cidade") for e in editais[cidade]} - {cidade}
        if outras:
            raise ValueError(f"{arquivo} traz editais de outra cidade: {sorted(map(str, outras))}")
    return editais, origem


def _repetidos(editais: list[dict[str, Any]]) -> list[int]:
    """Ids que aparecem mais de uma vez numa lista de editais.

    Args:
        editais: Editais de uma cidade.

    Returns:
        Os ids repetidos, em ordem.
    """
    return sorted(i for i, vezes in Counter(e["id_portal"] for e in editais).items() if vezes > 1)


def _compacto(edital: dict[str, Any]) -> dict[str, Any]:
    """O que as novidades guardam de um edital novo, removido ou só atualizado.

    Args:
        edital: Edital completo.

    Returns:
        Id, número, modalidade, situação, título, descrição cortada e data de atualização.
    """
    campos = edital.get("campos") or {}
    return {
        "id_portal": edital["id_portal"],
        "numero": campos.get("Nº Licitação"),
        "modalidade": campos.get("Modalidade"),
        "situacao": edital.get("situacao"),
        "titulo": edital.get("titulo"),
        "descricao": (edital.get("descricao") or "")[:TAMANHO_DESCRICAO],
        CAMPO_ATUALIZACAO: edital.get(CAMPO_ATUALIZACAO),
    }


def _mudancas(antes: dict[str, Any], depois: dict[str, Any]) -> list[Mudanca]:
    """Campos visíveis na listagem que mudaram entre duas versões do mesmo edital.

    Args:
        antes: Edital na base.
        depois: Edital na execução atual.

    Returns:
        As mudanças, primeiro as de ``CAMPOS_COMPARADOS``, depois as dos rótulos de ``campos`` em ordem alfabética.
    """
    mudancas = [Mudanca(c, antes.get(c), depois.get(c)) for c in CAMPOS_COMPARADOS if antes.get(c) != depois.get(c)]
    campos_antes, campos_depois = antes.get("campos") or {}, depois.get("campos") or {}
    for rotulo in sorted(set(campos_antes) | set(campos_depois)):
        if campos_antes.get(rotulo) != campos_depois.get(rotulo):
            mudancas.append(Mudanca(rotulo, campos_antes.get(rotulo), campos_depois.get(rotulo)))
    return mudancas


def comparar_cidade(
    veredito: str,
    atuais: list[dict[str, Any]],
    base: list[dict[str, Any]] | None,
    desde: str | None,
) -> Novidades:
    """Compara os editais de uma cidade com a base dela, pelo id do edital no portal.

    Args:
        veredito: Veredito da coleta atual.
        atuais: Editais da coleta atual.
        base: Editais da base, ou ``None`` se a cidade não tem base.
        desde: Execução de onde vem a base.

    Returns:
        As novidades, ou ``comparada=False`` com o motivo.
    """
    if veredito not in VEREDITOS_COMPARAVEIS:
        return Novidades(False, motivo=f"coleta com veredito {veredito}")
    if base is None:
        return Novidades(False, motivo="sem coleta aprovada anterior")
    for rotulo, lista in (("execução atual", atuais), ("base", base)):
        if repetidos := _repetidos(lista):
            return Novidades(False, desde=desde, motivo=f"ids repetidos na {rotulo}: {repetidos[:10]}")
    por_id = {e["id_portal"]: e for e in base}
    ids_atuais = {e["id_portal"] for e in atuais}
    novidades = Novidades(True, desde=desde)
    for edital in atuais:
        anterior = por_id.get(edital["id_portal"])
        if anterior is None:
            novidades.novos.append(_compacto(edital))
        elif mudancas := _mudancas(anterior, edital):
            novidades.alterados.append(Alterado(edital["id_portal"], edital["titulo"], mudancas))
        elif anterior.get(CAMPO_ATUALIZACAO) != edital.get(CAMPO_ATUALIZACAO):
            novidades.atualizados.append(_compacto(edital))
    novidades.removidos = [_compacto(e) for e in base if e["id_portal"] not in ids_atuais]
    return novidades


def gravar_base(
    pasta_dados: Path,
    cidades: list[str],
    vereditos: dict[str, str],
    atuais: dict[str, list[dict[str, Any]]],
    execucao: str,
) -> None:
    """Grava a nova base: a coleta atual das cidades aprovadas e a base anterior das outras.

    Cidade que saiu do arquivo de cidades sai da base, e o arquivo dela é apagado; o arquivo único antigo também.
    Os arquivos são gravados em temporários e só trocados depois que todos foram escritos.

    Args:
        pasta_dados: Pasta ``data``.
        cidades: Nomes das cidades na ordem do arquivo YAML.
        vereditos: Cidade → veredito da execução atual.
        atuais: Cidade → editais da execução atual.
        execucao: Identificador da execução atual.

    Raises:
        ValueError: Se duas cidades dariam o mesmo nome de arquivo.
    """
    base, origem = ler_base(pasta_dados)
    nova_origem: dict[str, str] = {}
    novas: dict[Path, list[dict[str, Any]]] = {}
    for cidade in cidades:
        if vereditos.get(cidade) in VEREDITOS_COMPARAVEIS:
            editais, nova_origem[cidade] = atuais.get(cidade, []), execucao
        elif cidade in origem:
            editais, nova_origem[cidade] = base.get(cidade, []), origem[cidade]
        else:
            continue
        arquivo = arquivo_da_cidade(pasta_dados, cidade)
        if arquivo in novas:
            raise ValueError(f"duas cidades com o mesmo arquivo de base: {arquivo.name}")
        novas[arquivo] = [{**edital, "cidade": cidade} for edital in editais]
    pasta = pasta_dados / PASTA_EDITAIS
    pasta.mkdir(parents=True, exist_ok=True)
    temporarios: list[tuple[Path, Path]] = []
    for arquivo, editais in novas.items():
        temporario = arquivo.with_name(f"{arquivo.name}.tmp")
        with temporario.open("w", encoding="utf-8", newline="\n") as saida:
            for edital in editais:
                saida.write(json.dumps(edital, ensure_ascii=False) + "\n")
        temporarios.append((temporario, arquivo))
    for temporario, arquivo in temporarios:
        temporario.replace(arquivo)
    (pasta_dados / ARQUIVO_BASE).write_text(
        json.dumps(nova_origem, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    for arquivo in pasta.glob("*.jsonl"):
        if arquivo not in novas:
            arquivo.unlink()
    (pasta_dados / ARQUIVO_EDITAIS_ANTIGO).unlink(missing_ok=True)


def resumo(novidades: dict[str, Any]) -> str:
    """Uma linha com as novidades de uma cidade, para o log e o painel.

    Args:
        novidades: ``Novidades`` serializadas (``asdict``).

    Returns:
        O resumo, ex. ``3 novo(s), 1 alterado(s), 0 removido(s) (desde 20261219T204129)``.
    """
    if not novidades["comparada"]:
        return f"não comparado ({novidades['motivo']})"
    partes = [
        f"{len(novidades['novos'])} novo(s)",
        f"{len(novidades['alterados'])} alterado(s)",
        f"{len(novidades['removidos'])} removido(s)",
    ]
    if novidades["atualizados"]:
        partes.append(f"{len(novidades['atualizados'])} só com data de atualização nova")
    return f"{', '.join(partes)} (desde {novidades['desde']})"


def serializar(novidades: Novidades) -> dict[str, Any]:
    """Converte as novidades para o ``resultado.json``.

    Args:
        novidades: Novidades de uma cidade.

    Returns:
        Dicionário pronto para JSON.
    """
    return asdict(novidades)

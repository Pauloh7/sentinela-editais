"""Cruzamento dos editais raspados com as contratações publicadas no PNCP.

O PNCP é uma fonte independente do portal: uma contratação da prefeitura que
está no PNCP e foi achada no portal confirma a extração daquele edital; uma que
não foi achada aponta para edital que o portal não publicou ou que a extração
perdeu, e as duas hipóteses ficam no relatório para conferência.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx

from sentinela.modelos import Edital
from sentinela.texto import numero_e_ano

URL_CONSULTA = "https://www.pncp.gov.br/api/consulta/v1/contratacoes/publicacao"
"""Com ``www.``: desde 19/12/2026, ``pncp.gov.br`` serve um certificado válido só para ``www.pncp.gov.br``."""
MODALIDADES = range(1, 21)
"""Códigos de ``/api/pncp/v1/modalidades``, todos ativos em 18/12/2026."""
TAMANHO_PAGINA = 50
"""Maior tamanho aceito pela API (100 devolve HTTP 400, conferido em 18/12/2026)."""
PREFIXOS_COMPETITIVOS = ("Pregão", "Concorrência", "Leilão", "Concurso", "Diálogo")
"""Modalidades com disputa, que pedem edital publicado; dispensa e inexigibilidade não."""
PADROES_SEM_ANO = {
    "processo sem ano": "número da compra = Nº Licitação e processo = número do Nº Processo",
    "números trocados": "número da compra = Nº Processo e processo = número do Nº Licitação",
    "processo repete o número": "processo igual ao número da compra; casa só pelo Nº Licitação",
}
"""Formas do processo sem ano vistas no PNCP em 19/12/2026 (Januária e Alto Alegre).

Todas exigem a mesma família de modalidade e exatamente um edital candidato.
"""
TENTATIVAS = 6
"""Tentativas de cada consulta quando a API responde 429 ou 5xx, ou a conexão cai."""
STATUS_PARA_REPETIR = frozenset({429, 500, 502, 503, 504})
"""Limite de requisições (429) e erros de servidor que a API devolve sem dizer nada sobre a consulta."""
QUEDAS_DE_CONEXAO = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)
"""Falhas de rede que ganham nova tentativa: nenhuma delas traz resposta da API."""
ESPERA_MINIMA = 5.0
"""Segundos de espera antes de repetir, quando a API não manda ``Retry-After``; dobra a cada tentativa."""
ESPERA_MAXIMA = 60.0
"""Teto da espera entre tentativas, em segundos."""
INTERVALO = 2.5
"""Segundos mínimos entre o início de dois pedidos ao PNCP, contando todas as linhas de execução.

A API não manda ``Retry-After`` nem diz o limite. Medido em 20/12/2026, de uma máquina no Brasil: com 2 s entre os
pedidos, 45 seguidos sem 429; com cerca de 1,5 s (a pausa antiga de 1 s mais a resposta), 429 a partir do 8º; numa
rajada, a partir do 13º, e a API voltou a responder uns 40 s depois.
"""


class Ritmo:
    """Espaça os pedidos ao PNCP: cada um começa pelo menos ``intervalo`` segundos depois do anterior.

    É compartilhado entre as linhas de execução, porque o limite da API vale para o endereço de origem, não para a
    consulta.
    """

    def __init__(self, intervalo: float) -> None:
        """Cria o ritmo sem nenhum pedido feito.

        Args:
            intervalo: Segundos entre o início de dois pedidos.
        """
        self.intervalo = intervalo
        self._trava = threading.Lock()
        self._proximo = 0.0

    def esperar(self) -> None:
        """Reserva a próxima vaga e dorme até ela."""
        with self._trava:
            agora = time.monotonic()
            vaga = max(agora, self._proximo)
            self._proximo = vaga + self.intervalo
        if vaga > agora:
            time.sleep(vaga - agora)


RITMO = Ritmo(INTERVALO)
"""Ritmo único de todos os pedidos ao PNCP neste processo."""


@dataclass
class Medicao:
    """Quanto as consultas de um órgão custaram: pedidos feitos, repetições por motivo e tempo total."""

    pedidos: int = 0
    repeticoes: dict[str, int] = field(default_factory=dict)
    segundos: float = 0.0

    def repetir(self, motivo: str) -> None:
        """Conta uma repetição.

        Args:
            motivo: Status HTTP (ex. ``"429"``) ou nome da queda de conexão.
        """
        self.repeticoes[motivo] = self.repeticoes.get(motivo, 0) + 1


@dataclass
class Compra:
    """Uma contratação do PNCP, só com o que o cruzamento usa."""

    numero_controle: str
    numero: tuple[int, int] | None
    processo: tuple[int, int] | None
    modalidade: str
    objeto: str
    data_publicacao: str
    processo_texto: str = ""
    sistema: str = ""
    """Sistema que enviou a compra ao PNCP (``usuarioNome``): mostra onde a prefeitura publica a licitação."""


@dataclass
class Cruzamento:
    """Resultado do cruzamento de uma cidade.

    ``casadas`` usam a chave forte (número/ano da compra e processo/ano).
    ``casadas_aproximadas`` são compras cujo processo no PNCP vem sem ano,
    casadas por um dos padrões de ``PADROES_SEM_ANO`` (o terceiro item diz qual).
    ``sem_chave`` são compras sem número legível ou com mais de um candidato.
    """

    janela: tuple[str, str]
    compras: int = 0
    casadas: list[tuple[str, int]] = field(default_factory=list)
    casadas_aproximadas: list[tuple[str, int, str]] = field(default_factory=list)
    so_processo: list[tuple[str, int]] = field(default_factory=list)
    sem_chave: list[str] = field(default_factory=list)
    ausentes: list[Compra] = field(default_factory=list)
    ausentes_competitivas: int = 0
    falhas: list[str] = field(default_factory=list)


def _consultar(
    cliente: httpx.Client,
    parametros: dict[str, str | int],
    ritmo: Ritmo,
    medicao: Medicao | None = None,
) -> httpx.Response:
    """Faz uma consulta ao PNCP, esperando e repetindo em 429, 5xx e queda de conexão.

    Args:
        cliente: Cliente HTTP.
        parametros: Parâmetros da consulta.
        ritmo: Espaçamento entre os pedidos.
        medicao: Onde contar os pedidos e as repetições, se informado.

    Returns:
        A resposta final, que pode ser 429 ou 5xx se as tentativas acabarem.

    Raises:
        httpx.HTTPError: Se a última tentativa terminar em queda de conexão, ou em outra falha de rede.
    """
    medicao = medicao or Medicao()
    espera = 0.0
    for tentativa in range(1, TENTATIVAS + 1):
        ultima = tentativa == TENTATIVAS
        if espera:
            time.sleep(espera)
        ritmo.esperar()
        medicao.pedidos += 1
        try:
            resposta = cliente.get(URL_CONSULTA, params=parametros)
        except QUEDAS_DE_CONEXAO as erro:
            if ultima:
                raise
            medicao.repetir(type(erro).__name__)
            espera = min(max(espera * 2, ESPERA_MINIMA), ESPERA_MAXIMA)
            continue
        if resposta.status_code not in STATUS_PARA_REPETIR or ultima:
            return resposta
        medicao.repetir(str(resposta.status_code))
        indicado = resposta.headers.get("Retry-After", "")
        espera = float(indicado) if indicado.isdigit() else min(max(espera * 2, ESPERA_MINIMA), ESPERA_MAXIMA)
    raise AssertionError("inalcançável: a última tentativa sempre devolve ou levanta")


def registros_do_orgao(
    cnpj: str,
    inicio: date,
    fim: date,
    ritmo: Ritmo = RITMO,
    cliente: httpx.Client | None = None,
    medicao: Medicao | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Baixa do PNCP os registros de contratação de um órgão numa janela de datas.

    A API exige a modalidade, então a busca percorre todas. HTTP 204 é o "sem
    resultado" que a API devolve; qualquer outro status diferente de 200 é falha
    e fica registrado.

    Args:
        cnpj: CNPJ do órgão, só dígitos.
        inicio: Primeiro dia da janela de publicação.
        fim: Último dia da janela.
        ritmo: Espaçamento entre os pedidos (o padrão é o único do processo).
        cliente: Cliente HTTP a usar.
        medicao: Onde registrar pedidos, repetições e tempo, se informado.

    Returns:
        Os registros como a API os devolve e as falhas (modalidade e motivo).
    """
    medicao = medicao or Medicao()
    comeco = time.monotonic()
    proprio = cliente is None
    cliente = cliente or httpx.Client(timeout=60)
    registros: list[dict[str, Any]] = []
    falhas: list[str] = []
    try:
        for modalidade in MODALIDADES:
            pagina, total_paginas = 1, 1
            while pagina <= total_paginas:
                parametros: dict[str, str | int] = {
                    "dataInicial": inicio.strftime("%Y%m%d"),
                    "dataFinal": fim.strftime("%Y%m%d"),
                    "codigoModalidadeContratacao": modalidade,
                    "cnpj": cnpj,
                    "pagina": pagina,
                    "tamanhoPagina": TAMANHO_PAGINA,
                }
                try:
                    resposta = _consultar(cliente, parametros, ritmo, medicao)
                except httpx.HTTPError as erro:
                    falhas.append(f"modalidade {modalidade}, página {pagina}: {erro}")
                    break
                if resposta.status_code == 204:
                    break
                if resposta.status_code != 200:
                    falhas.append(f"modalidade {modalidade}, página {pagina}: HTTP {resposta.status_code}")
                    break
                try:
                    dados = resposta.json()
                except ValueError as erro:
                    falhas.append(f"modalidade {modalidade}, página {pagina}: JSON ilegível ({erro})")
                    break
                total_paginas = int(dados.get("totalPaginas") or 1)
                registros.extend(dados.get("data") or [])
                pagina += 1
    finally:
        medicao.segundos += time.monotonic() - comeco
        if proprio:
            cliente.close()
    return registros, falhas


def compras_de_registros(cnpj: str, registros: list[dict[str, Any]]) -> tuple[list[Compra], list[str]]:
    """Converte registros do PNCP em compras, recusando os de outro órgão.

    Args:
        cnpj: CNPJ do órgão consultado.
        registros: Registros como a API os devolve.

    Returns:
        As compras e as falhas (registro de outro órgão).
    """
    compras: list[Compra] = []
    falhas: list[str] = []
    for registro in registros:
        if registro.get("orgaoEntidade", {}).get("cnpj") != cnpj:
            falhas.append(f"registro de outro órgão: {registro.get('numeroControlePNCP')}")
            continue
        ano = registro.get("anoCompra")
        numero_compra = str(registro.get("numeroCompra") or "")
        compras.append(
            Compra(
                numero_controle=registro.get("numeroControlePNCP", ""),
                numero=(int(numero_compra), int(ano)) if numero_compra.isdigit() and ano else None,
                processo=numero_e_ano(registro.get("processo")),
                modalidade=registro.get("modalidadeNome", ""),
                objeto=(registro.get("objetoCompra") or "")[:200],
                data_publicacao=registro.get("dataPublicacaoPncp", ""),
                processo_texto=str(registro.get("processo") or ""),
                sistema=str(registro.get("usuarioNome") or ""),
            )
        )
    return compras, falhas


def compras_do_orgao(
    cnpj: str,
    inicio: date,
    fim: date,
    ritmo: Ritmo = RITMO,
    cliente: httpx.Client | None = None,
) -> tuple[list[Compra], list[str]]:
    """Baixa e converte as contratações de um órgão (``registros_do_orgao`` + ``compras_de_registros``).

    Args:
        cnpj: CNPJ do órgão, só dígitos.
        inicio: Primeiro dia da janela de publicação.
        fim: Último dia da janela.
        ritmo: Espaçamento entre os pedidos.
        cliente: Cliente HTTP a usar.

    Returns:
        As contratações e as falhas.
    """
    registros, falhas = registros_do_orgao(cnpj, inicio, fim, ritmo, cliente)
    compras, falhas_conversao = compras_de_registros(cnpj, registros)
    return compras, falhas + falhas_conversao


def orgaos_do_municipio(
    codigo_ibge: str,
    inicio: date,
    fim: date,
    modalidades: tuple[int, ...] = (6, 8),
    ritmo: Ritmo = RITMO,
) -> dict[str, str]:
    """Lista os órgãos que publicaram no PNCP com sede num município.

    Serve para achar o CNPJ da prefeitura: o mesmo município tem câmara,
    autarquias, consórcios e órgãos estaduais publicando com o mesmo código IBGE.

    Args:
        codigo_ibge: Código IBGE do município, 7 dígitos.
        inicio: Primeiro dia da janela.
        fim: Último dia da janela.
        modalidades: Modalidades consultadas (pregão eletrônico e dispensa são as mais comuns).
        ritmo: Espaçamento entre os pedidos.

    Returns:
        CNPJ → razão social, dos órgãos encontrados.
    """
    orgaos: dict[str, str] = {}
    with httpx.Client(timeout=60) as cliente:
        for modalidade in modalidades:
            resposta = _consultar(
                cliente,
                {
                    "dataInicial": inicio.strftime("%Y%m%d"),
                    "dataFinal": fim.strftime("%Y%m%d"),
                    "codigoModalidadeContratacao": modalidade,
                    "codigoMunicipioIbge": codigo_ibge,
                    "pagina": 1,
                    "tamanhoPagina": TAMANHO_PAGINA,
                },
                ritmo,
            )
            if resposta.status_code == 204:
                continue
            resposta.raise_for_status()
            for registro in resposta.json().get("data") or []:
                orgao = registro.get("orgaoEntidade", {})
                orgaos[orgao.get("cnpj", "")] = orgao.get("razaoSocial", "")
    return orgaos


def familia_modalidade(nome: str) -> str:
    """Primeira palavra da modalidade, sem acento e em minúsculas.

    O portal escreve "Concorrência Eletrônica" e o PNCP "Concorrência - Eletrônica";
    os dois viram ``concorrencia``.

    Args:
        nome: Nome da modalidade.

    Returns:
        A família, ou texto vazio.
    """
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii")
    palavras = sem_acento.lower().replace("-", " ").split()
    return palavras[0] if palavras else ""


def _numero_do_processo(texto: str) -> int | None:
    """Número de um processo sem ano, como ``"149"`` ou ``"179a"``.

    Args:
        texto: Processo como veio do PNCP.

    Returns:
        O número, ou ``None`` se o texto não começar por dígitos ou tiver separador.
    """
    achado = re.fullmatch(r"0*(\d+)[a-zA-Z]?", texto.strip())
    return int(achado.group(1)) if achado else None


def _casar_sem_ano(compra: Compra, editais: list[Edital]) -> tuple[list[Edital], str]:
    """Aplica os padrões de processo sem ano, na ordem, e para no primeiro que tiver candidato.

    Args:
        compra: Compra do PNCP com número legível e processo sem ano.
        editais: Editais da cidade.

    Returns:
        Os candidatos do primeiro padrão que achou algum (vazio se nenhum) e o nome do padrão.
    """
    numero_processo = _numero_do_processo(compra.processo_texto)
    familia = familia_modalidade(compra.modalidade)
    mesma_familia = [e for e in editais if familia_modalidade(e.campos.get("Modalidade", "")) == familia]

    def chaves(edital: Edital) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
        return numero_e_ano(edital.campos.get("Nº Licitação")), numero_e_ano(edital.campos.get("Nº Processo"))

    if numero_processo is not None:
        normal = [
            e for e in mesma_familia
            if chaves(e)[0] == compra.numero and (chaves(e)[1] or (None,))[0] == numero_processo
        ]
        if normal:
            return normal, "processo sem ano"
        trocado = [
            e for e in mesma_familia
            if chaves(e)[1] == compra.numero and (chaves(e)[0] or (None,))[0] == numero_processo
        ]
        if trocado:
            return trocado, "números trocados"
        if compra.numero is not None and numero_processo == compra.numero[0]:
            return [e for e in mesma_familia if chaves(e)[0] == compra.numero], "processo repete o número"
    return [], ""


def cruzar(editais: list[Edital], compras: list[Compra], janela: tuple[str, str]) -> Cruzamento:
    """Procura cada contratação do PNCP entre os editais raspados.

    Chave forte: o número/ano da compra é o ``Nº Licitação`` do edital **e** o
    processo/ano é o ``Nº Processo``. Número sozinho não basta: o mesmo número se
    repete entre modalidades no mesmo ano (pregão 83/2026 e dispensa 83/2026).

    Quando o processo no PNCP vem sem ano, valem os padrões de ``PADROES_SEM_ANO``,
    contados à parte em ``casadas_aproximadas``.

    Args:
        editais: Editais raspados da cidade.
        compras: Contratações do PNCP do órgão.
        janela: Datas da janela, para o relatório.

    Returns:
        O cruzamento, com cada compra classificada.
    """
    resultado = Cruzamento(janela=janela, compras=len(compras))
    por_processo: dict[tuple[int, int], list[Edital]] = {}
    for edital in editais:
        chave = numero_e_ano(edital.campos.get("Nº Processo"))
        if chave:
            por_processo.setdefault(chave, []).append(edital)
    for compra in compras:
        if compra.numero is None:
            resultado.sem_chave.append(compra.numero_controle)
            continue
        if compra.processo is not None:
            candidatos = por_processo.get(compra.processo, [])
            casados = [e for e in candidatos if numero_e_ano(e.campos.get("Nº Licitação")) == compra.numero]
            if casados:
                resultado.casadas.append((compra.numero_controle, casados[0].id_portal))
                continue
            if candidatos:
                resultado.so_processo.append((compra.numero_controle, candidatos[0].id_portal))
                continue
        else:
            candidatos, padrao = _casar_sem_ano(compra, editais)
            if len(candidatos) == 1:
                resultado.casadas_aproximadas.append((compra.numero_controle, candidatos[0].id_portal, padrao))
                continue
            if candidatos:
                resultado.sem_chave.append(compra.numero_controle)
                continue
        resultado.ausentes.append(compra)
        if compra.modalidade.startswith(PREFIXOS_COMPETITIVOS):
            resultado.ausentes_competitivas += 1
    return resultado

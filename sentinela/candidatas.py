"""Teste de prefeituras candidatas a entrar em ``cidades.yaml``.

Cada candidata passa pela coleta completa, com as mesmas regras da coleta diária, e só é aprovada com veredito
``ok`` e algum edital postado nos últimos ``DIAS_SEM_EDITAL`` dias: ``vazio_confirmado`` (módulo sem nenhum edital),
qualquer outro veredito e módulo parado ficam de fora, com o motivo. O CNPJ
vem do PNCP: o órgão "MUNICIPIO DE <NOME>" entre os que publicaram com o código IBGE da cidade, ou, se nenhum
publicou na janela, o CNPJ do rodapé do site, aceito só se o cadastro de órgãos do PNCP tiver a mesma razão social.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

from sentinela.coleta import AGENTE, coletar_cidade
from sentinela.lista import data_iso
from sentinela.modelos import Edital, Veredito
from sentinela.pncp import RITMO, Ritmo, orgaos_do_municipio
from sentinela.verificacao import verificar_cidade

URL_IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios/{ibge}"
URL_ORGAO_PNCP = "https://www.pncp.gov.br/api/pncp/v1/orgaos/{cnpj}"
DIAS_PNCP = 180
"""Janela da busca de órgãos do município no PNCP."""
DIAS_SEM_EDITAL = 365
"""Sem edital postado nesse prazo, o módulo está parado: em 20/12/2026 o último edital de Campo Belo era de
31/05/2019, com 121 compras dela no PNCP nos 60 dias anteriores."""
_CNPJ = re.compile(r"\b(\d{2})\.(\d{3})\.(\d{3})/(\d{4})-(\d{2})\b")


@dataclass
class Candidata:
    """Uma prefeitura a testar."""

    host: str
    ibge: str
    nome: str = ""
    uf: str = ""


@dataclass
class Avaliacao:
    """Resultado do teste de uma candidata."""

    nome: str
    uf: str
    host: str
    ibge: str
    veredito: str | None = None
    total: int | None = None
    aprovada: bool = False
    motivo: str = ""
    cnpj: str | None = None
    origem_cnpj: str = ""
    achados: list[str] = field(default_factory=list)
    ultima_postagem: str | None = None


def sem_acento(texto: str) -> str:
    """Maiúsculas sem acento e com espaços simples, para comparar nomes de município.

    Args:
        texto: Nome como vem do IBGE ou do PNCP.

    Returns:
        O nome normalizado.
    """
    decomposto = unicodedata.normalize("NFKD", texto)
    return " ".join("".join(c for c in decomposto if not unicodedata.combining(c)).upper().split())


def municipio_do_ibge(ibge: str, cliente: httpx.Client) -> tuple[str, str]:
    """Nome e UF de um município pela API de localidades do IBGE.

    Args:
        ibge: Código IBGE de 7 dígitos.
        cliente: Cliente HTTP.

    Returns:
        ``(nome, uf)``.

    Raises:
        httpx.HTTPError: Em falha de rede ou status diferente de 200.
        ValueError: Se a resposta não traz o município.
    """
    resposta = cliente.get(URL_IBGE.format(ibge=ibge))
    resposta.raise_for_status()
    dados = resposta.json()
    if not isinstance(dados, dict) or not dados.get("nome"):
        raise ValueError(f"IBGE sem município {ibge}")
    uf = (dados.get("microrregiao") or {}).get("mesorregiao", {}).get("UF", {}).get("sigla") or (
        (dados.get("regiao-imediata") or {}).get("regiao-intermediaria", {}).get("UF", {}).get("sigla")
    )
    if not uf:
        raise ValueError(f"IBGE sem UF para {ibge}")
    return dados["nome"], uf


def _razao_do_municipio(nome: str) -> str:
    """Razão social que o PNCP usa para a prefeitura.

    Args:
        nome: Nome do município.

    Returns:
        ``MUNICIPIO DE <NOME>`` normalizado.
    """
    return sem_acento(f"Municipio de {nome}")


def cnpj_pelo_pncp(orgaos: dict[str, str], nome: str) -> str | None:
    """Escolhe, entre os órgãos que publicaram com o código IBGE, o da prefeitura.

    Args:
        orgaos: CNPJ → razão social, como ``orgaos_do_municipio`` devolve.
        nome: Nome do município.

    Returns:
        O CNPJ, se exatamente um órgão tem a razão social da prefeitura; senão ``None``.
    """
    alvo = _razao_do_municipio(nome)
    achados = [cnpj for cnpj, razao in orgaos.items() if sem_acento(razao) == alvo]
    return achados[0] if len(achados) == 1 else None


def cnpjs_do_site(html: str) -> list[str]:
    """CNPJs escritos com pontuação no HTML do site, na ordem em que aparecem.

    Args:
        html: HTML da página inicial.

    Returns:
        Os CNPJs só com dígitos, sem repetição.
    """
    vistos: list[str] = []
    for partes in _CNPJ.findall(html):
        cnpj = "".join(partes)
        if cnpj not in vistos and len(set(cnpj)) > 1:
            vistos.append(cnpj)
    return vistos


def confirmar_cnpj(cnpj: str, nome: str, cliente: httpx.Client, ritmo: Ritmo) -> bool:
    """Confere no cadastro de órgãos do PNCP que o CNPJ é da prefeitura.

    Args:
        cnpj: CNPJ só com dígitos.
        nome: Nome do município.
        cliente: Cliente HTTP.
        ritmo: Espaçamento dos pedidos ao PNCP.

    Returns:
        ``True`` se o PNCP tem o órgão com a razão social ``MUNICIPIO DE <NOME>``.
    """
    ritmo.esperar()
    resposta = cliente.get(URL_ORGAO_PNCP.format(cnpj=cnpj))
    if resposta.status_code != 200:
        return False
    return sem_acento(resposta.json().get("razaoSocial") or "") == _razao_do_municipio(nome)


def achar_cnpj(
    candidata: Candidata, cliente: httpx.Client, hoje: date, ritmo: Ritmo = RITMO
) -> tuple[str | None, str]:
    """Procura o CNPJ da prefeitura no PNCP e, se preciso, no rodapé do site.

    Args:
        candidata: Prefeitura, com nome e código IBGE.
        cliente: Cliente HTTP para o site e o cadastro de órgãos.
        hoje: Último dia da janela da busca de órgãos.
        ritmo: Espaçamento dos pedidos ao PNCP.

    Returns:
        ``(cnpj, origem)``; sem CNPJ confirmado, ``(None, motivo)``.
    """
    orgaos = orgaos_do_municipio(candidata.ibge, hoje - timedelta(days=DIAS_PNCP), hoje, ritmo=ritmo)
    cnpj = cnpj_pelo_pncp(orgaos, candidata.nome)
    if cnpj:
        return cnpj, f"PNCP, órgãos com o código IBGE em {DIAS_PNCP} dias"
    try:
        resposta = cliente.get(candidata.host + "/")
        resposta.raise_for_status()
    except httpx.HTTPError as erro:
        return None, f"nenhum órgão MUNICIPIO DE no PNCP em {DIAS_PNCP} dias; site ilegível ({erro})"
    for cnpj in cnpjs_do_site(resposta.text):
        if confirmar_cnpj(cnpj, candidata.nome, cliente, ritmo):
            return cnpj, "rodapé do site, com a razão social conferida no cadastro de órgãos do PNCP"
    return None, f"nenhum órgão MUNICIPIO DE no PNCP em {DIAS_PNCP} dias nem CNPJ do site no cadastro do PNCP"


def ultima_postagem(editais: list[Edital]) -> date | None:
    """Data de postagem mais recente entre os editais, pelo campo ``Postagem`` do portal.

    Args:
        editais: Editais lidos.

    Returns:
        A data, ou ``None`` se nenhum edital tem data de postagem legível.
    """
    datas = [data_iso(e.campos.get("Postagem")) for e in editais]
    legiveis = [datetime.strptime(d[:10], "%Y-%m-%d").date() for d in datas if d]
    return max(legiveis, default=None)


def avaliar(candidata: Candidata, pasta: Path, hoje: date, ritmo: Ritmo = RITMO) -> Avaliacao:
    """Coleta e verifica o portal de uma candidata e procura o CNPJ.

    Args:
        candidata: Prefeitura a testar.
        pasta: Onde guardar as respostas brutas da coleta.
        hoje: Data de referência da busca de CNPJ.
        ritmo: Espaçamento dos pedidos ao PNCP.

    Returns:
        A avaliação; o CNPJ só é procurado para candidata aprovada.
    """
    avaliacao = Avaliacao(candidata.nome, candidata.uf, candidata.host, candidata.ibge)
    coleta = coletar_cidade(candidata.host, pasta)
    resultado = verificar_cidade(
        candidata.nome, candidata.host, coleta.paginas, coleta.csvs, achados_coleta=coleta.achados
    )
    avaliacao.veredito = resultado.veredito.value
    avaliacao.total = resultado.total_informado
    avaliacao.achados = [f"{a.gravidade.value} [{a.regra}] {a.detalhe}" for a in resultado.achados]
    if resultado.veredito is Veredito.VAZIO_CONFIRMADO:
        avaliacao.motivo = "módulo de editais sem nenhum edital"
        return avaliacao
    if resultado.veredito is not Veredito.OK:
        primeiro = next((a for a in resultado.achados if a.gravidade is not Veredito.OK), None)
        avaliacao.motivo = f"veredito {resultado.veredito.value}" + (f": {primeiro.detalhe}" if primeiro else "")
        return avaliacao
    postagem = ultima_postagem(resultado.editais)
    avaliacao.ultima_postagem = postagem.isoformat() if postagem else None
    if postagem is None:
        avaliacao.motivo = "nenhum edital com data de postagem legível"
        return avaliacao
    if (hoje - postagem).days > DIAS_SEM_EDITAL:
        avaliacao.motivo = f"módulo parado: último edital postado em {postagem:%d/%m/%Y}"
        return avaliacao
    avaliacao.aprovada = True
    with httpx.Client(headers={"User-Agent": AGENTE}, timeout=60, follow_redirects=True) as cliente:
        avaliacao.cnpj, avaliacao.origem_cnpj = achar_cnpj(candidata, cliente, hoje, ritmo)
    return avaliacao


def linha_yaml(avaliacao: Avaliacao) -> str:
    """A linha de ``cidades.yaml`` de uma candidata aprovada, no formato do arquivo.

    Args:
        avaliacao: Avaliação aprovada.

    Returns:
        A linha, com o recuo da lista.
    """
    cnpj = f'"{avaliacao.cnpj}"' if avaliacao.cnpj else "null"
    return (
        f'  - {{nome: {avaliacao.nome}, uf: {avaliacao.uf}, host: "{avaliacao.host}", '
        f'ibge: "{avaliacao.ibge}", cnpj: {cnpj}}}'
    )


def ler_candidatas(arquivo: Path) -> list[Candidata]:
    """Lê o arquivo de candidatas: uma lista YAML de ``{host, ibge}``, com ``nome`` e ``uf`` opcionais.

    Args:
        arquivo: Arquivo YAML.

    Returns:
        As candidatas, com o host reduzido a esquema e domínio.

    Raises:
        ValueError: Se uma candidata não tem host ou código IBGE de 7 dígitos.
    """
    candidatas: list[Candidata] = []
    for item in yaml.safe_load(arquivo.read_text(encoding="utf-8"))["candidatas"]:
        partes = urlsplit(str(item.get("host") or ""))
        ibge = str(item.get("ibge") or "")
        if not partes.scheme or not partes.netloc or not re.fullmatch(r"\d{7}", ibge):
            raise ValueError(f"candidata sem host ou código IBGE válido: {item}")
        host = f"{partes.scheme}://{partes.netloc}"
        candidatas.append(Candidata(host, ibge, str(item.get("nome") or ""), str(item.get("uf") or "")))
    return candidatas


def rodar_candidatas(
    arquivo_cidades: Path, arquivo_candidatas: Path, destino: Path, limite: int | None = None
) -> list[Avaliacao]:
    """Testa as candidatas que ainda não estão em ``cidades.yaml``, uma de cada vez.

    Grava ``candidatas.json`` com todas as avaliações em ``destino``, a cada candidata, para não perder o que já foi
    testado se a execução parar no meio.

    Args:
        arquivo_cidades: ``cidades.yaml`` atual.
        arquivo_candidatas: Arquivo de candidatas (``ler_candidatas``).
        destino: Pasta das respostas brutas e do relatório.
        limite: Quantas candidatas testar, no máximo.

    Returns:
        As avaliações, na ordem do arquivo.
    """
    atuais = yaml.safe_load(arquivo_cidades.read_text(encoding="utf-8"))["cidades"]
    ja_usados = {urlsplit(c["host"]).netloc.removeprefix("www.") for c in atuais} | {str(c["ibge"]) for c in atuais}
    pendentes = [
        c for c in ler_candidatas(arquivo_candidatas)
        if urlsplit(c.host).netloc.removeprefix("www.") not in ja_usados and c.ibge not in ja_usados
    ][:limite]
    avaliacoes: list[Avaliacao] = []
    destino.mkdir(parents=True, exist_ok=True)
    hoje = date.today()
    with httpx.Client(headers={"User-Agent": AGENTE}, timeout=60) as cliente_ibge:
        for numero, candidata in enumerate(pendentes, start=1):
            if not candidata.nome or not candidata.uf:
                candidata.nome, candidata.uf = municipio_do_ibge(candidata.ibge, cliente_ibge)
            print(f"[{numero}/{len(pendentes)}] {candidata.nome}/{candidata.uf} {candidata.host}", flush=True)
            avaliacao = avaliar(candidata, destino / candidata.ibge, hoje)
            avaliacoes.append(avaliacao)
            print(f"    {_resumo(avaliacao)}", flush=True)
            (destino / "candidatas.json").write_text(
                json.dumps([asdict(a) for a in avaliacoes], ensure_ascii=False, indent=1), encoding="utf-8"
            )
    return avaliacoes


def _resumo(avaliacao: Avaliacao) -> str:
    """Uma linha com o resultado do teste.

    Args:
        avaliacao: Avaliação de uma candidata.

    Returns:
        Veredito, total e CNPJ, ou o motivo da recusa.
    """
    if not avaliacao.aprovada:
        return f"recusada: {avaliacao.motivo}"
    cnpj = avaliacao.cnpj or f"sem CNPJ ({avaliacao.origem_cnpj})"
    return f"aprovada: {avaliacao.total} editais, o mais recente postado em {avaliacao.ultima_postagem}; CNPJ {cnpj}"


def relatorio(avaliacoes: list[Avaliacao]) -> str:
    """Texto final: contagem, linhas para ``cidades.yaml`` e recusas com o motivo.

    Args:
        avaliacoes: Avaliações da execução.

    Returns:
        O relatório.
    """
    aprovadas = [a for a in avaliacoes if a.aprovada]
    linhas = [f"{len(aprovadas)} de {len(avaliacoes)} candidatas aprovadas"]
    if aprovadas:
        linhas += ["", "linhas para cidades.yaml (conferir antes de colar):"] + [linha_yaml(a) for a in aprovadas]
    recusadas = [a for a in avaliacoes if not a.aprovada]
    if recusadas:
        linhas += ["", "recusadas:"] + [f"  {a.nome}/{a.uf} {a.host}: {a.motivo}" for a in recusadas]
    return "\n".join(linhas)

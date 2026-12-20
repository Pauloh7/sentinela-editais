"""Linha de comando: coleta, verifica, cruza com o PNCP e gera o painel.

Uso::

    python -m sentinela.executar coletar cidades.yaml data
    python -m sentinela.executar coletar cidades.yaml data --cidade Andradina --sem-pncp
    python -m sentinela.executar coletar cidades.yaml data --portais-simultaneos 1
    python -m sentinela.executar reverificar data/execucoes/20261219T001341 data
    python -m sentinela.executar pncp data/execucoes/20261219T001341 cidades.yaml
    python -m sentinela.executar lista cidades.yaml data site
    python -m sentinela.executar feed data site
    python -m sentinela.executar candidatas cidades.yaml candidatas.yaml saida --limite 10
    python -m sentinela.executar orgaos 3502101
"""

from __future__ import annotations

import argparse
import gzip
import json
import socket
import traceback
import unicodedata
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from sentinela.coleta import Coleta, coletar_cidade, ler_guardados
from sentinela.candidatas import relatorio, rodar_candidatas
from sentinela.feed import gerar_feed
from sentinela.lista import gerar_lista
from sentinela.modelos import Achado, Edital, Veredito
from sentinela.novidades import comparar_cidade, gravar_base, ler_base, resumo, serializar
from sentinela.painel import gerar_painel, situacao_pncp
from sentinela.pncp import Medicao, compras_de_registros, cruzar, orgaos_do_municipio, registros_do_orgao
from sentinela.verificacao import verificar_cidade

FUSO = timezone(timedelta(hours=-3))
JANELA_PNCP_DIAS = 60
PORTAIS_SIMULTANEOS = 4
"""Portais coletados ao mesmo tempo; dentro de cada portal a coleta segue uma requisição por vez, com a pausa."""


def _execucao_anterior(pasta_dados: Path, atual: str) -> dict[str, dict[str, Any]]:
    """Carrega, por cidade, o resultado da última execução anterior à atual.

    Args:
        pasta_dados: Pasta ``data``.
        atual: Identificador da execução atual, para não se comparar consigo mesma.

    Returns:
        Nome da cidade → resultado da cidade na execução anterior (vazio se não houver).
    """
    pastas = sorted(
        p for p in (pasta_dados / "execucoes").glob("*")
        if p.name < atual and (p / "resultado.json").exists()
    )
    if not pastas:
        return {}
    dados = json.loads((pastas[-1] / "resultado.json").read_text(encoding="utf-8"))
    return {c["cidade"]: c for c in dados["cidades"]}


def _slug(nome: str) -> str:
    """Nome de pasta para uma cidade.

    Args:
        nome: Nome da cidade.

    Returns:
        O nome em minúsculas, sem acentos nem espaços.
    """
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii")
    return "".join(ch for ch in sem_acento.lower() if ch.isalnum())


ARQUIVO_PNCP = "pncp.json.gz"


def _baixar_pncp(cnpj: str, inicio: date, fim: date, arquivo: Path) -> None:
    """Baixa os registros do PNCP de um órgão e os guarda como vieram da API, com o custo das consultas.

    Uma exceção inesperada vira falha gravada no arquivo, para a cidade aparecer como "PNCP falhou" e não como
    zero compras, sem derrubar a execução.

    Args:
        cnpj: CNPJ da prefeitura.
        inicio: Primeiro dia da janela.
        fim: Último dia da janela.
        arquivo: Onde gravar (JSON compactado).
    """
    medicao = Medicao()
    try:
        registros, falhas = registros_do_orgao(cnpj, inicio, fim, medicao=medicao)
    except Exception as erro:
        traceback.print_exc()
        registros, falhas = [], [f"falha inesperada no PNCP: {type(erro).__name__}: {erro}"]
    conteudo = {
        "cnpj": cnpj,
        "janela": [inicio.isoformat(), fim.isoformat()],
        "baixado_em": datetime.now(FUSO).isoformat(timespec="seconds"),
        "consultas": asdict(medicao),
        "falhas": falhas,
        "registros": registros,
    }
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(gzip.compress(json.dumps(conteudo, ensure_ascii=False).encode("utf-8")))


def _consultas_pncp(arquivo: Path) -> dict[str, Any] | None:
    """Lê quanto custaram as consultas de um órgão ao PNCP.

    Args:
        arquivo: Registros do PNCP gravados por ``_baixar_pncp``.

    Returns:
        A ``Medicao`` serializada, ou ``None`` em arquivo de antes da medição.
    """
    consultas: dict[str, Any] | None = json.loads(gzip.decompress(arquivo.read_bytes()).decode("utf-8")).get(
        "consultas"
    )
    return consultas


def texto_custo_pncp(consultas: dict[str, Any] | None) -> str:
    """Resume, para o log e o resumo do Actions, quanto custaram as consultas de um órgão ao PNCP.

    Args:
        consultas: ``Medicao`` serializada, ou ``None``.

    Returns:
        Pedidos, repetições por motivo e segundos; ``sem medição`` quando não há medição.
    """
    if consultas is None:
        return "sem medição"
    repeticoes = ", ".join(f"{motivo}: {qtde}" for motivo, qtde in sorted(consultas["repeticoes"].items()))
    return f"{consultas['pedidos']} pedidos em {consultas['segundos']:.0f} s, repetições: {repeticoes or 'nenhuma'}"


def _falhas_seguidas(cruzamento: dict[str, Any] | None, consultado: bool, anteriores: int) -> int:
    """Quantas execuções seguidas, até esta, o PNCP falhou na cidade.

    Args:
        cruzamento: Bloco ``pncp`` desta execução, ou ``None``.
        consultado: Se esta execução consultou o PNCP para a cidade.
        anteriores: O mesmo contador na execução anterior.

    Returns:
        ``anteriores + 1`` se falhou, ``0`` se deu certo, ``anteriores`` se o PNCP não foi consultado.
    """
    if not consultado or cruzamento is None:
        return anteriores
    return anteriores + 1 if cruzamento["falhas"] else 0


def _cruzamento(editais: list[Edital], arquivo: Path) -> dict[str, Any]:
    """Cruza os editais com os registros do PNCP guardados.

    Args:
        editais: Editais da cidade.
        arquivo: Registros do PNCP gravados por ``_baixar_pncp``.

    Returns:
        O cruzamento serializado.
    """
    conteudo = json.loads(gzip.decompress(arquivo.read_bytes()).decode("utf-8"))
    compras, falhas = compras_de_registros(conteudo["cnpj"], conteudo["registros"])
    cruzamento = cruzar(editais, compras, tuple(conteudo["janela"]))
    cruzamento.falhas = conteudo["falhas"] + falhas
    return asdict(cruzamento)


def _imprimir_pncp(cruzamento: dict[str, Any] | None, consultado: bool) -> None:
    """Imprime o status do PNCP de uma cidade e, se houve falha, a primeira delas.

    Args:
        cruzamento: Bloco ``pncp`` do resultado da cidade, ou ``None``.
        consultado: Se a execução consultou o PNCP.
    """
    print(f"    PNCP: {situacao_pncp(cruzamento, consultado)}", flush=True)
    if consultado and cruzamento is not None and cruzamento["falhas"]:
        print(f"      primeira falha: {cruzamento['falhas'][0][:160]}", flush=True)


@dataclass
class _ColetaCronometrada:
    """Coleta de uma cidade com o horário em que começou e terminou."""

    coleta: Coleta
    inicio: datetime
    fim: datetime


def _nome_do_host(host: str) -> str:
    """Nome do portal, em minúsculas e sem ``www.``.

    Args:
        host: URL base do portal.

    Returns:
        O nome, ex. ``andradina.sp.gov.br``.
    """
    return urlparse(host).netloc.lower().removeprefix("www.")


def _enderecos(nome: str) -> frozenset[str]:
    """Endereços IP de um nome, pelo DNS.

    Args:
        nome: Nome do portal.

    Returns:
        Os IPs; vazio quando o nome não resolve (a coleta dessa cidade vai falhar por conta própria).
    """
    try:
        return frozenset(str(info[4][0]) for info in socket.getaddrinfo(nome, 443, proto=socket.IPPROTO_TCP))
    except OSError:
        return frozenset()


def _agrupar_por_servidor(cidades: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Junta as cidades que dividem um servidor, para nunca coletar duas delas ao mesmo tempo.

    Dois portais ficam no mesmo grupo quando têm o mesmo nome (com ou sem ``www.``) ou algum IP em comum: domínios
    diferentes da Instar respondem do mesmo IP (em 20/12/2026, Candeias, Itapuí e Inocência em 177.70.14.19).
    Portais atrás do Cloudflare mostram o IP do Cloudflare, não o do servidor; quando dois deles dividem um IP,
    ficam juntos também.

    Args:
        cidades: Cidades do arquivo YAML.

    Returns:
        Os grupos, cada um com as cidades na ordem do arquivo.
    """
    grupos: list[tuple[set[str], set[str], list[int]]] = []
    for posicao, cidade in enumerate(cidades):
        nome = _nome_do_host(cidade["host"])
        nomes, ips, membros = {nome}, set(_enderecos(nome)), [posicao]
        restantes = []
        for grupo in grupos:
            if grupo[0] & nomes or grupo[1] & ips:
                nomes |= grupo[0]
                ips |= grupo[1]
                membros += grupo[2]
            else:
                restantes.append(grupo)
        grupos = [*restantes, (nomes, ips, membros)]
    grupos.sort(key=lambda grupo: min(grupo[2]))
    return [[cidades[posicao] for posicao in sorted(grupo[2])] for grupo in grupos]


def _coletar_servidor(cidades: list[dict[str, Any]], pasta_execucao: Path) -> dict[str, _ColetaCronometrada]:
    """Coleta, uma depois da outra, as cidades de um mesmo servidor.

    Uma exceção inesperada numa cidade vira achado de erro dessa cidade, com o rastro impresso, e não derruba as
    outras cidades nem a execução.

    Args:
        cidades: Cidades do arquivo YAML que ficam no mesmo servidor.
        pasta_execucao: Pasta da execução.

    Returns:
        Nome da cidade → sua coleta cronometrada.
    """
    coletas: dict[str, _ColetaCronometrada] = {}
    for cidade in cidades:
        inicio = datetime.now(FUSO)
        try:
            coleta = coletar_cidade(cidade["host"], pasta_execucao / _slug(cidade["nome"]))
        except Exception as erro:
            traceback.print_exc()
            detalhe = f"falha inesperada na coleta: {type(erro).__name__}: {erro}"
            coleta = Coleta(achados=[Achado(Veredito.ERRO, "coleta", detalhe)])
        coletas[cidade["nome"]] = _ColetaCronometrada(coleta, inicio, datetime.now(FUSO))
    return coletas


def coletar(
    arquivo_cidades: Path,
    pasta_dados: Path,
    so_cidade: str | None,
    com_pncp: bool,
    simultaneos: int = PORTAIS_SIMULTANEOS,
) -> Path:
    """Roda a coleta e a verificação de todas as cidades do arquivo.

    Até ``simultaneos`` portais são coletados ao mesmo tempo, cada servidor (``_agrupar_por_servidor``) por uma única
    linha de execução. O PNCP não depende do portal e começa junto, numa linha de execução própria, um órgão por vez,
    no ritmo de ``sentinela.pncp.RITMO``. A verificação, o cruzamento e a gravação seguem a ordem do arquivo YAML, à
    medida que cada cidade fica pronta nas duas fontes. Cada cidade é comparada com a sua última coleta aprovada
    (``sentinela.novidades``), e a base de comparação é regravada no fim; com ``so_cidade``, as outras cidades mantêm
    a base que tinham.

    Args:
        arquivo_cidades: YAML com as cidades.
        pasta_dados: Pasta onde ficam as execuções e o painel.
        so_cidade: Se informado, roda só a cidade com esse nome.
        com_pncp: Se ``False``, pula o cruzamento com o PNCP.
        simultaneos: Quantos portais coletar ao mesmo tempo (1 = um depois do outro).

    Returns:
        A pasta da execução.
    """
    todas = yaml.safe_load(arquivo_cidades.read_text(encoding="utf-8"))["cidades"]
    cidades = [c for c in todas if c["nome"] == so_cidade] if so_cidade else todas
    agora = datetime.now(FUSO)
    execucao = agora.strftime("%Y%m%dT%H%M%S")
    pasta_execucao = pasta_dados / "execucoes" / execucao
    anterior = _execucao_anterior(pasta_dados, execucao)
    fim = agora.date()
    inicio = fim - timedelta(days=JANELA_PNCP_DIAS)

    base, origem_base = ler_base(pasta_dados)
    atuais: dict[str, list[dict[str, Any]]] = {}
    resultados: list[dict[str, Any]] = []
    pasta_execucao.mkdir(parents=True, exist_ok=True)
    with (
        ThreadPoolExecutor(max_workers=max(1, simultaneos)) as executor,
        ThreadPoolExecutor(max_workers=1) as executor_pncp,
        (pasta_execucao / "editais.jsonl").open("w", encoding="utf-8") as saida_editais,
    ):
        futuros_pncp: dict[str, Future[None]] = {}
        if com_pncp:
            for cidade in cidades:
                if cidade.get("cnpj"):
                    arquivo_pncp = pasta_execucao / _slug(cidade["nome"]) / ARQUIVO_PNCP
                    futuros_pncp[cidade["nome"]] = executor_pncp.submit(
                        _baixar_pncp, str(cidade["cnpj"]), inicio, fim, arquivo_pncp
                    )
        futuros: dict[str, Future[dict[str, _ColetaCronometrada]]] = {}
        for grupo in _agrupar_por_servidor(cidades):
            futuro = executor.submit(_coletar_servidor, grupo, pasta_execucao)
            futuros.update({cidade["nome"]: futuro for cidade in grupo})
        for cidade in cidades:
            nome = cidade["nome"]
            cronometrada = futuros[nome].result()[nome]
            coleta = cronometrada.coleta
            print(f"[{cronometrada.inicio:%H:%M:%S}-{cronometrada.fim:%H:%M:%S}] {nome}", flush=True)
            previo = anterior.get(nome, {})
            resultado = verificar_cidade(
                nome,
                cidade["host"],
                coleta.paginas,
                coleta.csvs,
                estrutura_anterior=previo.get("estrutura"),
                total_anterior=previo.get("total_informado"),
                achados_coleta=coleta.achados,
            )
            registro: dict[str, Any] = {
                "cidade": nome,
                "uf": cidade.get("uf"),
                "host": cidade["host"],
                "veredito": resultado.veredito.value,
                "total_informado": resultado.total_informado,
                "qtde_extraida": resultado.qtde_extraida,
                "qtde_paginas": resultado.qtde_paginas,
                "achados": [_achado(a) for a in resultado.achados],
                "estrutura": resultado.estrutura,
                "pncp": None,
            }
            if nome in futuros_pncp:
                futuros_pncp[nome].result()
                arquivo_pncp = pasta_execucao / _slug(nome) / ARQUIVO_PNCP
                registro["pncp"] = _cruzamento(resultado.editais, arquivo_pncp)
                registro["pncp_consultas"] = _consultas_pncp(arquivo_pncp)
            registro["pncp_falhas_seguidas"] = _falhas_seguidas(
                registro["pncp"], nome in futuros_pncp, int(previo.get("pncp_falhas_seguidas") or 0)
            )
            atuais[nome] = [{"cidade": nome, **asdict(edital)} for edital in resultado.editais]
            registro["novidades"] = serializar(
                comparar_cidade(resultado.veredito.value, atuais[nome], base.get(nome), origem_base.get(nome))
            )
            resultados.append(registro)
            for edital in atuais[nome]:
                saida_editais.write(json.dumps(edital, ensure_ascii=False) + "\n")
            print(
                f"    {resultado.veredito.value}: total {resultado.total_informado}, "
                f"extraídos {resultado.qtde_extraida}, achados {len(resultado.achados)}",
                flush=True,
            )
            _imprimir_pncp(registro["pncp"], com_pncp)
            if nome in futuros_pncp:
                print(f"      consultas: {texto_custo_pncp(registro['pncp_consultas'])}", flush=True)
            print(f"    novidades: {resumo(registro['novidades'])}", flush=True)

    dados = {
        "execucao": execucao,
        "janela_pncp": f"{inicio.isoformat()} a {fim.isoformat()}" if com_pncp else None,
        "cidades": resultados,
    }
    (pasta_execucao / "resultado.json").write_text(
        json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    painel = gerar_painel(dados)
    (pasta_execucao / "painel.html").write_text(painel, encoding="utf-8")
    (pasta_dados / "painel.html").write_text(gerar_painel(dados, com_lista=True), encoding="utf-8")
    vereditos = {r["cidade"]: r["veredito"] for r in resultados}
    gravar_base(pasta_dados, [c["nome"] for c in todas], vereditos, atuais, execucao)
    return pasta_execucao


REGRAS_DA_REDE = ("coleta", "robots")
"""Regras de achados que vêm da rede e não podem ser refeitas a partir dos arquivos."""


def reverificar(pasta_execucao: Path, pasta_dados: Path) -> None:
    """Aplica as regras atuais a uma execução gravada, sem acessar a rede.

    Relê as páginas, os CSVs e os registros do PNCP guardados de cada cidade e
    regrava ``resultado.json``, ``editais.jsonl`` e o painel. Os achados de rede
    vêm do resultado original. Cidade sem registros do PNCP guardados mantém o
    cruzamento original.

    Args:
        pasta_execucao: Pasta da execução a refazer.
        pasta_dados: Pasta ``data``, para achar a execução anterior e gravar o painel.
    """
    arquivo = pasta_execucao / "resultado.json"
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    anterior = _execucao_anterior(pasta_dados, dados["execucao"])
    with (pasta_execucao / "editais.jsonl").open("w", encoding="utf-8") as saida_editais:
        for registro in dados["cidades"]:
            nome = registro["cidade"]
            coleta = ler_guardados(pasta_execucao / _slug(nome), registro["host"])
            da_rede = [
                Achado(Veredito(a["gravidade"]), a["regra"], a["detalhe"])
                for a in registro["achados"]
                if a["regra"] in REGRAS_DA_REDE
            ]
            previo = anterior.get(nome, {})
            resultado = verificar_cidade(
                nome,
                registro["host"],
                coleta.paginas,
                coleta.csvs,
                estrutura_anterior=previo.get("estrutura"),
                total_anterior=previo.get("total_informado"),
                achados_coleta=da_rede + coleta.achados,
            )
            arquivo_pncp = pasta_execucao / _slug(nome) / ARQUIVO_PNCP
            if arquivo_pncp.exists():
                registro["pncp"] = _cruzamento(resultado.editais, arquivo_pncp)
            registro.update(
                veredito=resultado.veredito.value,
                total_informado=resultado.total_informado,
                qtde_extraida=resultado.qtde_extraida,
                qtde_paginas=resultado.qtde_paginas,
                achados=[_achado(a) for a in resultado.achados],
                estrutura=resultado.estrutura,
            )
            for edital in resultado.editais:
                saida_editais.write(json.dumps({"cidade": nome, **asdict(edital)}, ensure_ascii=False) + "\n")
            print(f"{nome}: {resultado.veredito.value}, {len(resultado.achados)} achado(s)")
            _imprimir_pncp(registro["pncp"], dados["janela_pncp"] is not None)
    dados["reverificado_em"] = datetime.now(FUSO).isoformat(timespec="seconds")
    arquivo.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    painel = gerar_painel(dados)
    (pasta_execucao / "painel.html").write_text(painel, encoding="utf-8")
    pasta_dados.mkdir(parents=True, exist_ok=True)
    (pasta_dados / "painel.html").write_text(gerar_painel(dados, com_lista=True), encoding="utf-8")


def baixar_pncp_da_execucao(pasta_execucao: Path, arquivo_cidades: Path) -> None:
    """Baixa o PNCP de uma execução gravada, na janela dela, para as cidades com CNPJ.

    Serve para execuções coletadas sem os registros do PNCP guardados, ou em que o
    PNCP falhou; depois, ``reverificar`` refaz o cruzamento a partir deles.

    Args:
        pasta_execucao: Pasta da execução.
        arquivo_cidades: YAML com as cidades (de onde vem o CNPJ).
    """
    dados = json.loads((pasta_execucao / "resultado.json").read_text(encoding="utf-8"))
    inicio, fim = (date.fromisoformat(d) for d in dados["janela_pncp"].split(" a "))
    cnpjs = {c["nome"]: c.get("cnpj") for c in yaml.safe_load(arquivo_cidades.read_text(encoding="utf-8"))["cidades"]}
    for registro in dados["cidades"]:
        cnpj = cnpjs.get(registro["cidade"])
        if not cnpj:
            continue
        print(f"[{datetime.now(FUSO):%H:%M:%S}] PNCP {registro['cidade']}", flush=True)
        arquivo = pasta_execucao / _slug(registro["cidade"]) / ARQUIVO_PNCP
        _baixar_pncp(str(cnpj), inicio, fim, arquivo)
        conteudo = json.loads(gzip.decompress(arquivo.read_bytes()).decode("utf-8"))
        falhas = conteudo["falhas"]
        print(f"    registros: {len(conteudo['registros'])}, consultas que falharam: {len(falhas)}", flush=True)
        print(f"    consultas: {texto_custo_pncp(_consultas_pncp(arquivo))}", flush=True)
        if falhas:
            print(f"      primeira falha: {falhas[0][:160]}", flush=True)
    print("o cruzamento só é refeito com: python -m sentinela.executar reverificar <execução> <dados>")


def _achado(achado: Achado) -> dict[str, str]:
    """Serializa uma constatação.

    Args:
        achado: Constatação da verificação.

    Returns:
        Dicionário pronto para JSON.
    """
    return {"gravidade": Veredito(achado.gravidade).value, "regra": achado.regra, "detalhe": achado.detalhe}


def main() -> None:
    """Ponto de entrada da linha de comando."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="comando", required=True)
    p_coletar = sub.add_parser("coletar", help="coleta, verifica e gera o painel")
    p_coletar.add_argument("cidades", type=Path)
    p_coletar.add_argument("dados", type=Path)
    p_coletar.add_argument("--cidade")
    p_coletar.add_argument("--sem-pncp", action="store_true")
    p_coletar.add_argument("--portais-simultaneos", type=int, default=PORTAIS_SIMULTANEOS)
    p_reverificar = sub.add_parser("reverificar", help="aplica as regras atuais a uma execução gravada")
    p_reverificar.add_argument("execucao", type=Path)
    p_reverificar.add_argument("dados", type=Path)
    p_pncp = sub.add_parser("pncp", help="baixa o PNCP de uma execução gravada")
    p_pncp.add_argument("execucao", type=Path)
    p_pncp.add_argument("cidades", type=Path)
    p_lista = sub.add_parser("lista", help="gera a página com todos os editais da base")
    p_lista.add_argument("cidades", type=Path)
    p_lista.add_argument("dados", type=Path)
    p_lista.add_argument("destino", type=Path)
    p_feed = sub.add_parser("feed", help="gera o feed Atom com as novidades das últimas execuções")
    p_feed.add_argument("dados", type=Path)
    p_feed.add_argument("destino", type=Path)
    p_candidatas = sub.add_parser("candidatas", help="testa prefeituras candidatas a entrar em cidades.yaml")
    p_candidatas.add_argument("cidades", type=Path)
    p_candidatas.add_argument("candidatas", type=Path)
    p_candidatas.add_argument("destino", type=Path)
    p_candidatas.add_argument("--limite", type=int, help="quantas candidatas testar, no máximo")
    p_orgaos = sub.add_parser("orgaos", help="lista os órgãos de um município no PNCP")
    p_orgaos.add_argument("ibge")
    p_orgaos.add_argument("--dias", type=int, default=120)
    args = parser.parse_args()

    if args.comando == "coletar":
        pasta = coletar(args.cidades, args.dados, args.cidade, not args.sem_pncp, args.portais_simultaneos)
        print(f"resultado em {pasta}")
    elif args.comando == "reverificar":
        reverificar(args.execucao, args.dados)
    elif args.comando == "pncp":
        baixar_pncp_da_execucao(args.execucao, args.cidades)
    elif args.comando == "lista":
        print(f"lista em {gerar_lista(args.cidades, args.dados, args.destino)}")
    elif args.comando == "candidatas":
        print(relatorio(rodar_candidatas(args.cidades, args.candidatas, args.destino, args.limite)))
    elif args.comando == "feed":
        print(f"feed em {gerar_feed(args.dados, args.destino)}")
    else:
        hoje = date.today()
        for cnpj, razao in sorted(orgaos_do_municipio(args.ibge, hoje - timedelta(days=args.dias), hoje).items()):
            print(cnpj, razao)


if __name__ == "__main__":
    main()

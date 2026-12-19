"""Linha de comando: coleta, verifica, cruza com o PNCP e gera o painel.

Uso::

    python -m sentinela.executar coletar cidades.yaml data
    python -m sentinela.executar coletar cidades.yaml data --cidade Andradina --sem-pncp
    python -m sentinela.executar reverificar data/execucoes/20261219T001341 data
    python -m sentinela.executar pncp data/execucoes/20261219T001341 cidades.yaml
    python -m sentinela.executar orgaos 3502101
"""

from __future__ import annotations

import argparse
import gzip
import json
import unicodedata
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from sentinela.coleta import coletar_cidade, ler_guardados
from sentinela.modelos import Achado, Edital, Veredito
from sentinela.painel import gerar_painel, situacao_pncp
from sentinela.pncp import compras_de_registros, cruzar, orgaos_do_municipio, registros_do_orgao
from sentinela.verificacao import verificar_cidade

FUSO = timezone(timedelta(hours=-3))
JANELA_PNCP_DIAS = 60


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
    """Baixa os registros do PNCP de um órgão e os guarda como vieram da API.

    Args:
        cnpj: CNPJ da prefeitura.
        inicio: Primeiro dia da janela.
        fim: Último dia da janela.
        arquivo: Onde gravar (JSON compactado).
    """
    registros, falhas = registros_do_orgao(cnpj, inicio, fim)
    conteudo = {
        "cnpj": cnpj,
        "janela": [inicio.isoformat(), fim.isoformat()],
        "baixado_em": datetime.now(FUSO).isoformat(timespec="seconds"),
        "falhas": falhas,
        "registros": registros,
    }
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(gzip.compress(json.dumps(conteudo, ensure_ascii=False).encode("utf-8")))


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


def coletar(arquivo_cidades: Path, pasta_dados: Path, so_cidade: str | None, com_pncp: bool) -> Path:
    """Roda a coleta e a verificação de todas as cidades do arquivo.

    Args:
        arquivo_cidades: YAML com as cidades.
        pasta_dados: Pasta onde ficam as execuções e o painel.
        so_cidade: Se informado, roda só a cidade com esse nome.
        com_pncp: Se ``False``, pula o cruzamento com o PNCP.

    Returns:
        A pasta da execução.
    """
    cidades = yaml.safe_load(arquivo_cidades.read_text(encoding="utf-8"))["cidades"]
    if so_cidade:
        cidades = [c for c in cidades if c["nome"] == so_cidade]
    agora = datetime.now(FUSO)
    execucao = agora.strftime("%Y%m%dT%H%M%S")
    pasta_execucao = pasta_dados / "execucoes" / execucao
    anterior = _execucao_anterior(pasta_dados, execucao)
    fim = agora.date()
    inicio = fim - timedelta(days=JANELA_PNCP_DIAS)

    resultados: list[dict[str, Any]] = []
    pasta_execucao.mkdir(parents=True, exist_ok=True)
    with (pasta_execucao / "editais.jsonl").open("w", encoding="utf-8") as saida_editais:
        for cidade in cidades:
            nome = cidade["nome"]
            print(f"[{datetime.now(FUSO):%H:%M:%S}] {nome}", flush=True)
            coleta = coletar_cidade(cidade["host"], pasta_execucao / _slug(nome))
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
            if com_pncp and cidade.get("cnpj"):
                arquivo_pncp = pasta_execucao / _slug(nome) / ARQUIVO_PNCP
                _baixar_pncp(str(cidade["cnpj"]), inicio, fim, arquivo_pncp)
                registro["pncp"] = _cruzamento(resultado.editais, arquivo_pncp)
            resultados.append(registro)
            for edital in resultado.editais:
                saida_editais.write(
                    json.dumps({"cidade": nome, **asdict(edital)}, ensure_ascii=False) + "\n"
                )
            print(
                f"    {resultado.veredito.value}: total {resultado.total_informado}, "
                f"extraídos {resultado.qtde_extraida}, achados {len(resultado.achados)}",
                flush=True,
            )
            _imprimir_pncp(registro["pncp"], com_pncp)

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
    (pasta_dados / "painel.html").write_text(painel, encoding="utf-8")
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
    (pasta_dados / "painel.html").write_text(painel, encoding="utf-8")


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
    p_reverificar = sub.add_parser("reverificar", help="aplica as regras atuais a uma execução gravada")
    p_reverificar.add_argument("execucao", type=Path)
    p_reverificar.add_argument("dados", type=Path)
    p_pncp = sub.add_parser("pncp", help="baixa o PNCP de uma execução gravada")
    p_pncp.add_argument("execucao", type=Path)
    p_pncp.add_argument("cidades", type=Path)
    p_orgaos = sub.add_parser("orgaos", help="lista os órgãos de um município no PNCP")
    p_orgaos.add_argument("ibge")
    p_orgaos.add_argument("--dias", type=int, default=120)
    args = parser.parse_args()

    if args.comando == "coletar":
        pasta = coletar(args.cidades, args.dados, args.cidade, not args.sem_pncp)
        print(f"resultado em {pasta}")
    elif args.comando == "reverificar":
        reverificar(args.execucao, args.dados)
    elif args.comando == "pncp":
        baixar_pncp_da_execucao(args.execucao, args.cidades)
    else:
        hoje = date.today()
        for cnpj, razao in sorted(orgaos_do_municipio(args.ibge, hoje - timedelta(days=args.dias), hoje).items()):
            print(cnpj, razao)


if __name__ == "__main__":
    main()

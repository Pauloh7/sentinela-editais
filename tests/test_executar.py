"""Coleta de várias cidades: portais e PNCP em paralelo, servidor compartilhado em fila e saída na ordem do arquivo."""

from __future__ import annotations

import gzip
import json
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from sentinela import coleta as modulo_coleta
from sentinela import executar
from test_coleta import _portal_inocencia

DEMORA = {"lenta": 0.4, "vizinha": 0.4, "media": 0.2, "rapida": 0.0}
"""Segundos que cada portal falso leva por resposta, para que a primeira cidade do arquivo termine por último."""
ENDERECOS = {
    "lenta.sp.gov.br": "10.0.0.1",
    "vizinha.sp.gov.br": "10.0.0.1",
    "media.sp.gov.br": "10.0.0.2",
    "rapida.sp.gov.br": "10.0.0.3",
    "quebrado.sp.gov.br": "10.0.0.4",
}
"""IP falso de cada portal: ``vizinha`` divide o servidor de ``lenta``, como Candeias e Itapuí."""


class Contador:
    """Conta quantas chamadas estão em andamento ao mesmo tempo, no total e por chave."""

    def __init__(self) -> None:
        """Começa sem nenhuma chamada em andamento."""
        self._trava = threading.Lock()
        self._agora: dict[str, int] = {}
        self.maximo: dict[str, int] = {}

    def entrar(self, chave: str) -> None:
        """Registra o início de uma chamada.

        Args:
            chave: Grupo da chamada (ex. o servidor).
        """
        with self._trava:
            for k in (chave, "*"):
                self._agora[k] = self._agora.get(k, 0) + 1
                self.maximo[k] = max(self.maximo.get(k, 0), self._agora[k])

    def sair(self, chave: str) -> None:
        """Registra o fim de uma chamada.

        Args:
            chave: Grupo da chamada.
        """
        with self._trava:
            for k in (chave, "*"):
                self._agora[k] -= 1


def _escrever_cidades(pasta: Path, cidades: list[tuple[str, str, str | None]]) -> Path:
    """Grava um ``cidades.yaml`` de teste.

    Args:
        pasta: Onde gravar.
        cidades: Tuplas (nome, host, cnpj).

    Returns:
        O caminho do arquivo.
    """
    linhas = ["cidades:"]
    for nome, host, cnpj in cidades:
        linhas.append(f'  - {{nome: {nome}, uf: SP, host: "{host}", cnpj: {json.dumps(cnpj)}}}')
    arquivo = pasta / "cidades.yaml"
    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return arquivo


@pytest.fixture
def portais(monkeypatch: pytest.MonkeyPatch) -> Contador:
    """Troca a rede por portais falsos com a página real de Inocência e conta as coletas simultâneas.

    O portal ``quebrado`` levanta uma exceção que não é de rede, como faria um erro de programação. O DNS também é
    falso (``ENDERECOS``).

    Args:
        monkeypatch: Fixture do pytest.

    Returns:
        O contador de coletas em andamento, por IP do servidor.
    """
    contador = Contador()
    real = modulo_coleta.coletar_cidade

    def coletar_falso(host: str, pasta: Path) -> modulo_coleta.Coleta:
        nome = executar._nome_do_host(host)
        servidor = ENDERECOS[nome]
        rotulo = nome.split(".")[0]
        if rotulo == "quebrado":
            raise RuntimeError("defeito simulado")

        def responder(pedido: httpx.Request) -> httpx.Response:
            time.sleep(DEMORA.get(rotulo, 0.0))
            return _portal_inocencia(pedido)

        contador.entrar(servidor)
        try:
            with httpx.Client(transport=httpx.MockTransport(responder), follow_redirects=True) as cliente:
                return real(host, pasta, pausa=0, cliente=cliente)
        finally:
            contador.sair(servidor)

    monkeypatch.setattr(executar, "coletar_cidade", coletar_falso)
    monkeypatch.setattr(executar, "_enderecos", lambda nome: frozenset({ENDERECOS[nome]}))
    return contador


def _ler(pasta_execucao: Path) -> tuple[dict[str, Any], list[str]]:
    """Lê o resultado e a cidade de cada edital gravado.

    Args:
        pasta_execucao: Pasta devolvida por ``coletar``.

    Returns:
        O ``resultado.json`` e a lista de cidades das linhas de ``editais.jsonl``, em ordem.
    """
    resultado = json.loads((pasta_execucao / "resultado.json").read_text(encoding="utf-8"))
    linhas = (pasta_execucao / "editais.jsonl").read_text(encoding="utf-8").splitlines()
    return resultado, [json.loads(linha)["cidade"] for linha in linhas]


def test_portais_em_paralelo_e_saida_na_ordem_do_arquivo(tmp_path: Path, portais: Contador) -> None:
    """A primeira cidade termina por último, mas o resultado e os editais saem na ordem do arquivo."""
    cidades = _escrever_cidades(tmp_path, [
        ("Lenta", "https://lenta.sp.gov.br", None),
        ("Media", "https://media.sp.gov.br", None),
        ("Rapida", "https://rapida.sp.gov.br", None),
    ])
    pasta = executar.coletar(cidades, tmp_path / "data", None, com_pncp=False, simultaneos=3)
    resultado, cidades_editais = _ler(pasta)
    assert [c["cidade"] for c in resultado["cidades"]] == ["Lenta", "Media", "Rapida"]
    assert [c["veredito"] for c in resultado["cidades"]] == ["ok", "ok", "ok"]
    assert cidades_editais == ["Lenta", "Media", "Rapida"]
    assert portais.maximo["*"] == 3


def test_um_portal_por_vez_com_simultaneos_1(tmp_path: Path, portais: Contador) -> None:
    """Com ``simultaneos=1`` a coleta volta a ser uma cidade depois da outra."""
    cidades = _escrever_cidades(tmp_path, [
        ("Lenta", "https://lenta.sp.gov.br", None),
        ("Rapida", "https://rapida.sp.gov.br", None),
    ])
    executar.coletar(cidades, tmp_path / "data", None, com_pncp=False, simultaneos=1)
    assert portais.maximo["*"] == 1


def test_mesmo_servidor_nunca_em_paralelo(tmp_path: Path, portais: Contador) -> None:
    """Duas cidades no mesmo servidor (com e sem ``www.``) são coletadas uma depois da outra."""
    cidades = _escrever_cidades(tmp_path, [
        ("A", "https://lenta.sp.gov.br", None),
        ("B", "https://www.lenta.sp.gov.br", None),
        ("C", "https://rapida.sp.gov.br", None),
    ])
    pasta = executar.coletar(cidades, tmp_path / "data", None, com_pncp=False, simultaneos=4)
    assert portais.maximo["10.0.0.1"] == 1
    assert portais.maximo["*"] == 2
    assert [c["veredito"] for c in _ler(pasta)[0]["cidades"]] == ["ok", "ok", "ok"]


def test_nomes_diferentes_no_mesmo_ip_nunca_em_paralelo(tmp_path: Path, portais: Contador) -> None:
    """Dois portais com domínios diferentes e o mesmo IP são coletados um depois do outro."""
    cidades = _escrever_cidades(tmp_path, [
        ("Lenta", "https://lenta.sp.gov.br", None),
        ("Rapida", "https://rapida.sp.gov.br", None),
        ("Vizinha", "https://www.vizinha.sp.gov.br", None),
    ])
    pasta = executar.coletar(cidades, tmp_path / "data", None, com_pncp=False, simultaneos=4)
    assert portais.maximo["10.0.0.1"] == 1
    assert portais.maximo["*"] == 2
    resultado, cidades_editais = _ler(pasta)
    assert [c["cidade"] for c in resultado["cidades"]] == ["Lenta", "Rapida", "Vizinha"]
    assert cidades_editais == ["Lenta", "Rapida", "Vizinha"]


def test_agrupar_junta_grupos_ligados_por_ip_e_mantem_a_ordem(monkeypatch: pytest.MonkeyPatch) -> None:
    """Um portal que divide IP com dois grupos já formados junta os dois; nome sem DNS fica sozinho."""
    ips = {"a.gov.br": {"1"}, "b.gov.br": {"2"}, "c.gov.br": {"3"}, "d.gov.br": {"1", "2"}, "e.gov.br": set()}
    monkeypatch.setattr(executar, "_enderecos", lambda nome: frozenset(ips[nome]))
    cidades = [{"nome": n.upper(), "host": f"https://{n}.gov.br"} for n in "abcde"]
    grupos = executar._agrupar_por_servidor(cidades)
    assert [[c["nome"] for c in grupo] for grupo in grupos] == [["A", "B", "D"], ["C"], ["E"]]


def test_excecao_numa_cidade_nao_derruba_as_outras(tmp_path: Path, portais: Contador) -> None:
    """Um erro inesperado vira ``erro`` só daquela cidade, com o motivo; as outras saem normalmente."""
    cidades = _escrever_cidades(tmp_path, [
        ("Lenta", "https://lenta.sp.gov.br", None),
        ("Quebrada", "https://quebrado.sp.gov.br", None),
        ("Rapida", "https://rapida.sp.gov.br", None),
    ])
    pasta = executar.coletar(cidades, tmp_path / "data", None, com_pncp=False, simultaneos=3)
    resultado, cidades_editais = _ler(pasta)
    vereditos = {c["cidade"]: c["veredito"] for c in resultado["cidades"]}
    assert vereditos == {"Lenta": "ok", "Quebrada": "erro", "Rapida": "ok"}
    quebrada = resultado["cidades"][1]
    assert [(a["regra"], a["detalhe"]) for a in quebrada["achados"] if a["gravidade"] == "erro"][0] == (
        "coleta", "falha inesperada na coleta: RuntimeError: defeito simulado"
    )
    assert cidades_editais == ["Lenta", "Rapida"]


def _pncp_falso(monkeypatch: pytest.MonkeyPatch) -> tuple[Contador, list[str]]:
    """Troca o download do PNCP por um que conta os órgãos consultados ao mesmo tempo.

    Args:
        monkeypatch: Fixture do pytest.

    Returns:
        O contador e a lista de CNPJs na ordem em que as consultas começaram.
    """
    no_pncp = Contador()
    ordem: list[str] = []

    def baixar_falso(cnpj: str, inicio: object, fim: object, arquivo: Path) -> None:
        no_pncp.entrar("pncp")
        try:
            ordem.append(cnpj)
            time.sleep(0.2)
        finally:
            no_pncp.sair("pncp")

    monkeypatch.setattr(executar, "_baixar_pncp", baixar_falso)
    monkeypatch.setattr(executar, "_cruzamento", lambda editais, arquivo: {"falhas": ["simulada"]})
    monkeypatch.setattr(executar, "_consultas_pncp", lambda arquivo: None)
    return no_pncp, ordem


TRES_COM_CNPJ: list[tuple[str, str, str | None]] = [
    ("Lenta", "https://lenta.sp.gov.br", "1"),
    ("Media", "https://media.sp.gov.br", "2"),
    ("Rapida", "https://rapida.sp.gov.br", "3"),
]


def test_pncp_um_orgao_por_vez(tmp_path: Path, portais: Contador, monkeypatch: pytest.MonkeyPatch) -> None:
    """Com portais em paralelo, o PNCP recebe um órgão por vez, na ordem do arquivo."""
    no_pncp, ordem = _pncp_falso(monkeypatch)
    cidades = _escrever_cidades(tmp_path, TRES_COM_CNPJ)
    executar.coletar(cidades, tmp_path / "data", None, com_pncp=True, simultaneos=3)
    assert no_pncp.maximo["pncp"] == 1
    assert ordem == ["1", "2", "3"]


def test_pncp_comeca_sem_esperar_o_portal(
    tmp_path: Path, portais: Contador, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O PNCP da cidade lenta termina enquanto o portal dela ainda está sendo coletado."""
    no_pncp, ordem = _pncp_falso(monkeypatch)
    em_coleta: list[bool] = []
    baixar = executar._baixar_pncp

    def baixar_e_olhar(cnpj: str, inicio: date, fim: date, arquivo: Path) -> None:
        baixar(cnpj, inicio, fim, arquivo)
        em_coleta.append(portais._agora.get("10.0.0.1", 0) == 1)

    monkeypatch.setattr(executar, "_baixar_pncp", baixar_e_olhar)
    cidades = _escrever_cidades(tmp_path, [("Lenta", "https://lenta.sp.gov.br", "1")])
    executar.coletar(cidades, tmp_path / "data", None, com_pncp=True, simultaneos=1)
    assert ordem == ["1"]
    assert em_coleta == [True]


def test_falha_inesperada_no_pncp_vira_falha_gravada(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Uma exceção que não é de rede no PNCP fica no arquivo como falha, e não como zero registros."""
    def quebrar(*args: object, **kwargs: object) -> None:
        raise ValueError("defeito simulado")

    monkeypatch.setattr(executar, "registros_do_orgao", quebrar)
    arquivo = tmp_path / "pncp.json.gz"
    executar._baixar_pncp("1", date(2026, 12, 1), date(2026, 12, 18), arquivo)
    conteudo = json.loads(gzip.decompress(arquivo.read_bytes()))
    assert conteudo["falhas"] == ["falha inesperada no PNCP: ValueError: defeito simulado"]
    assert conteudo["registros"] == []
    assert executar._cruzamento([], arquivo)["falhas"] == conteudo["falhas"]


def test_segunda_execucao_compara_com_a_primeira(tmp_path: Path, portais: Contador) -> None:
    """A primeira execução cria a base; a segunda vê o edital que sumiu da base como novo e a mudança de situação."""
    cidades = _escrever_cidades(tmp_path, [("Lenta", "https://lenta.sp.gov.br", None)])
    dados = tmp_path / "data"
    primeira = executar.coletar(cidades, dados, None, com_pncp=False, simultaneos=1)
    assert _ler(primeira)[0]["cidades"][0]["novidades"]["motivo"] == "sem coleta aprovada anterior"
    linhas = (dados / "editais" / "lenta.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 1
    base = json.loads(linhas[0])
    alterada = {**base, "situacao": "Suspenso", "id_portal": base["id_portal"]}
    removida = {**base, "id_portal": 999999}
    (dados / "editais" / "lenta.jsonl").write_text(
        json.dumps(alterada, ensure_ascii=False) + "\n" + json.dumps(removida, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    time.sleep(1.1)
    segunda = executar.coletar(cidades, dados, None, com_pncp=False, simultaneos=1)
    novidades = _ler(segunda)[0]["cidades"][0]["novidades"]
    assert novidades["comparada"] and novidades["desde"] == primeira.name
    assert [a["id_portal"] for a in novidades["alterados"]] == [base["id_portal"]]
    assert [m["campo"] for m in novidades["alterados"][0]["mudancas"]] == ["situacao"]
    assert [e["id_portal"] for e in novidades["removidos"]] == [999999]
    assert novidades["novos"] == []
    assert json.loads((dados / "editais_base.json").read_text(encoding="utf-8")) == {"Lenta": segunda.name}

"""Coleta de várias cidades: portais em paralelo, PNCP em fila e saída na ordem do arquivo."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from sentinela import coleta as modulo_coleta
from sentinela import executar
from test_coleta import _portal_inocencia

DEMORA = {"lenta": 0.4, "media": 0.2, "rapida": 0.0}
"""Segundos que cada portal falso leva por resposta, para que a primeira cidade do arquivo termine por último."""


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

    O portal ``quebrado`` levanta uma exceção que não é de rede, como faria um erro de programação.

    Args:
        monkeypatch: Fixture do pytest.

    Returns:
        O contador de coletas em andamento, por servidor.
    """
    contador = Contador()
    real = modulo_coleta.coletar_cidade

    def coletar_falso(host: str, pasta: Path) -> modulo_coleta.Coleta:
        servidor = executar._servidor(host)
        rotulo = servidor.split(".")[0]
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
    assert portais.maximo["lenta.sp.gov.br"] == 1
    assert portais.maximo["*"] == 2
    assert [c["veredito"] for c in _ler(pasta)[0]["cidades"]] == ["ok", "ok", "ok"]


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


def test_pncp_um_orgao_por_vez(tmp_path: Path, portais: Contador, monkeypatch: pytest.MonkeyPatch) -> None:
    """Com portais em paralelo, o PNCP continua recebendo uma consulta de órgão por vez, na ordem do arquivo."""
    no_pncp = Contador()
    ordem: list[str] = []

    def baixar_falso(cnpj: str, inicio: object, fim: object, arquivo: Path) -> None:
        no_pncp.entrar("pncp")
        try:
            ordem.append(cnpj)
            time.sleep(0.1)
        finally:
            no_pncp.sair("pncp")

    monkeypatch.setattr(executar, "_baixar_pncp", baixar_falso)
    monkeypatch.setattr(executar, "_cruzamento", lambda editais, arquivo: {"falhas": ["simulada"]})
    cidades = _escrever_cidades(tmp_path, [
        ("Lenta", "https://lenta.sp.gov.br", "1"),
        ("Media", "https://media.sp.gov.br", "2"),
        ("Rapida", "https://rapida.sp.gov.br", "3"),
    ])
    executar.coletar(cidades, tmp_path / "data", None, com_pncp=True, simultaneos=3)
    assert no_pncp.maximo["pncp"] == 1
    assert ordem == ["1", "2", "3"]

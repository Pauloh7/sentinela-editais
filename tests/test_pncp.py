"""Cruzamento com o PNCP e leitura das respostas da API."""

from __future__ import annotations

import json
import threading
import time
from datetime import date

import httpx
import pytest

from sentinela import pncp
from sentinela.modelos import Edital
from sentinela.pncp import Compra, compras_do_orgao, cruzar

SEM_RITMO = pncp.Ritmo(0)
"""Ritmo sem espera, para os testes com transporte falso."""


def _edital(id_portal: int, licitacao: str, processo: str, modalidade: str = "Pregão Eletrônico") -> Edital:
    """Monta um edital mínimo para o cruzamento.

    Args:
        id_portal: Id do edital no portal.
        licitacao: Valor de ``Nº Licitação``.
        processo: Valor de ``Nº Processo``.
        modalidade: Modalidade.

    Returns:
        O edital.
    """
    campos = {"Nº Licitação": licitacao, "Nº Processo": processo, "Modalidade": modalidade}
    return Edital(id_portal, "t", "d", campos, "Aberto", None, False)


def _compra(numero: tuple[int, int] | None, processo: tuple[int, int] | None, modalidade: str) -> Compra:
    """Monta uma compra do PNCP.

    Args:
        numero: (número, ano) da compra.
        processo: (número, ano) do processo.
        modalidade: Nome da modalidade no PNCP.

    Returns:
        A compra.
    """
    return Compra(f"pncp-{numero}-{processo}", numero, processo, modalidade, "objeto", "2026-12-01")


def test_casa_por_numero_e_processo() -> None:
    """Número e processo iguais casam (Andradina: pregão 83/2026, processo 104/2026)."""
    resultado = cruzar(
        [_edital(1, "83/2026", "104/2026")],
        [_compra((83, 2026), (104, 2026), "Pregão - Eletrônico")],
        ("a", "b"),
    )
    assert resultado.casadas == [("pncp-(83, 2026)-(104, 2026)", 1)]
    assert resultado.ausentes == []


def test_mesmo_numero_em_outra_modalidade_nao_casa() -> None:
    """Dispensa 83/2026 não pode casar com o pregão 83/2026 de outro processo."""
    resultado = cruzar(
        [_edital(1, "83/2026", "104/2026")],
        [_compra((83, 2026), (1679, 2026), "Dispensa")],
        ("a", "b"),
    )
    assert resultado.casadas == []
    assert len(resultado.ausentes) == 1
    assert resultado.ausentes_competitivas == 0


def test_processo_igual_com_numero_diferente_fica_separado() -> None:
    """Processo igual e número diferente não é casamento; fica em ``so_processo`` para conferência."""
    resultado = cruzar(
        [_edital(7, "90/2026", "111/2026")],
        [_compra((89, 2026), (111, 2026), "Pregão - Eletrônico")],
        ("a", "b"),
    )
    assert resultado.casadas == []
    assert resultado.so_processo == [("pncp-(89, 2026)-(111, 2026)", 7)]


def test_pregao_ausente_conta_como_competitivo() -> None:
    """Pregão do PNCP sem edital no portal conta entre as ausências com disputa."""
    resultado = cruzar([], [_compra((89, 2026), (110, 2026), "Pregão - Eletrônico")], ("a", "b"))
    assert resultado.ausentes_competitivas == 1


def test_compras_do_orgao_trata_204_429_e_outro_orgao() -> None:
    """204 é zero, 429 é repetido, e registro de outro CNPJ é recusado e anotado."""
    chamadas: list[int] = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        modalidade = int(pedido.url.params["codigoModalidadeContratacao"])
        chamadas.append(modalidade)
        if modalidade == 6 and chamadas.count(6) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        if modalidade == 6:
            dados = {
                "totalPaginas": 1,
                "data": [
                    {
                        "numeroControlePNCP": "a",
                        "numeroCompra": "83",
                        "anoCompra": 2026,
                        "processo": "104/2026",
                        "modalidadeNome": "Pregão - Eletrônico",
                        "orgaoEntidade": {"cnpj": "1"},
                        "usuarioNome": "Compras.gov.br",
                    },
                    {"numeroControlePNCP": "b", "orgaoEntidade": {"cnpj": "2"}},
                ],
            }
            return httpx.Response(200, content=json.dumps(dados).encode())
        return httpx.Response(204)

    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        compras, falhas = compras_do_orgao("1", date(2026, 12, 1), date(2026, 12, 18), ritmo=SEM_RITMO, cliente=cliente)
    assert [c.numero for c in compras] == [(83, 2026)]
    assert compras[0].processo == (104, 2026)
    assert compras[0].sistema == "Compras.gov.br"
    assert falhas == ["registro de outro órgão: b"]
    assert chamadas.count(6) == 2


def test_compras_do_orgao_registra_status_inesperado() -> None:
    """Status que não é 200, 204 nem passageiro vira falha na primeira tentativa, não lista vazia."""
    chamadas: list[int] = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        chamadas.append(1)
        return httpx.Response(400)

    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        compras, falhas = compras_do_orgao("1", date(2026, 12, 1), date(2026, 12, 18), ritmo=SEM_RITMO, cliente=cliente)
    assert compras == []
    assert len(falhas) == 20
    assert len(chamadas) == 20


@pytest.fixture
def sem_espera(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Troca as esperas do PNCP por um registro, para os testes de repetição não dormirem.

    Args:
        monkeypatch: Fixture do pytest.

    Returns:
        As esperas pedidas, em segundos.
    """
    esperas: list[float] = []
    monkeypatch.setattr("sentinela.pncp.time.sleep", esperas.append)
    return esperas


@pytest.mark.parametrize("falha", [503, 502, httpx.ConnectError("recusada"), httpx.ReadTimeout("lenta")])
def test_5xx_e_queda_de_conexao_sao_repetidos(falha: int | httpx.HTTPError, sem_espera: list[float]) -> None:
    """503 e queda de conexão na primeira tentativa: a segunda dá certo, sem falha, e a medição conta a repetição."""
    chamadas: list[int] = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        modalidade = int(pedido.url.params["codigoModalidadeContratacao"])
        chamadas.append(modalidade)
        if modalidade == 6 and chamadas.count(6) == 1:
            if isinstance(falha, int):
                return httpx.Response(falha)
            raise falha
        return httpx.Response(204)

    medicao = pncp.Medicao()
    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        registros, falhas = pncp.registros_do_orgao(
            "1", date(2026, 12, 1), date(2026, 12, 18), ritmo=SEM_RITMO, cliente=cliente, medicao=medicao
        )
    assert (registros, falhas) == ([], [])
    assert chamadas.count(6) == 2
    motivo = str(falha) if isinstance(falha, int) else type(falha).__name__
    assert medicao.repeticoes == {motivo: 1}
    assert medicao.pedidos == 21
    assert pncp.ESPERA_MINIMA in sem_espera


def test_503_em_todas_as_tentativas_e_falha(sem_espera: list[float]) -> None:
    """Se o 503 não passa, cada modalidade gasta as tentativas e vira falha; nenhuma vira "sem resultado"."""
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as cliente:
        compras, falhas = compras_do_orgao("1", date(2026, 12, 1), date(2026, 12, 18), ritmo=SEM_RITMO, cliente=cliente)
    assert compras == []
    assert falhas == [f"modalidade {m}, página 1: HTTP 503" for m in range(1, 21)]
    assert len(sem_espera) == 20 * (pncp.TENTATIVAS - 1)
    assert max(sem_espera) <= pncp.ESPERA_MAXIMA


def test_queda_de_conexao_em_todas_as_tentativas_e_falha(sem_espera: list[float]) -> None:
    """Conexão que cai em todas as tentativas vira falha da modalidade."""
    def cair(pedido: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("fechada sem resposta")

    with httpx.Client(transport=httpx.MockTransport(cair)) as cliente:
        _, falhas = compras_do_orgao("1", date(2026, 12, 1), date(2026, 12, 18), ritmo=SEM_RITMO, cliente=cliente)
    assert len(falhas) == 20
    assert all("fechada sem resposta" in falha for falha in falhas)


def test_json_ilegivel_e_falha() -> None:
    """Resposta 200 que não é JSON vira falha da modalidade, sem derrubar a consulta do órgão."""
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"<html>"))) as cliente:
        compras, falhas = compras_do_orgao("1", date(2026, 12, 1), date(2026, 12, 18), ritmo=SEM_RITMO, cliente=cliente)
    assert compras == []
    assert len(falhas) == 20
    assert all("JSON ilegível" in falha for falha in falhas)


def _compra_sem_ano(numero: tuple[int, int], processo: str, modalidade: str) -> Compra:
    """Compra do PNCP com processo sem ano.

    Args:
        numero: (número, ano) da compra.
        processo: Processo como texto, sem ano.
        modalidade: Nome da modalidade no PNCP.

    Returns:
        A compra.
    """
    return Compra(f"pncp-{numero}-{processo}", numero, None, modalidade, "objeto", "2026-12-01", processo)


def test_processo_sem_ano_casa_pelo_numero_do_processo() -> None:
    """Januária: pregão 53/2026, processo "185", tem dois editais 53/2026; só um tem o processo 185."""
    compra = _compra_sem_ano((53, 2026), "185", "Pregão - Eletrônico")
    editais = [_edital(3244, "53/2026", "12/2026"), _edital(3308, "53/2026", "185/2026")]
    resultado = cruzar(editais, [compra], ("a", "b"))
    assert resultado.casadas_aproximadas == [(compra.numero_controle, 3308, "processo sem ano")]


def test_numeros_trocados_entre_compra_e_processo() -> None:
    """Januária: PNCP diz pregão 166/2026, processo "43"; o portal tem licitação 43/2026, processo 166/2026."""
    compra = _compra_sem_ano((166, 2026), "43", "Pregão - Eletrônico")
    resultado = cruzar([_edital(3298, "43/2026", "166/2026")], [compra], ("a", "b"))
    assert resultado.casadas_aproximadas == [(compra.numero_controle, 3298, "números trocados")]


def test_processo_repete_o_numero_da_compra() -> None:
    """Alto Alegre: concorrência 5/2026 com processo "5"; o portal tem 5/2026 com processo 37/2026."""
    compra = _compra_sem_ano((5, 2026), "5", "Concorrência - Eletrônica")
    resultado = cruzar([_edital(1006, "5/2026", "37/2026", "Concorrência Eletrônica")], [compra], ("a", "b"))
    assert resultado.casadas_aproximadas == [(compra.numero_controle, 1006, "processo repete o número")]


def test_processo_sem_ano_nao_casa_com_outra_modalidade() -> None:
    """Pregão 5/2026 no portal não serve para a dispensa 5/2026, processo "5", do PNCP."""
    resultado = cruzar(
        [_edital(9, "5/2026", "37/2026", "Pregão Eletrônico")],
        [_compra_sem_ano((5, 2026), "5", "Dispensa")],
        ("a", "b"),
    )
    assert resultado.casadas_aproximadas == []
    assert len(resultado.ausentes) == 1


def test_processo_repetido_com_dois_candidatos_fica_sem_chave() -> None:
    """Dois editais 5/2026 da mesma família e processo que só repete o número: não escolhe."""
    compra = _compra_sem_ano((5, 2026), "5", "Pregão - Eletrônico")
    editais = [_edital(1, "5/2026", "10/2026"), _edital(2, "5/2026", "11/2026", "Pregão Presencial")]
    resultado = cruzar(editais, [compra], ("a", "b"))
    assert resultado.casadas_aproximadas == []
    assert resultado.sem_chave == [compra.numero_controle]


def test_processo_sem_ano_diferente_de_tudo_e_ausente() -> None:
    """Processo "334" sem edital com esse processo nem números trocados: não casa por número só."""
    compra = _compra_sem_ano((215, 2026), "334", "Pregão - Eletrônico")
    resultado = cruzar([_edital(1, "215/2026", "300/2026")], [compra], ("a", "b"))
    assert resultado.casadas_aproximadas == []
    assert len(resultado.ausentes) == 1


def test_ritmo_espaca_pedidos_de_varias_linhas_de_execucao() -> None:
    """Quatro linhas de execução pedindo juntas começam uma a uma, com o intervalo entre elas."""
    ritmo = pncp.Ritmo(0.1)
    inicios: list[float] = []
    trava = threading.Lock()

    def pedir() -> None:
        ritmo.esperar()
        with trava:
            inicios.append(time.monotonic())

    linhas = [threading.Thread(target=pedir) for _ in range(4)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join()
    inicios.sort()
    assert all(b - a >= 0.09 for a, b in zip(inicios, inicios[1:]))

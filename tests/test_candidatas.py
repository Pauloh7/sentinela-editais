"""Teste de prefeituras candidatas e leitura dos raspadores do Querido Diário."""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from sentinela import candidatas
from sentinela.candidatas import (
    Avaliacao,
    Candidata,
    achar_cnpj,
    avaliar,
    cnpj_pelo_pncp,
    cnpjs_do_site,
    ler_candidatas,
    linha_yaml,
    relatorio,
    sem_acento,
    rodar_candidatas,
)
from sentinela.coleta import Coleta
from sentinela.modelos import Achado, Edital, ResultadoCidade, Veredito
from sentinela.pncp import Ritmo

SEM_RITMO = Ritmo(0)
CANDIDATA = Candidata("https://macaubal.sp.gov.br", "3528106", "Macaubal", "SP")


def _script() -> Any:
    """Carrega ``scripts/candidatas_querido_diario.py`` como módulo.

    Returns:
        O módulo.
    """
    caminho = Path(__file__).parent.parent / "scripts" / "candidatas_querido_diario.py"
    especificacao = importlib.util.spec_from_file_location("candidatas_querido_diario", caminho)
    assert especificacao and especificacao.loader
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    return modulo


def test_sem_acento() -> None:
    """Nomes do IBGE e do PNCP ficam comparáveis."""
    assert sem_acento("Município de  Inocência") == "MUNICIPIO DE INOCENCIA"


def test_cnpj_pelo_pncp_escolhe_a_prefeitura() -> None:
    """Câmara, fundos e consórcios publicam com o mesmo código IBGE; só a prefeitura serve."""
    orgaos = {
        "1": "CAMARA MUNICIPAL DE INOCENCIA",
        "2": "MUNICIPIO DE INOCÊNCIA",
        "3": "FUNDO MUNICIPAL DE SAUDE DE INOCENCIA",
    }
    assert cnpj_pelo_pncp(orgaos, "Inocência") == "2"
    assert cnpj_pelo_pncp({"1": "CAMARA MUNICIPAL DE INOCENCIA"}, "Inocência") is None
    assert cnpj_pelo_pncp({"1": "MUNICIPIO DE X", "2": "Municipio de X"}, "X") is None


def test_cnpjs_do_site_so_com_pontuacao() -> None:
    """O rodapé de Macaubal escreve o CNPJ pontuado; o mesmo HTML tem 11111111111111 num script de validação."""
    html = (
        "<script>var invalidos = ['00000000000000', '11111111111111'];</script>"
        "<p>CNPJ: 51.848.943/0001-00</p><p>51.848.943/0001-00</p><p>00.000.000/0000-00</p>"
    )
    assert cnpjs_do_site(html) == ["51848943000100"]


def test_achar_cnpj_pelo_rodape_conferido_no_pncp(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sem órgão no PNCP pelo código IBGE, vale o CNPJ do site cuja razão social o PNCP confirma."""
    monkeypatch.setattr(candidatas, "orgaos_do_municipio", lambda *a, **k: {"9": "CAMARA MUNICIPAL DE MACAUBAL"})

    def responder(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.host == "macaubal.sp.gov.br":
            return httpx.Response(200, text="<p>11.111.111/0001-11</p><p>CNPJ: 51.848.943/0001-00</p>")
        razao = {"51848943000100": "MUNICIPIO DE MACAUBAL", "11111111000111": "OUTRO ORGAO"}
        cnpj = pedido.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"razaoSocial": razao[cnpj]})

    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        cnpj, origem = achar_cnpj(CANDIDATA, cliente, date(2026, 12, 20), SEM_RITMO)
    assert cnpj == "51848943000100"
    assert origem.startswith("rodapé do site")


def test_achar_cnpj_sem_confirmacao_fica_sem(monkeypatch: pytest.MonkeyPatch) -> None:
    """CNPJ do site que o PNCP não conhece ou registra com outro nome não é aceito."""
    monkeypatch.setattr(candidatas, "orgaos_do_municipio", lambda *a, **k: {})

    def responder(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.host == "macaubal.sp.gov.br":
            return httpx.Response(200, text="<p>CNPJ: 51.848.943/0001-00</p>")
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        cnpj, origem = achar_cnpj(CANDIDATA, cliente, date(2026, 12, 20), SEM_RITMO)
    assert cnpj is None
    assert "nem CNPJ do site" in origem


def _resultado(
    veredito: Veredito, achados: list[Achado], postagens: tuple[str, ...] = ("07/12/2026 às 09h00",)
) -> ResultadoCidade:
    """Resultado de verificação com o veredito dado.

    Args:
        veredito: Veredito da cidade.
        achados: Constatações.
        postagens: Campo ``Postagem`` de cada edital, como o portal mostra.

    Returns:
        O resultado.
    """
    editais = [
        Edital(i, f"Edital {i}", "", {"Postagem": p} if p else {}, "Aberto", None, False)
        for i, p in enumerate(postagens, start=1)
    ]
    return ResultadoCidade("Macaubal", CANDIDATA.host, veredito, 924, 924, 19, achados, [], editais)


@pytest.mark.parametrize(
    ("veredito", "achados", "aprovada", "motivo"),
    [
        (Veredito.OK, [Achado(Veredito.OK, "contrato", "nota")], True, ""),
        (Veredito.VAZIO_CONFIRMADO, [], False, "módulo de editais sem nenhum edital"),
        (
            Veredito.SUSPEITO,
            [Achado(Veredito.SUSPEITO, "estrutura", "classe ed_item ausente")],
            False,
            "veredito suspeito: classe ed_item ausente",
        ),
        (
            Veredito.ERRO,
            [Achado(Veredito.OK, "contrato", "nota"), Achado(Veredito.ERRO, "estrutura", "0 áreas de listagem")],
            False,
            "veredito erro: 0 áreas de listagem",
        ),
    ],
)
def test_avaliar_so_aprova_ok(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    veredito: Veredito,
    achados: list[Achado],
    aprovada: bool,
    motivo: str,
) -> None:
    """Só veredito ok aprova; o CNPJ só é procurado para quem foi aprovada."""
    procurados: list[str] = []
    monkeypatch.setattr(candidatas, "coletar_cidade", lambda host, pasta: Coleta())
    monkeypatch.setattr(candidatas, "verificar_cidade", lambda *a, **k: _resultado(veredito, achados))

    def achar(candidata: Candidata, *_: object) -> tuple[str, str]:
        procurados.append(candidata.ibge)
        return "51848943000100", "PNCP"

    monkeypatch.setattr(candidatas, "achar_cnpj", achar)
    avaliacao = avaliar(CANDIDATA, tmp_path, date(2026, 12, 20))
    assert (avaliacao.aprovada, avaliacao.motivo) == (aprovada, motivo)
    assert avaliacao.veredito == veredito.value
    assert procurados == (["3528106"] if aprovada else [])
    assert avaliacao.cnpj == ("51848943000100" if aprovada else None)


@pytest.mark.parametrize(
    ("postagens", "motivo"),
    [
        (("31/05/2019 às 13h00", "29/05/2019"), "módulo parado: último edital postado em 31/05/2019"),
        (("", "sem data"), "nenhum edital com data de postagem legível"),
    ],
)
def test_modulo_parado_nao_aprova(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, postagens: tuple[str, ...], motivo: str
) -> None:
    """Veredito ok sem edital postado no último ano: em 20/12/2026 Campo Belo estava assim, desde 31/05/2019."""
    monkeypatch.setattr(candidatas, "coletar_cidade", lambda host, pasta: Coleta())
    monkeypatch.setattr(candidatas, "verificar_cidade", lambda *a, **k: _resultado(Veredito.OK, [], postagens))
    monkeypatch.setattr(candidatas, "achar_cnpj", lambda *a: pytest.fail("CNPJ procurado para módulo parado"))
    avaliacao = avaliar(CANDIDATA, tmp_path, date(2026, 12, 20))
    assert (avaliacao.aprovada, avaliacao.motivo) == (False, motivo)


def test_postagem_no_limite_do_prazo_ainda_aprova(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Edital postado há exatamente 365 dias ainda conta como módulo em uso; um dia a mais, não."""
    monkeypatch.setattr(candidatas, "coletar_cidade", lambda host, pasta: Coleta())
    monkeypatch.setattr(candidatas, "achar_cnpj", lambda *a: ("1", "PNCP"))
    monkeypatch.setattr(candidatas, "verificar_cidade", lambda *a, **k: _resultado(Veredito.OK, [], ("20/12/2025",)))
    assert avaliar(CANDIDATA, tmp_path, date(2026, 12, 20)).aprovada
    assert not avaliar(CANDIDATA, tmp_path, date(2026, 12, 21)).aprovada


def test_linha_yaml_no_formato_de_cidades() -> None:
    """A linha impressa é YAML válido, com os campos de ``cidades.yaml``; sem CNPJ vira ``null``."""
    avaliacao = Avaliacao("Alto Alegre", "SP", "https://www.altoalegre.sp.gov.br", "3501103", aprovada=True)
    assert yaml.safe_load(linha_yaml(avaliacao)) == [
        {"nome": "Alto Alegre", "uf": "SP", "host": "https://www.altoalegre.sp.gov.br", "ibge": "3501103", "cnpj": None}
    ]


def test_ler_candidatas(tmp_path: Path) -> None:
    """O host fica só com esquema e domínio; candidata sem código IBGE válido é erro."""
    arquivo = tmp_path / "c.yaml"
    arquivo.write_text("candidatas:\n- {host: 'https://www.x.sp.gov.br/portal/diario-oficial', ibge: '3500105'}\n")
    assert ler_candidatas(arquivo) == [Candidata("https://www.x.sp.gov.br", "3500105")]
    arquivo.write_text("candidatas:\n- {host: 'https://www.x.sp.gov.br', ibge: '35001'}\n")
    with pytest.raises(ValueError):
        ler_candidatas(arquivo)


def test_testar_pula_as_cidades_que_ja_estao(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Candidata com o mesmo domínio (com ou sem www) ou o mesmo código IBGE de uma cidade atual não é testada."""
    cidades = tmp_path / "cidades.yaml"
    cidades.write_text(
        "cidades:\n- {nome: A, uf: SP, host: 'https://www.a.sp.gov.br', ibge: '3500001', cnpj: null}\n",
        encoding="utf-8",
    )
    arquivo = tmp_path / "candidatas.yaml"
    arquivo.write_text(
        "candidatas:\n"
        "- {host: 'https://a.sp.gov.br', ibge: '3500009'}\n"
        "- {host: 'https://www.outro.sp.gov.br', ibge: '3500001'}\n"
        "- {host: 'https://www.b.sp.gov.br', ibge: '3500002'}\n"
        "- {host: 'https://www.c.sp.gov.br', ibge: '3500003'}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(candidatas, "municipio_do_ibge", lambda ibge, cliente: (f"Cidade {ibge[-1]}", "SP"))
    monkeypatch.setattr(
        candidatas, "avaliar", lambda c, pasta, hoje: Avaliacao(c.nome, c.uf, c.host, c.ibge, "ok", 3, True)
    )
    avaliacoes = rodar_candidatas(cidades, arquivo, tmp_path / "saida", limite=1)
    assert [a.host for a in avaliacoes] == ["https://www.b.sp.gov.br"]
    assert json.loads((tmp_path / "saida" / "candidatas.json").read_text(encoding="utf-8"))[0]["nome"] == "Cidade 2"


def test_relatorio_separa_aprovadas_e_recusadas() -> None:
    """O relatório traz as linhas das aprovadas e o motivo de cada recusa."""
    texto = relatorio([
        Avaliacao("B", "SP", "https://www.b.sp.gov.br", "3500002", "ok", 10, True, cnpj="1"),
        Avaliacao("C", "SP", "https://www.c.sp.gov.br", "3500003", "erro", None, False, "veredito erro: 404"),
    ])
    assert texto.splitlines()[0] == "1 de 2 candidatas aprovadas"
    assert '  - {nome: B, uf: SP, host: "https://www.b.sp.gov.br", ibge: "3500002", cnpj: "1"}' in texto
    assert "  C/SP https://www.c.sp.gov.br: veredito erro: 404" in texto


def test_script_le_o_raspador_do_querido_diario() -> None:
    """Raspador Instar de Itapuí no Querido Diário (ramo main, lido em 20/12/2026)."""
    conteudo = (
        "class SpItapuiSpider(BaseInstarSpider):\n"
        '    TERRITORY_ID = "3522901"\n'
        '    name = "sp_itapui"\n'
        '    base_url = "https://www.itapui.sp.gov.br/portal/diario-oficial"\n'
    )
    script = _script()
    assert script.candidata(conteudo, "sp/sp_itapui.py") == {
        "host": "https://www.itapui.sp.gov.br", "ibge": "3522901", "origem": "sp/sp_itapui.py"
    }
    assert script.candidata(conteudo + '    base_url = "https://outro"\n', "x.py") is None

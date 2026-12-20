"""Resumo para o GitHub Actions e quando a execução fica vermelha."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sentinela import executar


def _script() -> ModuleType:
    """Carrega ``scripts/conferir_vereditos.py``, que não está num pacote.

    Returns:
        O módulo do script.
    """
    caminho = Path(__file__).resolve().parent.parent / "scripts" / "conferir_vereditos.py"
    especificacao = importlib.util.spec_from_file_location("conferir_vereditos", caminho)
    assert especificacao is not None and especificacao.loader is not None
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    return modulo


def _cidade(nome: str, veredito: str = "ok", falhas_pncp: list[str] | None = None, seguidas: int = 0) -> dict[str, Any]:
    """Uma cidade como gravada no ``resultado.json``.

    Args:
        nome: Nome da cidade.
        veredito: Veredito da coleta.
        falhas_pncp: Falhas do PNCP (vazio = deu certo).
        seguidas: Execuções seguidas com o PNCP falhando.

    Returns:
        O registro da cidade.
    """
    return {
        "cidade": nome, "veredito": veredito, "total_informado": 2, "qtde_extraida": 2, "achados": [],
        "pncp": {"janela": ["2026-10-21", "2026-12-20"], "compras": 0, "casadas": [], "casadas_aproximadas": [],
                 "so_processo": [], "sem_chave": [], "ausentes": [], "ausentes_competitivas": 0,
                 "falhas": falhas_pncp or []},
        "pncp_consultas": {"pedidos": 20, "repeticoes": {"429": 1}, "segundos": 50.4},
        "pncp_falhas_seguidas": seguidas,
        "novidades": {"comparada": True, "desde": "e1", "motivo": None, "novos": [{}], "alterados": [],
                      "atualizados": [], "removidos": []},
    }


def _rodar(tmp_path: Path, cidades: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    """Roda o script num ``resultado.json`` de teste.

    Args:
        tmp_path: Pasta temporária.
        cidades: Cidades do resultado.
        monkeypatch: Fixture do pytest.

    Returns:
        O código de saída e o resumo gravado para o Actions.
    """
    resultado = tmp_path / "resultado.json"
    resultado.write_text(json.dumps({"execucao": "e2", "janela_pncp": "a", "cidades": cidades}), encoding="utf-8")
    resumo = tmp_path / "resumo.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumo))
    with pytest.raises(SystemExit) as saida:
        _script().main(resultado)
    return int(saida.value.code or 0), resumo.read_text(encoding="utf-8")


def test_tudo_certo_sai_0_e_grava_a_tabela(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sem erro, o script sai com 0 e o resumo traz o custo do PNCP e as novidades."""
    codigo, resumo = _rodar(tmp_path, [_cidade("A")], monkeypatch)
    assert codigo == 0
    assert "| A | ok | 2 | 2 | compras: 0 |" in resumo
    assert "20 pedidos em 50 s, repetições: 429: 1" in resumo
    assert "1 novo(s), 0 alterado(s), 0 removido(s) (desde e1)" in resumo


def test_pncp_falhando_vira_erro_so_a_partir_do_limite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """PNCP falhando 2 vezes seguidas é aviso; na 3ª a execução fica vermelha."""
    falha = ["modalidade 1, página 1: HTTP 503"]
    codigo, resumo = _rodar(tmp_path, [_cidade("A", falhas_pncp=falha, seguidas=2)], monkeypatch)
    assert codigo == 0
    assert "(2 execuções seguidas)" in resumo
    codigo, _ = _rodar(tmp_path, [_cidade("A", falhas_pncp=falha, seguidas=3)], monkeypatch)
    assert codigo == 1


def test_veredito_errado_sai_1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cidade com ``erro`` deixa a execução vermelha, como antes."""
    codigo, _ = _rodar(tmp_path, [_cidade("A"), _cidade("B", veredito="erro")], monkeypatch)
    assert codigo == 1


@pytest.mark.parametrize(
    ("falhas", "consultado", "anteriores", "esperado"),
    [([], True, 2, 0), (["x"], True, 2, 3), (["x"], True, 0, 1), ([], False, 2, 2)],
)
def test_falhas_seguidas(falhas: list[str], consultado: bool, anteriores: int, esperado: int) -> None:
    """Falha soma 1, sucesso zera, e execução sem PNCP mantém a contagem."""
    cruzamento = {"falhas": falhas} if consultado else None
    assert executar._falhas_seguidas(cruzamento, consultado, anteriores) == esperado

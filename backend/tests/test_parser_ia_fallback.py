"""Teste de integracao real do ParserIaFallback (Claude Sonnet com visao).

NAO mockar (regra geral de testes de integracao, SPEC secao 15).
Pulado automaticamente se ANTHROPIC_API_KEY nao esta definida.

Cenario: usa o mesmo fixture Betha anual que `test_parser_betha.py`. A suite
betha_v1 esta pulada porque o PDF foi re-salvo pelo Preview do macOS e perdeu
camada de texto — esse e justamente o caminho degradado que o ia_fallback
resolve. A IA recebe a pagina rasterizada em PNG e devolve JSON estruturado.

Valores conhecidos do fixture (EDMAR FIDELIS MAXIMIANO, CPF 008.526.241-23,
ano 2025):

    - BASE IRRF:          8.191,93  (todos os meses + 13º)
    - cod 8000 (INSS):      951,62  (todos os meses)
    - cod 9000 (IRRF):    1.356,78  (Jan a Mai)
                          1.344,05  (Jun a Dez)
    - cod 4 (INSS 13º):     951,62  (coluna 13º)
    - cod 9001 (IRRF 13º):1.344,05  (coluna 13º)
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services.parsers.ia_fallback import ParserIaFallback


FIXTURE = Path(__file__).parent / "fixtures" / "ficha_betha_exemplo.pdf"
CPF_EDMAR = "00852624123"


def _tem_chave() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


skip_sem_chave = pytest.mark.skipif(
    not _tem_chave(),
    reason="ANTHROPIC_API_KEY nao configurada — teste de integracao com Claude pulado",
)


@pytest.fixture(scope="module")
def registros() -> list[dict]:
    """Chama o Claude UMA vez por sessao (cacheado) para economizar API calls."""
    parser = ParserIaFallback()
    return parser.extrair(FIXTURE.read_bytes())


@skip_sem_chave
def test_extrai_cpf_correto(registros: list[dict]) -> None:
    cpfs = {r["cpf"] for r in registros}
    assert CPF_EDMAR in cpfs, f"CPF esperado nao encontrado. Obtidos: {cpfs}"


@skip_sem_chave
def test_extrai_12_competencias(registros: list[dict]) -> None:
    edmar = [r for r in registros if r["cpf"] == CPF_EDMAR]
    competencias = sorted({r["competencia"] for r in edmar})
    assert competencias == [f"2025-{m:02d}" for m in range(1, 13)], (
        f"Competencias obtidas: {competencias}"
    )


@skip_sem_chave
def test_janeiro_valores(registros: list[dict]) -> None:
    jan = _mes(registros, "2025-01")
    assert jan["mensal"]["vlrRendTrib"] == pytest.approx(8191.93, abs=0.02)
    assert jan["mensal"]["vlrPrevOficial"] == pytest.approx(951.62, abs=0.02)
    assert jan["mensal"]["vlrCRMen"] == pytest.approx(1356.78, abs=0.02)


@skip_sem_chave
def test_junho_irrf_muda(registros: list[dict]) -> None:
    jun = _mes(registros, "2025-06")
    assert jun["mensal"]["vlrCRMen"] == pytest.approx(1344.05, abs=0.02)


@skip_sem_chave
def test_segundo_semestre_valores(registros: list[dict]) -> None:
    for mes in range(7, 13):
        r = _mes(registros, f"2025-{mes:02d}")
        assert r["mensal"]["vlrRendTrib"] == pytest.approx(8191.93, abs=0.02)
        assert r["mensal"]["vlrPrevOficial"] == pytest.approx(951.62, abs=0.02)
        assert r["mensal"]["vlrCRMen"] == pytest.approx(1344.05, abs=0.02)


@skip_sem_chave
def test_dezembro_tem_decimo_terceiro(registros: list[dict]) -> None:
    dez = _mes(registros, "2025-12")
    assert dez["decimo_terceiro"] is not None, "13º deveria estar associado a dezembro"
    d13 = dez["decimo_terceiro"]
    assert d13["vlrRendTrib13"] == pytest.approx(8191.93, abs=0.02)
    assert d13["vlrPrevOficial13"] == pytest.approx(951.62, abs=0.02)
    assert d13["vlrCR13Men"] == pytest.approx(1344.05, abs=0.02)


@skip_sem_chave
def test_registros_marcam_parser_ia(registros: list[dict]) -> None:
    for r in registros:
        assert r["parser"] == "ia_fallback"
        assert r["fonte"] == "ficha"


def _mes(registros: list[dict], competencia: str) -> dict:
    for r in registros:
        if r["cpf"] == CPF_EDMAR and r["competencia"] == competencia:
            return r
    raise AssertionError(
        f"Competencia {competencia} nao encontrada para CPF {CPF_EDMAR}. "
        f"Total de registros: {len(registros)}"
    )

"""Testes unitarios dos helpers da Fase 5.

Cobertura:
- iterar_competencias (geracao YYYY-MM inclusiva)
- _enriquecer_registro_ficha (qtd x vlr_deducao em mensal e 13o)
- _validar_competencia (formato)
- _diferenca_em_meses (limite de 12 meses)

NAO testamos o fluxo de execucao completo aqui — isso exige Celery broker e
certificado real. E um teste E2E que rodara na validacao manual da Fase 5.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.routers.execucoes import (
    _diferenca_em_meses,
    _validar_competencia,
)
from app.workers.tasks import (
    _enriquecer_registro_ficha,
    iterar_competencias,
)


# --- iterar_competencias ---------------------------------------------------


def test_iterar_competencias_mesmo_mes() -> None:
    assert iterar_competencias("2025-07", "2025-07") == ["2025-07"]


def test_iterar_competencias_ano_completo() -> None:
    resultado = iterar_competencias("2025-01", "2025-12")
    assert resultado == [f"2025-{m:02d}" for m in range(1, 13)]


def test_iterar_competencias_atravessa_ano() -> None:
    resultado = iterar_competencias("2024-11", "2025-02")
    assert resultado == ["2024-11", "2024-12", "2025-01", "2025-02"]


# --- _enriquecer_registro_ficha -------------------------------------------


def test_enriquecer_sem_dependentes() -> None:
    registro = {
        "mensal": {"vlrRendTrib": 1000.0, "vlrPrevOficial": 100.0, "vlrCRMen": 10.0},
        "decimo_terceiro": None,
    }
    r = _enriquecer_registro_ficha(registro, qtd_dep=0, vlr_ded=189.59)
    assert r["mensal"]["qtdDependentes"] == 0.0
    assert r["mensal"]["vlrDedDependentes"] == 0.0
    assert r["decimo_terceiro"] is None


def test_enriquecer_com_dependentes_mensal_e_13() -> None:
    registro = {
        "mensal": {"vlrRendTrib": 1000.0, "vlrPrevOficial": 100.0, "vlrCRMen": 10.0},
        "decimo_terceiro": {
            "vlrRendTrib13": 1000.0,
            "vlrPrevOficial13": 100.0,
            "vlrCR13Men": 10.0,
        },
    }
    r = _enriquecer_registro_ficha(registro, qtd_dep=2, vlr_ded=189.59)
    assert r["mensal"]["qtdDependentes"] == 2.0
    assert r["mensal"]["vlrDedDependentes"] == pytest.approx(379.18)
    assert r["decimo_terceiro"]["qtdDependentes"] == 2.0
    assert r["decimo_terceiro"]["vlrDedDependentes"] == pytest.approx(379.18)


# --- _validar_competencia --------------------------------------------------


def test_validar_competencia_formato_valido() -> None:
    assert _validar_competencia("2025-07", "campo") == (2025, 7)


@pytest.mark.parametrize("bruto", ["2025", "2025/07", "07-2025", "2025-13", "abcd-12", ""])
def test_validar_competencia_formato_invalido(bruto: str) -> None:
    with pytest.raises(HTTPException) as exc:
        _validar_competencia(bruto, "campo")
    assert exc.value.status_code == 422


# --- _diferenca_em_meses ---------------------------------------------------


@pytest.mark.parametrize(
    "inicio, fim, esperado",
    [
        ((2025, 1), (2025, 1), 0),
        ((2025, 1), (2025, 12), 11),
        ((2025, 1), (2026, 1), 12),
        ((2024, 12), (2025, 1), 1),
    ],
)
def test_diferenca_em_meses(
    inicio: tuple[int, int], fim: tuple[int, int], esperado: int
) -> None:
    assert _diferenca_em_meses(inicio, fim) == esperado

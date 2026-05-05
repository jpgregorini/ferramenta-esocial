"""Testes da funcao confrontar() — SPEC secao 10.

Cobrem os cenarios listados no CLAUDE.md:
- Todos os campos ok
- Cada campo individualmente divergente (parametrize)
- Diferenca minima (R$ 0,01) conta como divergencia
- ausente_xml e ausente_ficha
- Dezembro com 13o: ok e divergente
- 13o presente no eSocial mas sem dados na ficha
"""
from __future__ import annotations

import copy

import pytest

from app.services.confronto import (
    CAMPOS_DECIMO_TERCEIRO,
    CAMPOS_MENSAL,
    confrontar,
)


def _registro_esocial(
    competencia: str = "2025-07",
    com_13: bool = False,
    **overrides_mensal: float,
) -> dict:
    mensal = {
        "vlrRendTrib": 9901.91,
        "vlrPrevOficial": 951.62,
        "vlrCRMen": 1500.46,
        "qtdDependentes": 1.0,
        "vlrDedDependentes": 189.59,
    }
    mensal.update(overrides_mensal)
    registro = {
        "cpf": "92470610168",
        "competencia": competencia,
        "fonte": "esocial",
        "parser": "api_soap",
        "mensal": mensal,
        "decimo_terceiro": None,
    }
    if com_13:
        registro["decimo_terceiro"] = {
            "vlrRendTrib13": 9901.91,
            "vlrPrevOficial13": 951.62,
            "vlrCR13Men": 1500.46,
            "qtdDependentes": 1.0,
            "vlrDedDependentes": 189.59,
        }
    return registro


def _registro_ficha(
    competencia: str = "2025-07",
    com_13: bool = False,
    **overrides_mensal: float,
) -> dict:
    mensal = {
        "vlrRendTrib": 9901.91,
        "vlrPrevOficial": 951.62,
        "vlrCRMen": 1500.46,
        "qtdDependentes": 1.0,
        "vlrDedDependentes": 189.59,
    }
    mensal.update(overrides_mensal)
    registro = {
        "cpf": "92470610168",
        "competencia": competencia,
        "fonte": "ficha",
        "parser": "betha_v1",
        "mensal": mensal,
        "decimo_terceiro": None,
    }
    if com_13:
        registro["decimo_terceiro"] = {
            "vlrRendTrib13": 9901.91,
            "vlrPrevOficial13": 951.62,
            "vlrCR13Men": 1500.46,
            "qtdDependentes": 1.0,
            "vlrDedDependentes": 189.59,
        }
    return registro


def test_todos_campos_ok() -> None:
    r = confrontar(_registro_esocial(), _registro_ficha())
    assert r["status"] == "ok"
    for campo in CAMPOS_MENSAL:
        assert r["mensal"][campo]["delta"] == 0.0
        assert r["mensal"][campo]["status"] == "ok"
    assert r["decimo_terceiro"] is None


@pytest.mark.parametrize(
    "campo, valor_ficha, delta_esperado",
    [
        ("vlrRendTrib", 9000.00, 901.91),
        ("vlrPrevOficial", 900.00, 51.62),
        ("vlrCRMen", 1356.78, 143.68),
        ("qtdDependentes", 0.0, 1.0),
        ("vlrDedDependentes", 0.0, 189.59),
    ],
)
def test_cada_campo_mensal_divergente(
    campo: str, valor_ficha: float, delta_esperado: float
) -> None:
    ficha = _registro_ficha()
    ficha["mensal"][campo] = valor_ficha
    r = confrontar(_registro_esocial(), ficha)
    assert r["status"] == "divergente"
    assert r["mensal"][campo]["status"] == "divergente"
    assert r["mensal"][campo]["delta"] == pytest.approx(delta_esperado)
    # Outros campos continuam ok.
    outros = [c for c in CAMPOS_MENSAL if c != campo]
    for c in outros:
        assert r["mensal"][c]["status"] == "ok"


def test_diferenca_1_centavo_e_divergencia() -> None:
    ficha = _registro_ficha()
    ficha["mensal"]["vlrCRMen"] = 1500.45  # 1 centavo a menos
    r = confrontar(_registro_esocial(), ficha)
    assert r["status"] == "divergente"
    assert r["mensal"]["vlrCRMen"]["delta"] == pytest.approx(0.01)
    assert r["mensal"]["vlrCRMen"]["status"] == "divergente"


def test_ausente_xml() -> None:
    r = confrontar(None, _registro_ficha())
    assert r["status"] == "ausente_xml"
    assert r["mensal"] is None
    assert r["decimo_terceiro"] is None
    assert r["cpf"] == "92470610168"
    assert r["competencia"] == "2025-07"


def test_ausente_ficha() -> None:
    r = confrontar(_registro_esocial(), None)
    assert r["status"] == "ausente_ficha"
    assert r["mensal"] is None
    assert r["decimo_terceiro"] is None
    assert r["cpf"] == "92470610168"


def test_dezembro_com_13_tudo_ok() -> None:
    r = confrontar(
        _registro_esocial(competencia="2025-12", com_13=True),
        _registro_ficha(competencia="2025-12", com_13=True),
    )
    assert r["status"] == "ok"
    assert r["decimo_terceiro"] is not None
    for campo in CAMPOS_DECIMO_TERCEIRO:
        assert r["decimo_terceiro"][campo]["status"] == "ok"
        assert r["decimo_terceiro"][campo]["delta"] == 0.0


def test_13_divergente_mesmo_com_mensal_ok() -> None:
    ficha = _registro_ficha(competencia="2025-12", com_13=True)
    ficha["decimo_terceiro"]["vlrCR13Men"] = 1000.00  # divergente
    r = confrontar(
        _registro_esocial(competencia="2025-12", com_13=True),
        ficha,
    )
    assert r["status"] == "divergente"
    # Mensal permanece ok.
    for campo in CAMPOS_MENSAL:
        assert r["mensal"][campo]["status"] == "ok"
    # 13 tem a divergencia.
    assert r["decimo_terceiro"]["vlrCR13Men"]["status"] == "divergente"
    assert r["decimo_terceiro"]["vlrCR13Men"]["delta"] == pytest.approx(500.46)


def test_esocial_com_13_ficha_sem_13() -> None:
    """Se o eSocial tem 13o e a ficha nao, todos os campos 13 sao divergentes."""
    r = confrontar(
        _registro_esocial(competencia="2025-12", com_13=True),
        _registro_ficha(competencia="2025-12", com_13=False),
    )
    assert r["status"] == "divergente"
    assert r["decimo_terceiro"] is not None
    for campo in CAMPOS_DECIMO_TERCEIRO:
        assert r["decimo_terceiro"][campo]["status"] == "divergente"
        assert r["decimo_terceiro"][campo]["ficha"] == 0.0


def test_esocial_sem_13_nao_confronta_13_ainda_que_ficha_tenha() -> None:
    """Se o eSocial nao tem 13o, ignoramos o bloco de 13o — status permanece ok."""
    r = confrontar(
        _registro_esocial(competencia="2025-12", com_13=False),
        _registro_ficha(competencia="2025-12", com_13=True),
    )
    assert r["status"] == "ok"
    assert r["decimo_terceiro"] is None


def test_registro_esocial_nao_e_mutado() -> None:
    """Garantia de pureza: confrontar nao altera os dicionarios de entrada."""
    esocial = _registro_esocial()
    ficha = _registro_ficha()
    esocial_copia = copy.deepcopy(esocial)
    ficha_copia = copy.deepcopy(ficha)
    confrontar(esocial, ficha)
    assert esocial == esocial_copia
    assert ficha == ficha_copia


def test_multiplas_competencias_independentes() -> None:
    """Duas competencias distintas produzem dois resultados independentes."""
    r_jul = confrontar(
        _registro_esocial(competencia="2025-07"),
        _registro_ficha(competencia="2025-07"),
    )
    ficha_ago = _registro_ficha(competencia="2025-08")
    ficha_ago["mensal"]["vlrCRMen"] = 1000.00
    r_ago = confrontar(
        _registro_esocial(competencia="2025-08"),
        ficha_ago,
    )
    assert r_jul["status"] == "ok"
    assert r_ago["status"] == "divergente"
    assert r_jul["competencia"] == "2025-07"
    assert r_ago["competencia"] == "2025-08"

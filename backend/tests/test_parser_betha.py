"""Teste do ParserBethaV1.

A suite abaixo e estruturada em dois grupos:

1. Testes unitarios do parser de celula `_parse_valor` — sempre rodam.
2. Testes de integracao contra um PDF Betha real — exigem um fixture com camada
   de texto extraivel por pdfplumber. O fixture atual
   (`ficha_betha_exemplo.pdf`) foi re-salvo pelo Preview do macOS e perdeu a
   camada de texto, entao esses testes sao pulados. Ao substituir o fixture por
   um PDF exportado diretamente do Betha, basta apagar a variavel de skip abaixo.
"""
from __future__ import annotations

from pathlib import Path

import pdfplumber
import pytest

from app.services.parsers.betha_v1 import ParserBethaV1, _parse_valor


FIXTURE = Path(__file__).parent / "fixtures" / "ficha_betha_exemplo.pdf"
CPF_EDMAR = "00852624123"


def _fixture_tem_texto() -> bool:
    if not FIXTURE.exists():
        return False
    with pdfplumber.open(FIXTURE) as pdf:
        return any(len(pag.chars) > 0 for pag in pdf.pages)


FIXTURE_TEM_TEXTO = _fixture_tem_texto()
RAZAO_SKIP = (
    "Fixture sem camada de texto (PDF re-salvo pelo Preview). "
    "Trocar por export direto do Betha para reabilitar."
)


# --- testes de unidade do _parse_valor (sempre rodam) ---


@pytest.mark.parametrize(
    "entrada, esperado",
    [
        ("", 0.0),
        (None, 0.0),
        ("0,00", 0.0),
        ("30.00 - 9.901,91", 9901.91),
        ("V - 5.941,15", 5941.15),
        ("14.00 - 951,62", 951.62),
        ("9.901,91", 9901.91),
        ("8.191,93", 8191.93),
        ("-", 0.0),
    ],
)
def test_parse_valor(entrada, esperado) -> None:
    assert _parse_valor(entrada) == pytest.approx(esperado)


# --- testes de integracao (pulados ate o fixture ter camada de texto) ---


@pytest.fixture(scope="module")
def registros() -> list[dict]:
    parser = ParserBethaV1()
    return parser.extrair(FIXTURE.read_bytes())


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_identifica_layout_betha() -> None:
    parser = ParserBethaV1()
    with pdfplumber.open(FIXTURE) as pdf:
        texto = "\n".join(p.extract_text() or "" for p in pdf.pages)
    assert parser.identificar(texto, {}) is True


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_extrai_12_competencias_para_o_servidor(registros: list[dict]) -> None:
    edmar = [r for r in registros if r["cpf"] == CPF_EDMAR]
    assert len(edmar) == 12
    competencias = sorted(r["competencia"] for r in edmar)
    assert competencias == [f"2025-{m:02d}" for m in range(1, 13)]


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_janeiro_tem_valores_conhecidos(registros: list[dict]) -> None:
    jan = _mes(registros, "2025-01")
    assert jan["mensal"]["vlrRendTrib"] == pytest.approx(8191.93)
    assert jan["mensal"]["vlrPrevOficial"] == pytest.approx(951.62)
    assert jan["mensal"]["vlrCRMen"] == pytest.approx(1356.78)
    assert jan["decimo_terceiro"] is None


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_maio_ainda_com_irrf_antigo(registros: list[dict]) -> None:
    mai = _mes(registros, "2025-05")
    assert mai["mensal"]["vlrCRMen"] == pytest.approx(1356.78)


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_junho_irrf_muda_para_1344_05(registros: list[dict]) -> None:
    jun = _mes(registros, "2025-06")
    assert jun["mensal"]["vlrRendTrib"] == pytest.approx(8191.93)
    assert jun["mensal"]["vlrPrevOficial"] == pytest.approx(951.62)
    assert jun["mensal"]["vlrCRMen"] == pytest.approx(1344.05)


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_segundo_semestre_irrf_constante(registros: list[dict]) -> None:
    for mes in range(7, 13):
        r = _mes(registros, f"2025-{mes:02d}")
        assert r["mensal"]["vlrRendTrib"] == pytest.approx(8191.93)
        assert r["mensal"]["vlrPrevOficial"] == pytest.approx(951.62)
        assert r["mensal"]["vlrCRMen"] == pytest.approx(1344.05)


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_dezembro_tem_decimo_terceiro(registros: list[dict]) -> None:
    dez = _mes(registros, "2025-12")
    assert dez["decimo_terceiro"] is not None
    d13 = dez["decimo_terceiro"]
    assert d13["vlrRendTrib13"] == pytest.approx(8191.93)
    assert d13["vlrPrevOficial13"] == pytest.approx(951.62)
    assert d13["vlrCR13Men"] == pytest.approx(1344.05)


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_outros_meses_nao_tem_13(registros: list[dict]) -> None:
    for mes in range(1, 12):
        r = _mes(registros, f"2025-{mes:02d}")
        assert r["decimo_terceiro"] is None


@pytest.mark.skipif(not FIXTURE_TEM_TEXTO, reason=RAZAO_SKIP)
def test_todos_registros_marcam_fonte_e_parser(registros: list[dict]) -> None:
    for r in registros:
        assert r["fonte"] == "ficha"
        assert r["parser"] == "betha_v1"


def _mes(registros: list[dict], competencia: str) -> dict:
    for r in registros:
        if r["cpf"] == CPF_EDMAR and r["competencia"] == competencia:
            return r
    raise AssertionError(f"Competencia {competencia} nao encontrada para {CPF_EDMAR}")

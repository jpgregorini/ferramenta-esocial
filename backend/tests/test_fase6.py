"""Testes unitarios dos helpers da Fase 6.

Cobertura:
- CPF: normalizacao + validacao com digitos verificadores
- parse_csv: cabecalho, delimitador ponto-e-virgula, CPFs invalidos
- gerar_xlsx: cabecalho + formato numerico + nome da aba
- Ordenacao das divergencias (ORDEM_CAMPOS do router de relatorios)
"""
from __future__ import annotations

from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.services.cpf import cpf_valido, normalizar_cpf
from app.services.importacao_csv import parse_csv
from app.services.relatorio_xlsx import CABECALHOS, gerar_xlsx


# --- CPF ------------------------------------------------------------------


@pytest.mark.parametrize(
    "bruto, esperado",
    [
        ("008.526.241-23", "00852624123"),
        ("00852624123", "00852624123"),
        ("008 526 241 23", "00852624123"),
        ("", None),
        (None, None),
        ("123", None),
        ("aaaa.bbb.ccc-dd", None),
    ],
)
def test_normalizar_cpf(bruto, esperado) -> None:
    assert normalizar_cpf(bruto) == esperado


@pytest.mark.parametrize(
    "cpf, valido",
    [
        ("11144477735", True),
        ("111.444.777-35", True),
        ("00000000000", False),
        ("11111111111", False),
        ("12345678900", False),
        ("", False),
        (None, False),
    ],
)
def test_cpf_valido(cpf, valido) -> None:
    assert cpf_valido(cpf) is valido


# --- parse_csv ------------------------------------------------------------


def test_parse_csv_sem_cabecalho() -> None:
    csv = "11144477735;Joao;M001\n93541134780;Maria;M002\n".encode("utf-8")
    linhas, invalidos = parse_csv(csv)
    assert invalidos == 0
    assert len(linhas) == 2
    assert linhas[0]["cpf"] == "11144477735"
    assert linhas[0]["nome"] == "Joao"
    assert linhas[0]["matricula"] == "M001"


def test_parse_csv_com_cabecalho() -> None:
    csv = "cpf;nome;matricula\n11144477735;Joao;M001\n".encode("utf-8")
    linhas, _ = parse_csv(csv)
    assert len(linhas) == 1


def test_parse_csv_cpf_formatado_valido() -> None:
    csv = "111.444.777-35;Joao;\n".encode("utf-8")
    linhas, _ = parse_csv(csv)
    assert linhas[0]["cpf"] == "11144477735"
    assert linhas[0]["matricula"] is None


def test_parse_csv_pula_invalidos() -> None:
    csv = (
        "11144477735;Valido;\n"
        "00000000000;Todos iguais invalido;\n"
        "abc;Lixo;\n"
    ).encode("utf-8")
    linhas, invalidos = parse_csv(csv)
    assert len(linhas) == 1
    assert invalidos == 2


def test_parse_csv_ignora_linhas_vazias() -> None:
    csv = "\n11144477735;Joao;\n\n\n".encode("utf-8")
    linhas, invalidos = parse_csv(csv)
    assert len(linhas) == 1
    assert invalidos == 0


# --- gerar_xlsx -----------------------------------------------------------


def _amostra_divergencia(**overrides) -> dict:
    base = {
        "competencia": "2025-07",
        "cpf": "00852624123",
        "nome_servidor": "EDMAR FIDELIS MAXIMIANO",
        "secao": "mensal",
        "campo": "vlrCRMen",
        "campo_label": "IRRF mensal",
        "val_esocial": 1500.46,
        "val_ficha": 1356.78,
        "delta": 143.68,
    }
    base.update(overrides)
    return base


def test_gerar_xlsx_cabecalho_e_formato() -> None:
    divergencias = [_amostra_divergencia()]
    xlsx = gerar_xlsx(divergencias)
    wb = load_workbook(BytesIO(xlsx))
    ws = wb.active
    assert ws.title == "Divergencias"
    cabecalhos = [ws.cell(row=1, column=i + 1).value for i in range(len(CABECALHOS))]
    assert cabecalhos == CABECALHOS
    # CPF formatado, valores numericos nas colunas 7/8/9
    assert ws.cell(row=2, column=2).value == "008.526.241-23"
    assert ws.cell(row=2, column=4).value == "Mensal"
    assert ws.cell(row=2, column=7).value == pytest.approx(1500.46)
    assert ws.cell(row=2, column=9).value == pytest.approx(143.68)
    assert ws.cell(row=2, column=7).number_format == "#,##0.00"


def test_gerar_xlsx_linhas_vazias() -> None:
    xlsx = gerar_xlsx([])
    wb = load_workbook(BytesIO(xlsx))
    ws = wb.active
    assert ws.cell(row=1, column=1).value == "Competencia"
    # Nenhuma linha de dados alem do cabecalho
    assert ws.cell(row=2, column=1).value in (None, "")


def test_gerar_xlsx_secao_decimo_terceiro() -> None:
    xlsx = gerar_xlsx([_amostra_divergencia(secao="decimo_terceiro")])
    wb = load_workbook(BytesIO(xlsx))
    ws = wb.active
    assert ws.cell(row=2, column=4).value == "13o Salario"


def test_gerar_xlsx_valores_none() -> None:
    xlsx = gerar_xlsx([_amostra_divergencia(val_esocial=None, val_ficha=None, delta=None)])
    wb = load_workbook(BytesIO(xlsx))
    ws = wb.active
    # Strings vazias sao persistidas como None quando o arquivo e lido de volta.
    for coluna in (7, 8, 9):
        assert ws.cell(row=2, column=coluna).value in (None, "")


# --- ordenacao das divergencias ------------------------------------------


def test_ordem_campos_relatorio_bate_com_campo_labels() -> None:
    from app.routers.relatorios import ORDEM_CAMPOS
    from app.services.confronto import CAMPO_LABELS

    assert ORDEM_CAMPOS == list(CAMPO_LABELS.keys())

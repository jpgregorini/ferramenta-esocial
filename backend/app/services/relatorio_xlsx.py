"""Geracao do relatorio de divergencias em formato XLSX (openpyxl).

Uma unica aba com colunas:
    Competencia | CPF | Nome | Secao | Campo | Label | eSocial | Ficha | Delta

Ordenacao: Competencia ASC, CPF ASC, ordem de CAMPO_LABELS.
"""
from __future__ import annotations

from io import BytesIO
from typing import Any, Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


CABECALHOS = [
    "Competencia",
    "CPF",
    "Nome",
    "Secao",
    "Campo",
    "Descricao do campo",
    "eSocial",
    "Ficha",
    "Delta",
]


def gerar_xlsx(divergencias: Iterable[dict[str, Any]]) -> bytes:
    """Gera um XLSX em bytes a partir de uma sequencia de dicionarios.

    Cada item esperado contem as chaves: competencia, cpf, nome_servidor,
    secao, campo, campo_label, val_esocial, val_ficha, delta.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Divergencias"

    fonte_cab = Font(bold=True, color="FFFFFF")
    fundo_cab = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    for col_idx, titulo in enumerate(CABECALHOS, start=1):
        celula = ws.cell(row=1, column=col_idx, value=titulo)
        celula.font = fonte_cab
        celula.fill = fundo_cab
        celula.alignment = Alignment(horizontal="center")

    for linha_idx, d in enumerate(divergencias, start=2):
        ws.cell(row=linha_idx, column=1, value=d.get("competencia"))
        ws.cell(row=linha_idx, column=2, value=_formatar_cpf(d.get("cpf") or ""))
        ws.cell(row=linha_idx, column=3, value=d.get("nome_servidor") or "")
        ws.cell(row=linha_idx, column=4, value=_secao_legivel(d.get("secao") or ""))
        ws.cell(row=linha_idx, column=5, value=d.get("campo"))
        ws.cell(row=linha_idx, column=6, value=d.get("campo_label"))
        _cel_numero(ws, linha_idx, 7, d.get("val_esocial"))
        _cel_numero(ws, linha_idx, 8, d.get("val_ficha"))
        _cel_numero(ws, linha_idx, 9, d.get("delta"))

    for col_idx, largura in enumerate(
        [13, 16, 40, 14, 20, 34, 14, 14, 14], start=1
    ):
        ws.column_dimensions[_letra(col_idx)].width = largura

    ws.freeze_panes = "A2"

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _cel_numero(ws: Any, linha: int, coluna: int, valor: Any) -> None:
    if valor is None:
        ws.cell(row=linha, column=coluna, value="")
        return
    c = ws.cell(row=linha, column=coluna, value=float(valor))
    c.number_format = "#,##0.00"


def _formatar_cpf(cpf: str) -> str:
    if len(cpf) != 11:
        return cpf
    return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"


def _secao_legivel(secao: str) -> str:
    return {"mensal": "Mensal", "decimo_terceiro": "13o Salario"}.get(secao, secao)


def _letra(indice: int) -> str:
    """Converte indice 1-based em letra de coluna do Excel (A, B, ..., AA)."""
    resultado = ""
    while indice > 0:
        indice, rem = divmod(indice - 1, 26)
        resultado = chr(ord("A") + rem) + resultado
    return resultado

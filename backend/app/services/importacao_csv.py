"""Parser do CSV de servidores.

Formato esperado: `cpf;nome;matricula` (separador ponto-e-virgula). Cabecalho
opcional — se a primeira linha contem a palavra "cpf" (case-insensitive), e
considerada cabecalho e ignorada. Linhas vazias sao ignoradas.
"""
from __future__ import annotations

import csv
from io import StringIO
from typing import Iterable

from app.services.cpf import cpf_valido, normalizar_cpf


class LinhaServidor(dict):
    cpf: str
    nome: str | None
    matricula: str | None


def parse_csv(conteudo: bytes) -> tuple[list[LinhaServidor], int]:
    """Retorna (linhas validas, qtd ignoradas por CPF invalido)."""
    texto = conteudo.decode("utf-8-sig", errors="replace")
    leitor = csv.reader(StringIO(texto), delimiter=";")
    linhas: list[LinhaServidor] = []
    invalidos = 0
    for i, colunas in enumerate(leitor):
        if not colunas:
            continue
        colunas = [c.strip() for c in colunas]
        if i == 0 and _parece_cabecalho(colunas):
            continue
        if not any(colunas):
            continue
        bruto_cpf = colunas[0] if len(colunas) > 0 else ""
        cpf = normalizar_cpf(bruto_cpf)
        if cpf is None or not cpf_valido(cpf):
            invalidos += 1
            continue
        nome = colunas[1] if len(colunas) > 1 and colunas[1] else None
        matricula = colunas[2] if len(colunas) > 2 and colunas[2] else None
        linhas.append(LinhaServidor(cpf=cpf, nome=nome, matricula=matricula))
    return linhas, invalidos


def _parece_cabecalho(colunas: Iterable[str]) -> bool:
    return any(col.lower() in {"cpf", "cpf_servidor"} for col in colunas)

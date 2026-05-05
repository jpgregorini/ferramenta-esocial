"""Deteccao em cascata do parser apropriado para um PDF.

Ordem:
    1. Parsers estruturais (betha_v2, betha_v1 legado)
    2. Se nenhum identificar, retorna None (o chamador deve decidir se aciona ia_fallback).
"""
from __future__ import annotations

import logging
from io import BytesIO

import pdfplumber

from app.services.parsers.base import BaseParser
from app.services.parsers.betha_v1 import ParserBethaV1
from app.services.parsers.betha_v2 import ParserBethaV2


logger = logging.getLogger(__name__)


# Ordem importa: o primeiro que reconhecer ganha.
# betha_v2 vem antes de betha_v1 porque corrige o mapeamento de vlrRendTrib
# (era BASE IRRF, agora BASE PREVIDÊNCIA — validado contra XML real em 2026-05).
# betha_v1 fica como fallback historico apenas.
PARSERS_ESTRUTURAIS: list[BaseParser] = [
    ParserBethaV2(),
    ParserBethaV1(),
]


def detectar_parser(pdf_bytes: bytes) -> BaseParser | None:
    """Le as primeiras paginas do PDF e pergunta a cada parser estrutural se reconhece.

    Retorna a instancia do primeiro parser que reconhecer o PDF. None se nenhum
    reconhecer — nesse caso o chamador decide se aciona o ia_fallback.
    """
    try:
        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            paginas = pdf.pages[:3]
            textos = [p.extract_text() or "" for p in paginas]
            metadados = dict(pdf.metadata or {})
    except Exception as exc:
        logger.warning("Falha abrindo PDF para deteccao: %s", exc)
        return None

    texto = "\n".join(textos)
    for parser in PARSERS_ESTRUTURAIS:
        try:
            if parser.identificar(texto, metadados):
                return parser
        except Exception as exc:
            logger.warning("Parser %s levantou excecao em identificar(): %s", parser.nome, exc)
    return None

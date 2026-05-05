"""Parser IA fallback — Claude Sonnet com visao.

Rasteriza cada pagina em PNG (via PyMuPDF), envia para o modelo Claude Sonnet
junto do prompt estruturado (secao 9 do SPEC) e devolve os RegistroServidor.

Observacao:
    O SPEC prescreve o uso da Batch API para economia de 50%. Para manter a
    arquitetura simples e sincrona durante o MVP, este modulo usa a Messages
    API (sincrona). A migracao para Batch API e trivial quando precisarmos:
    basta trocar client.messages.create() por client.messages.batches.create().
"""
from __future__ import annotations

import base64
import json
import logging
import re
from io import BytesIO
from typing import Any

import fitz  # PyMuPDF
from anthropic import Anthropic

from app.config import configuracoes
from app.services.parsers.base import BaseParser, RegistroServidor


logger = logging.getLogger(__name__)


PROMPT = """\
Voce esta analisando uma ficha financeira de servidor publico municipal brasileiro (sistema Betha).

- CPF do servidor: 11 digitos, apenas numeros, sem pontos/hifens.
- Ano: ver cabecalho "ANO DE YYYY".

As celulas numericas da tabela vem no formato "QUANTIDADE - VALOR", por exemplo:
    "30.00 - 9.901,91"   -> quantidade 30.00, valor 9901.91
    "14.00 - 951,62"     -> quantidade 14.00, valor 951.62
    "V - 5.941,15"       -> quantidade variavel, valor 5941.15
    ""                   -> zero
Extraia sempre o VALOR monetario (parte depois do " - "), nunca a quantidade.
Valores usam formato brasileiro: "9.901,91" significa 9901.91 (ponto = separador
de milhar, virgula = separador decimal).

Para cada mes presente (Janeiro a Dezembro), extraia:
  - vlrRendTrib:    valor da linha "BASE IRRF" do mes
  - vlrPrevOficial: valor da linha do codigo 8000 (I.N.S.S.) do mes
  - vlrCRMen:       valor da linha do codigo 9000 (I.R.R.F.) do mes

Se houver coluna separada "13 Salario" (apos Dezembro):
  - vlrRendTrib13:    valor da linha "BASE IRRF" na coluna 13
  - vlrPrevOficial13: valor da linha do codigo 4 (INSS 13 SALARIO) na coluna 13
  - vlrCR13Men:       valor da linha do codigo 9001 (IRRF 13 SALARIO) na coluna 13
  Esses tres campos ficam associados a competencia de Dezembro (YYYY-12).

Retorne SOMENTE JSON valido, sem markdown, sem texto antes ou depois:
{
  "cpf": "...",
  "ano": "YYYY",
  "competencias": [
    {
      "competencia": "YYYY-MM",
      "vlrRendTrib": 0.00,
      "vlrPrevOficial": 0.00,
      "vlrCRMen": 0.00,
      "vlrRendTrib13": null,
      "vlrPrevOficial13": null,
      "vlrCR13Men": null
    }
  ]
}
"""


class ParserIaFallback(BaseParser):
    nome = "ia_fallback"

    def identificar(self, texto_pdf: str, metadados: dict[str, Any]) -> bool:
        # Ultimo recurso — sempre "identifica" quando invocado explicitamente.
        return True

    def extrair(self, pdf_bytes: bytes) -> list[RegistroServidor]:
        client = Anthropic(api_key=configuracoes.anthropic_api_key)
        registros: list[RegistroServidor] = []
        imagens = _rasterizar_paginas(pdf_bytes, dpi=200)
        for numero, imagem_b64 in imagens:
            try:
                dados = _chamar_claude(client, imagem_b64)
                registros.extend(_converter(dados))
            except Exception as exc:
                logger.warning("IA fallback falhou na pagina %d: %s", numero, exc)
        return registros


def _rasterizar_paginas(pdf_bytes: bytes, dpi: int = 200) -> list[tuple[int, str]]:
    saida: list[tuple[int, str]] = []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        matriz = fitz.Matrix(dpi / 72, dpi / 72)
        for i, pagina in enumerate(doc, start=1):
            pix = pagina.get_pixmap(matrix=matriz)
            png_bytes = pix.tobytes("png")
            saida.append((i, base64.standard_b64encode(png_bytes).decode("ascii")))
    finally:
        doc.close()
    return saida


def _chamar_claude(client: Anthropic, imagem_b64: str) -> dict[str, Any]:
    mensagem = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": imagem_b64,
                        },
                    },
                    {"type": "text", "text": PROMPT},
                ],
            }
        ],
    )
    texto = "".join(
        bloco.text for bloco in mensagem.content if getattr(bloco, "type", "") == "text"
    )
    return _extrair_json(texto)


def _extrair_json(texto: str) -> dict[str, Any]:
    texto = texto.strip()
    # Remover fences caso o modelo tenha incluido mesmo instruido a nao fazer.
    texto = re.sub(r"^```(?:json)?\s*", "", texto)
    texto = re.sub(r"\s*```$", "", texto)
    return json.loads(texto)


def _converter(dados: dict[str, Any]) -> list[RegistroServidor]:
    cpf = re.sub(r"\D", "", str(dados.get("cpf", "")))
    registros: list[RegistroServidor] = []
    for item in dados.get("competencias", []):
        competencia = str(item.get("competencia", ""))
        mensal = {
            "vlrRendTrib": float(item.get("vlrRendTrib") or 0.0),
            "vlrPrevOficial": float(item.get("vlrPrevOficial") or 0.0),
            "vlrCRMen": float(item.get("vlrCRMen") or 0.0),
        }
        decimo = None
        r13 = item.get("vlrRendTrib13")
        if r13 is not None and float(r13) > 0:
            decimo = {
                "vlrRendTrib13": float(r13),
                "vlrPrevOficial13": float(item.get("vlrPrevOficial13") or 0.0),
                "vlrCR13Men": float(item.get("vlrCR13Men") or 0.0),
            }
        registros.append(
            {
                "cpf": cpf,
                "competencia": competencia,
                "fonte": "ficha",
                "parser": "ia_fallback",
                "mensal": mensal,
                "decimo_terceiro": decimo,
            }
        )
    return registros

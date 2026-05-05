"""Persistencia do PDF de upload em disco local.

Diretorio: /app/data/uploads/{upload_id}.pdf (via volume compartilhado entre
backend e worker no docker-compose). Simples, adequado para MVP.

Migrar para S3/MinIO e trivial: trocar `salvar_pdf`/`ler_pdf` por chamadas
ao client de objeto e ajustar o caminho no worker.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path


DIRETORIO_UPLOADS = Path(os.getenv("UPLOADS_DIR", "/app/data/uploads"))


def _garantir_diretorio() -> None:
    DIRETORIO_UPLOADS.mkdir(parents=True, exist_ok=True)


def caminho_pdf(upload_id: uuid.UUID) -> Path:
    return DIRETORIO_UPLOADS / f"{upload_id}.pdf"


def salvar_pdf(upload_id: uuid.UUID, conteudo: bytes) -> None:
    _garantir_diretorio()
    caminho_pdf(upload_id).write_bytes(conteudo)


def ler_pdf(upload_id: uuid.UUID) -> bytes:
    return caminho_pdf(upload_id).read_bytes()


def existe_pdf(upload_id: uuid.UUID) -> bool:
    return caminho_pdf(upload_id).exists()

"""Persistencia do arquivo HAR (molde do scraper web) em disco local.

Diretorio: /app/data/hars/{tenant_id}/{certificado_id}.har via volume
compartilhado entre backend e worker.

O HAR e um snapshot tecnico de uma consulta manual ao eSocial, usado pelo
scraper para descobrir URL do POST, nomes de campo do form e tokens hidden.
Costuma ter alguns MB e raramente muda — vale a pena ficar em arquivo, nao
no banco.

Nao loggar conteudo do HAR: pode conter cookies/CPF/CNPJ.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path


DIRETORIO_HARS = Path(os.getenv("HARS_DIR", "/app/data/hars"))


def _diretorio_tenant(tenant_id: uuid.UUID) -> Path:
    return DIRETORIO_HARS / str(tenant_id)


def caminho_har(tenant_id: uuid.UUID, certificado_id: uuid.UUID) -> Path:
    return _diretorio_tenant(tenant_id) / f"{certificado_id}.har"


def salvar_har(tenant_id: uuid.UUID, certificado_id: uuid.UUID, conteudo: bytes) -> Path:
    destino = caminho_har(tenant_id, certificado_id)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(conteudo)
    return destino


def ler_har(caminho: str | Path) -> bytes:
    return Path(caminho).read_bytes()


def existe_har(caminho: str | Path) -> bool:
    return Path(caminho).exists()

"""Rotas de upload: recebe a ficha financeira PDF e detecta o parser."""
from __future__ import annotations

import logging
import os

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.deps import get_db, get_prefeitura_atual
from app.models import Prefeitura, Upload
from app.schemas import UploadOut
from app.services import uploads_storage
from app.services.parsers.detector import detectar_parser


logger = logging.getLogger(__name__)

# Limite de 50 MB para arquivos enviados
TAMANHO_MAXIMO_BYTES = 50 * 1024 * 1024

router = APIRouter(prefix="/api/uploads", tags=["uploads"])


@router.post("", response_model=UploadOut, status_code=status.HTTP_201_CREATED)
async def criar_upload(
    arquivo: UploadFile = File(...),
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Upload:
    """Recebe o PDF da ficha financeira, detecta o parser e registra o upload.

    A extracao de RegistroServidor em si sera feita na Fase 5 (worker Celery).
    Esta rota apenas grava o metadata e identifica o parser.
    """
    # Validar tamanho antes de ler o conteudo completo
    tamanho = arquivo.size or 0
    if tamanho > TAMANHO_MAXIMO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Arquivo excede 50 MB",
        )

    # Ler apenas os primeiros bytes para validar magic bytes do PDF
    cabecalho = await arquivo.read(8)
    await arquivo.seek(0)

    if not cabecalho:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Arquivo vazio",
        )

    if not cabecalho.startswith(b"%PDF"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Apenas arquivos PDF sao aceitos",
        )

    # Sanitizar nome do arquivo para prevenir path traversal
    nome_seguro = os.path.basename(arquivo.filename or "upload.pdf")
    if not nome_seguro.lower().endswith(".pdf"):
        nome_seguro += ".pdf"

    conteudo = await arquivo.read()
    if not conteudo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Arquivo vazio",
        )

    parser = detectar_parser(conteudo)
    parser_nome = parser.nome if parser else None

    upload = Upload(
        tenant_id=prefeitura.tenant_id,
        prefeitura_id=prefeitura.id,
        nome_arquivo=nome_seguro,
        tamanho_bytes=len(conteudo),
        parser_detectado=parser_nome,
        status="pendente",
    )
    db.add(upload)
    db.commit()
    db.refresh(upload)

    uploads_storage.salvar_pdf(upload.id, conteudo)

    logger.info(
        "Upload recebido prefeitura=%s nome=%s tamanho=%d parser=%s",
        prefeitura.id, upload.nome_arquivo, upload.tamanho_bytes, parser_nome,
    )
    return upload

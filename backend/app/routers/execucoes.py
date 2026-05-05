"""Rotas de execucao — cria, lista, consulta progresso e cancela.

Regras de negocio:
- Periodo maximo: 12 meses.
- competencia_fim >= competencia_inicio.

Nota historica: a regra "dias 1-7 bloqueados" valia para a API SOAP oficial
do governo, descontinuada (ver SPEC.md secao 5). O scraper web atual usa o
portal do Totalizador IRRF que esta disponivel todos os dias.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.deps import get_db, get_prefeitura_atual
from app.models import Certificado, Execucao, Prefeitura, Servidor, Upload
from app.schemas import ExecucaoCreate, ExecucaoOut, ProgressoOut
from app.services.certificado import criptografar_str
from app.services.esocial.scraper_web import validar_cookie_esocial


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api/execucoes", tags=["execucoes"])


def _validar_competencia(texto: str, campo: str) -> tuple[int, int]:
    try:
        ano_s, mes_s = texto.split("-")
        ano, mes = int(ano_s), int(mes_s)
        if not (1 <= mes <= 12):
            raise ValueError
        if ano < 2000 or ano > 2100:
            raise ValueError
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{campo} deve estar no formato YYYY-MM",
        )
    return ano, mes


def _diferenca_em_meses(inicio: tuple[int, int], fim: tuple[int, int]) -> int:
    return (fim[0] - inicio[0]) * 12 + (fim[1] - inicio[1])


@router.post("", response_model=ExecucaoOut, status_code=status.HTTP_201_CREATED)
def criar_execucao(
    payload: ExecucaoCreate,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Execucao:
    ini = _validar_competencia(payload.competencia_inicio, "competencia_inicio")
    fim = _validar_competencia(payload.competencia_fim, "competencia_fim")
    if ini > fim:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="competencia_fim deve ser maior ou igual a competencia_inicio",
        )
    meses = _diferenca_em_meses(ini, fim) + 1
    if meses > 12:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Periodo maximo e 12 meses (recebido: {meses})",
        )

    if not payload.servidores_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Selecione ao menos um servidor",
        )

    servidores = (
        db.query(Servidor)
        .filter(
            Servidor.id.in_(payload.servidores_ids),
            Servidor.prefeitura_id == prefeitura.id,
            Servidor.ativo.is_(True),
        )
        .all()
    )
    if len(servidores) != len(payload.servidores_ids):
        ids_encontrados = {s.id for s in servidores}
        ids_invalidos = set(payload.servidores_ids) - ids_encontrados
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Um ou mais servidores nao pertencem a esta prefeitura ou estao inativos: "
                f"{sorted(str(i) for i in ids_invalidos)}"
            ),
        )

    cert = (
        db.query(Certificado)
        .filter(Certificado.prefeitura_id == prefeitura.id)
        .first()
    )
    if cert is None:
        # Fallback: tenta pelo tenant_id para compatibilidade com registros antigos
        cert = (
            db.query(Certificado)
            .filter(Certificado.tenant_id == prefeitura.tenant_id)
            .first()
        )
    if cert is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Certificado digital nao cadastrado. Configure antes de iniciar uma execucao.",
        )
    if not cert.har_storage_path or cert.har_template_index is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "HAR do scraper nao cadastrado. Suba o arquivo HAR em "
                "Configuracoes antes de iniciar uma execucao."
            ),
        )

    try:
        cookie_limpo = validar_cookie_esocial(payload.cookie or "")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        )

    upload_id = None
    if payload.apenas_baixar_xmls:
        # Modo so-download: ficha financeira nao e usada nesta execucao.
        upload_id = None
    else:
        if payload.upload_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "upload_id e obrigatorio para confronto. "
                    "Para apenas baixar os XMLs, marque apenas_baixar_xmls=true."
                ),
            )
        upload = (
            db.query(Upload)
            .filter(
                Upload.id == payload.upload_id,
                Upload.prefeitura_id == prefeitura.id,
            )
            .first()
        )
        if upload is None:
            # Fallback: tenta pelo tenant_id para compatibilidade
            upload = (
                db.query(Upload)
                .filter(
                    Upload.id == payload.upload_id,
                    Upload.tenant_id == prefeitura.tenant_id,
                )
                .first()
            )
        if upload is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="upload_id inexistente ou de outra prefeitura",
            )
        upload_id = upload.id

    execucao = Execucao(
        tenant_id=prefeitura.tenant_id,
        prefeitura_id=prefeitura.id,
        cnpj_prefeitura=prefeitura.cnpj,
        periodo_inicio=date(ini[0], ini[1], 1),
        periodo_fim=date(fim[0], fim[1], 1),
        upload_id=upload_id,
        status="pendente",
        progresso={
            "fase": "pendente",
            "mensagem": "Aguardando worker",
            "servidores_ids": [str(x) for x in payload.servidores_ids],
        },
        cookie_criptografado=criptografar_str(cookie_limpo),
        apenas_baixar_xmls=payload.apenas_baixar_xmls,
    )
    db.add(execucao)
    db.commit()
    db.refresh(execucao)

    # Import tardio: evita carregar o Celery em tempo de import do router
    # (facilita testes que importam a API sem broker disponivel).
    from app.workers.tasks import executar_conferencia

    executar_conferencia.delay(str(execucao.id))
    logger.info(
        "Execucao %s criada prefeitura=%s periodo=%s..%s servidores=%d upload=%s",
        execucao.id, prefeitura.id,
        payload.competencia_inicio, payload.competencia_fim,
        len(payload.servidores_ids), upload_id,
    )
    return execucao


@router.get("", response_model=list[ExecucaoOut])
def listar_execucoes(
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> list[Execucao]:
    return (
        db.query(Execucao)
        .filter(Execucao.prefeitura_id == prefeitura.id)
        .order_by(Execucao.criado_em.desc())
        .limit(100)
        .all()
    )


@router.get("/{execucao_id}", response_model=ExecucaoOut)
def detalhar_execucao(
    execucao_id: uuid.UUID,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Execucao:
    execucao = (
        db.query(Execucao)
        .filter(Execucao.id == execucao_id, Execucao.prefeitura_id == prefeitura.id)
        .first()
    )
    if execucao is None:
        raise HTTPException(status_code=404, detail="Execucao nao encontrada")
    return execucao


@router.get("/{execucao_id}/progresso", response_model=ProgressoOut)
def progresso_execucao(
    execucao_id: uuid.UUID,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> ProgressoOut:
    execucao = (
        db.query(Execucao)
        .filter(Execucao.id == execucao_id, Execucao.prefeitura_id == prefeitura.id)
        .first()
    )
    if execucao is None:
        raise HTTPException(status_code=404, detail="Execucao nao encontrada")
    return ProgressoOut(
        id=execucao.id,
        status=execucao.status,
        progresso=execucao.progresso or {},
    )


@router.post("/{execucao_id}/cancelar", response_model=ExecucaoOut)
def cancelar_execucao(
    execucao_id: uuid.UUID,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Execucao:
    execucao = (
        db.query(Execucao)
        .filter(Execucao.id == execucao_id, Execucao.prefeitura_id == prefeitura.id)
        .first()
    )
    if execucao is None:
        raise HTTPException(status_code=404, detail="Execucao nao encontrada")
    if execucao.status in {"concluido", "erro", "erro_parcial", "cancelado"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Execucao ja finalizada (status={execucao.status})",
        )
    execucao.status = "cancelado"
    execucao.concluido_em = datetime.utcnow()
    db.add(execucao)
    db.commit()
    db.refresh(execucao)
    return execucao

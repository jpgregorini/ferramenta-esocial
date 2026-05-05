"""Rotas de configuracao: certificado digital A1, HAR do scraper web e
deducao por dependente."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.deps import get_db, get_prefeitura_atual
from app.models import Certificado, Configuracao, Prefeitura
from app.schemas import (
    CertificadoOut,
    DeducaoCreate,
    DeducaoResponse,
    DeducaoVigencia,
    HarOut,
)
from app.services import har_storage
from app.services.certificado import (
    criptografar_bytes,
    criptografar_str,
    validar_pfx,
)
from app.services.esocial.scraper_web import (
    criar_template_de_har,
    inspecionar_har_para_indices,
)


CHAVE_DEDUCAO = "vlr_deducao_dependente"


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/configuracoes", tags=["configuracoes"])


@router.get("/certificado", response_model=CertificadoOut | None)
def obter_certificado(
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Certificado | None:
    """Retorna o certificado mais recente da prefeitura. A senha NUNCA e exposta."""
    cert = (
        db.query(Certificado)
        .filter(Certificado.prefeitura_id == prefeitura.id)
        .order_by(Certificado.criado_em.desc())
        .first()
    )
    if cert is None:
        # Fallback: tenta pelo tenant_id para compatibilidade com registros antigos
        cert = (
            db.query(Certificado)
            .filter(Certificado.tenant_id == prefeitura.tenant_id)
            .order_by(Certificado.criado_em.desc())
            .first()
        )
    return cert


@router.post("/certificado", response_model=CertificadoOut, status_code=status.HTTP_201_CREATED)
async def enviar_certificado(
    pfx_file: UploadFile = File(...),
    senha: str = Form(...),
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Certificado:
    """Valida, criptografa e salva o certificado A1 da prefeitura."""
    pfx_bytes = await pfx_file.read()
    if not pfx_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo PFX vazio")

    try:
        info = validar_pfx(pfx_bytes, senha)
    except ValueError as exc:
        # Log sem senha nem conteudo do PFX.
        logger.warning("Certificado invalido para prefeitura=%s: %s", prefeitura.id, exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    pfx_criptografado = criptografar_bytes(pfx_bytes)
    senha_criptografada = criptografar_str(senha)

    cert = (
        db.query(Certificado)
        .filter(
            Certificado.prefeitura_id == prefeitura.id,
            Certificado.cnpj_prefeitura == info["cnpj_prefeitura"],
        )
        .first()
    )
    if cert is None:
        # Fallback: tenta pelo tenant_id para compatibilidade
        cert = (
            db.query(Certificado)
            .filter(
                Certificado.tenant_id == prefeitura.tenant_id,
                Certificado.cnpj_prefeitura == info["cnpj_prefeitura"],
            )
            .first()
        )

    if cert:
        cert.pfx_criptografado = pfx_criptografado
        cert.senha_criptografada = senha_criptografada
        cert.nome_prefeitura = info["nome_prefeitura"]
        cert.valido_ate = info["valido_ate"]
        # Garante que o vinculo com a prefeitura esta atualizado
        cert.prefeitura_id = prefeitura.id
        logger.info(
            "Certificado atualizado prefeitura=%s cnpj=%s valido_ate=%s",
            prefeitura.id, info["cnpj_prefeitura"], info["valido_ate"],
        )
    else:
        cert = Certificado(
            tenant_id=prefeitura.tenant_id,
            prefeitura_id=prefeitura.id,
            cnpj_prefeitura=info["cnpj_prefeitura"],
            nome_prefeitura=info["nome_prefeitura"],
            pfx_criptografado=pfx_criptografado,
            senha_criptografada=senha_criptografada,
            valido_ate=info["valido_ate"],
        )
        db.add(cert)
        logger.info(
            "Certificado criado prefeitura=%s cnpj=%s valido_ate=%s",
            prefeitura.id, info["cnpj_prefeitura"], info["valido_ate"],
        )

    db.commit()
    db.refresh(cert)
    return cert


# --- HAR (scraper web) ----------------------------------------------------


def _certificado_atual(db: Session, prefeitura: Prefeitura) -> Certificado:
    cert = (
        db.query(Certificado)
        .filter(Certificado.prefeitura_id == prefeitura.id)
        .order_by(Certificado.criado_em.desc())
        .first()
    )
    if cert is None:
        # Fallback: tenta pelo tenant_id para compatibilidade
        cert = (
            db.query(Certificado)
            .filter(Certificado.tenant_id == prefeitura.tenant_id)
            .order_by(Certificado.criado_em.desc())
            .first()
        )
    if cert is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cadastre o certificado digital antes do HAR.",
        )
    return cert


@router.get("/har", response_model=HarOut | None)
def obter_har(
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> HarOut | None:
    """Devolve metadados do HAR cadastrado, ou None se ainda nao foi enviado.

    O conteudo do HAR nunca e exposto pela API.
    """
    cert = (
        db.query(Certificado)
        .filter(Certificado.prefeitura_id == prefeitura.id)
        .order_by(Certificado.criado_em.desc())
        .first()
    )
    if cert is None:
        cert = (
            db.query(Certificado)
            .filter(Certificado.tenant_id == prefeitura.tenant_id)
            .order_by(Certificado.criado_em.desc())
            .first()
        )
    if cert is None or not cert.har_storage_path:
        return None
    return HarOut(
        template_index=cert.har_template_index,
        template_cpf=cert.har_template_cpf or "",
        template_competencia=cert.har_template_competencia or "",
        atualizado_em=cert.har_atualizado_em or cert.criado_em,
    )


@router.post("/har/inspecionar")
async def inspecionar_har(
    har_file: UploadFile = File(...),
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
) -> dict:
    """Auxilia o usuario a descobrir o template_index correto.

    Recebe o HAR e devolve uma lista ordenada de POSTs candidatos a serem
    a consulta de S-5002, com URL e motivos. O frontend mostra os candidatos
    e o usuario escolhe um — depois chama POST /har com o template_index
    selecionado.
    """
    har_bytes = await har_file.read()
    if not har_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo HAR vazio"
        )
    try:
        candidatos = inspecionar_har_para_indices(har_bytes)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        )
    logger.info(
        "Inspecao de HAR prefeitura=%s candidatos=%d", prefeitura.id, len(candidatos)
    )
    return {"candidatos": candidatos}


@router.post("/har", response_model=HarOut, status_code=status.HTTP_201_CREATED)
async def enviar_har(
    har_file: UploadFile = File(...),
    template_index: int = Form(...),
    template_cpf: str = Form(...),
    template_competencia: str = Form(...),
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> HarOut:
    """Recebe um arquivo HAR exportado do Chrome e os parametros que apontam
    para o POST da consulta modelo. Valida construindo o template, salva no
    disco e atualiza o certificado.
    """
    cert = _certificado_atual(db, prefeitura)

    har_bytes = await har_file.read()
    if not har_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo HAR vazio"
        )

    try:
        criar_template_de_har(
            har_bytes=har_bytes,
            template_index=template_index,
            template_cpf=template_cpf,
            template_competencia=template_competencia,
        )
    except ValueError as exc:
        logger.warning("HAR invalido prefeitura=%s: %s", prefeitura.id, exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        )

    caminho = har_storage.salvar_har(prefeitura.tenant_id, cert.id, har_bytes)
    cert.har_storage_path = str(caminho)
    cert.har_template_index = template_index
    cert.har_template_cpf = template_cpf
    cert.har_template_competencia = template_competencia
    cert.har_atualizado_em = datetime.now(timezone.utc)
    # Garante vinculo com prefeitura
    cert.prefeitura_id = prefeitura.id
    db.add(cert)
    db.commit()
    db.refresh(cert)

    logger.info(
        "HAR atualizado prefeitura=%s certificado=%s template_index=%d",
        prefeitura.id, cert.id, template_index,
    )
    return HarOut(
        template_index=cert.har_template_index,
        template_cpf=cert.har_template_cpf,
        template_competencia=cert.har_template_competencia,
        atualizado_em=cert.har_atualizado_em,
    )


# --- Deducao por dependente ----------------------------------------------


@router.get("/deducao-dependente", response_model=DeducaoResponse)
def obter_deducao(
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> DeducaoResponse:
    historico = (
        db.query(Configuracao)
        .filter(
            Configuracao.prefeitura_id == prefeitura.id,
            Configuracao.chave == CHAVE_DEDUCAO,
        )
        .order_by(Configuracao.vigencia_inicio.desc())
        .all()
    )
    if not historico:
        # Fallback: tenta pelo tenant_id para compatibilidade
        historico = (
            db.query(Configuracao)
            .filter(
                Configuracao.tenant_id == prefeitura.tenant_id,
                Configuracao.chave == CHAVE_DEDUCAO,
            )
            .order_by(Configuracao.vigencia_inicio.desc())
            .all()
        )
    hoje = date.today()
    vigente = next(
        (
            cfg
            for cfg in historico
            if cfg.vigencia_inicio <= hoje
            and (cfg.vigencia_fim is None or cfg.vigencia_fim >= hoje)
        ),
        None,
    )
    return DeducaoResponse(
        valor_vigente=float(vigente.valor) if vigente else None,
        historico=[
            DeducaoVigencia(
                id=cfg.id,
                valor=float(cfg.valor),
                vigencia_inicio=cfg.vigencia_inicio,
                vigencia_fim=cfg.vigencia_fim,
            )
            for cfg in historico
        ],
    )


@router.post(
    "/deducao-dependente",
    response_model=DeducaoVigencia,
    status_code=status.HTTP_201_CREATED,
)
def criar_deducao(
    payload: DeducaoCreate,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> DeducaoVigencia:
    if payload.valor <= 0:
        raise HTTPException(status_code=422, detail="Valor deve ser positivo")

    # Fecha a vigencia da configuracao anterior que estava aberta.
    anterior = (
        db.query(Configuracao)
        .filter(
            Configuracao.prefeitura_id == prefeitura.id,
            Configuracao.chave == CHAVE_DEDUCAO,
            Configuracao.vigencia_fim.is_(None),
        )
        .order_by(Configuracao.vigencia_inicio.desc())
        .first()
    )
    if anterior is None:
        # Fallback: tenta pelo tenant_id para compatibilidade
        anterior = (
            db.query(Configuracao)
            .filter(
                Configuracao.tenant_id == prefeitura.tenant_id,
                Configuracao.chave == CHAVE_DEDUCAO,
                Configuracao.vigencia_fim.is_(None),
            )
            .order_by(Configuracao.vigencia_inicio.desc())
            .first()
        )
    if anterior:
        if anterior.vigencia_inicio >= payload.vigencia_inicio:
            raise HTTPException(
                status_code=422,
                detail=(
                    "vigencia_inicio deve ser posterior a vigencia da configuracao atual"
                ),
            )
        anterior.vigencia_fim = payload.vigencia_inicio - timedelta(days=1)
        db.add(anterior)

    nova = Configuracao(
        tenant_id=prefeitura.tenant_id,
        prefeitura_id=prefeitura.id,
        chave=CHAVE_DEDUCAO,
        valor=f"{payload.valor:.2f}",
        vigencia_inicio=payload.vigencia_inicio,
        vigencia_fim=None,
    )
    db.add(nova)
    db.commit()
    db.refresh(nova)
    return DeducaoVigencia(
        id=nova.id,
        valor=float(nova.valor),
        vigencia_inicio=nova.vigencia_inicio,
        vigencia_fim=nova.vigencia_fim,
    )

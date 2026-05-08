"""Dependencias FastAPI: get_db, get_usuario_atual, get_tenant_atual, get_prefeitura_atual."""
from __future__ import annotations

import uuid
from collections.abc import Generator

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.auth import decodificar_token
from app.database import SessionLocal
from app.models import Prefeitura, Tenant, Usuario


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_usuario_atual(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Usuario:
    credenciais_invalidas = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciais invalidas",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decodificar_token(token)
    if not payload:
        raise credenciais_invalidas

    sub = payload.get("sub")
    if not sub:
        raise credenciais_invalidas

    try:
        usuario_id = uuid.UUID(sub)
    except (ValueError, TypeError):
        raise credenciais_invalidas

    usuario = db.query(Usuario).filter(Usuario.id == usuario_id, Usuario.ativo.is_(True)).first()
    if not usuario:
        raise credenciais_invalidas

    return usuario


def get_tenant_atual(
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.id == usuario.tenant_id, Tenant.ativo.is_(True)).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant inativo ou nao encontrado")
    return tenant


def get_prefeitura_atual(
    prefeitura_id: uuid.UUID | None = Query(None),
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
) -> Prefeitura:
    """Resolve a prefeitura de contexto para o request.

    Regras:
    - Superadmin: deve passar prefeitura_id como query param; acessa qualquer prefeitura ativa.
    - Usuario vinculado a uma prefeitura (prefeitura_id preenchido): usa o proprio vinculo.
    - Usuario de escritorio (sem prefeitura_id): deve passar prefeitura_id; so acessa prefeituras
      do proprio tenant.
    """
    if usuario.superadmin:
        if not prefeitura_id:
            raise HTTPException(
                status_code=400,
                detail="prefeitura_id obrigatorio para superadmin",
            )
        prefeitura = db.get(Prefeitura, prefeitura_id)
        if not prefeitura or not prefeitura.ativo:
            raise HTTPException(status_code=404, detail="Prefeitura nao encontrada")
        return prefeitura

    if usuario.prefeitura_id:
        prefeitura = db.get(Prefeitura, usuario.prefeitura_id)
        if not prefeitura or not prefeitura.ativo:
            raise HTTPException(status_code=403, detail="Prefeitura inativa")
        return prefeitura

    # Usuario de escritorio contabil — precisa informar prefeitura_id
    if not prefeitura_id:
        raise HTTPException(
            status_code=400,
            detail=(
                "Selecione uma prefeitura no menu lateral antes de continuar. "
                "Se ainda nao houver prefeituras cadastradas, cadastre uma na sidebar."
            ),
        )
    prefeitura = (
        db.query(Prefeitura)
        .filter(
            Prefeitura.id == prefeitura_id,
            Prefeitura.tenant_id == usuario.tenant_id,
            Prefeitura.ativo.is_(True),
        )
        .first()
    )
    if not prefeitura:
        raise HTTPException(status_code=404, detail="Prefeitura nao encontrada ou sem acesso")
    return prefeitura


def get_superadmin(usuario: Usuario = Depends(get_usuario_atual)) -> Usuario:
    """Garante que o usuario autenticado e superadmin do sistema."""
    if not usuario.superadmin:
        raise HTTPException(
            status_code=403,
            detail="Acesso restrito ao administrador do sistema",
        )
    return usuario

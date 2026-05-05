"""Router de gestao global — acessivel apenas por superadmin."""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import hash_senha
from app.deps import get_db, get_superadmin
from app.models import Prefeitura, Tenant, Usuario
from app.schemas import (
    PrefeituraCreate,
    PrefeituraOut,
    PrefeituraUpdate,
    TenantCreate,
    TenantOut,
    TenantUpdate,
    UsuarioAdminCreate,
    UsuarioAdminUpdate,
    UsuarioOut,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["admin"])


# ─── Escritorios (Tenant) ─────────────────────────────────────────────────

@router.get("/escritorios", response_model=list[TenantOut])
def listar_escritorios(
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> list[Tenant]:
    return db.query(Tenant).order_by(Tenant.nome).all()


@router.post("/escritorios", response_model=TenantOut, status_code=status.HTTP_201_CREATED)
def criar_escritorio(
    dados: TenantCreate,
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> Tenant:
    cnpj = "".join(c for c in dados.cnpj if c.isdigit())
    if len(cnpj) != 14:
        raise HTTPException(400, "CNPJ deve ter 14 digitos")
    if db.query(Tenant).filter(Tenant.cnpj == cnpj).first():
        raise HTTPException(409, "CNPJ ja cadastrado")
    tenant = Tenant(nome=dados.nome, cnpj=cnpj)
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    logger.info("Escritorio criado: %s", tenant.nome)
    return tenant


@router.patch("/escritorios/{tenant_id}", response_model=TenantOut)
def editar_escritorio(
    tenant_id: uuid.UUID,
    dados: TenantUpdate,
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(404, "Escritorio nao encontrado")
    if dados.nome is not None:
        tenant.nome = dados.nome
    if dados.ativo is not None:
        tenant.ativo = dados.ativo
    db.commit()
    db.refresh(tenant)
    return tenant


# ─── Prefeituras ──────────────────────────────────────────────────────────

@router.get("/prefeituras", response_model=list[PrefeituraOut])
def listar_todas_prefeituras(
    tenant_id: uuid.UUID | None = None,
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> list[Prefeitura]:
    q = db.query(Prefeitura)
    if tenant_id:
        q = q.filter(Prefeitura.tenant_id == tenant_id)
    return q.order_by(Prefeitura.nome).all()


@router.post("/prefeituras", response_model=PrefeituraOut, status_code=status.HTTP_201_CREATED)
def criar_prefeitura(
    dados: PrefeituraCreate,
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> Prefeitura:
    cnpj = "".join(c for c in dados.cnpj if c.isdigit())
    if len(cnpj) != 14:
        raise HTTPException(400, "CNPJ deve ter 14 digitos")
    tenant = db.get(Tenant, dados.tenant_id)
    if not tenant:
        raise HTTPException(404, "Escritorio nao encontrado")
    if db.query(Prefeitura).filter(
        Prefeitura.tenant_id == dados.tenant_id, Prefeitura.cnpj == cnpj
    ).first():
        raise HTTPException(409, "Prefeitura com esse CNPJ ja existe neste escritorio")
    prefeitura = Prefeitura(tenant_id=dados.tenant_id, nome=dados.nome, cnpj=cnpj)
    db.add(prefeitura)
    db.commit()
    db.refresh(prefeitura)
    logger.info("Prefeitura criada: %s (tenant %s)", prefeitura.nome, prefeitura.tenant_id)
    return prefeitura


@router.patch("/prefeituras/{prefeitura_id}", response_model=PrefeituraOut)
def editar_prefeitura(
    prefeitura_id: uuid.UUID,
    dados: PrefeituraUpdate,
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> Prefeitura:
    prefeitura = db.get(Prefeitura, prefeitura_id)
    if not prefeitura:
        raise HTTPException(404, "Prefeitura nao encontrada")
    if dados.nome is not None:
        prefeitura.nome = dados.nome
    if dados.ativo is not None:
        prefeitura.ativo = dados.ativo
    db.commit()
    db.refresh(prefeitura)
    return prefeitura


# ─── Usuarios ─────────────────────────────────────────────────────────────

@router.get("/usuarios", response_model=list[UsuarioOut])
def listar_usuarios(
    tenant_id: uuid.UUID | None = None,
    prefeitura_id: uuid.UUID | None = None,
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> list[Usuario]:
    q = db.query(Usuario)
    if tenant_id:
        q = q.filter(Usuario.tenant_id == tenant_id)
    if prefeitura_id:
        q = q.filter(Usuario.prefeitura_id == prefeitura_id)
    return q.order_by(Usuario.nome).all()


@router.post("/usuarios", response_model=UsuarioOut, status_code=status.HTTP_201_CREATED)
def criar_usuario(
    dados: UsuarioAdminCreate,
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> Usuario:
    email = dados.email.lower().strip()
    if db.query(Usuario).filter(Usuario.email == email).first():
        raise HTTPException(409, "Email ja cadastrado")
    tenant = db.get(Tenant, dados.tenant_id)
    if not tenant:
        raise HTTPException(404, "Escritorio nao encontrado")
    if dados.prefeitura_id:
        prefeitura = db.get(Prefeitura, dados.prefeitura_id)
        if not prefeitura or prefeitura.tenant_id != dados.tenant_id:
            raise HTTPException(404, "Prefeitura nao encontrada neste escritorio")
    usuario = Usuario(
        tenant_id=dados.tenant_id,
        email=email,
        senha_hash=hash_senha(dados.senha),
        nome=dados.nome,
        papel=dados.papel,
        prefeitura_id=dados.prefeitura_id,
        ativo=True,
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    logger.info("Usuario criado via admin: %s", usuario.email)
    return usuario


@router.patch("/usuarios/{usuario_id}", response_model=UsuarioOut)
def editar_usuario(
    usuario_id: uuid.UUID,
    dados: UsuarioAdminUpdate,
    _admin: Usuario = Depends(get_superadmin),
    db: Session = Depends(get_db),
) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if not usuario:
        raise HTTPException(404, "Usuario nao encontrado")
    if dados.nome is not None:
        usuario.nome = dados.nome
    if dados.papel is not None:
        usuario.papel = dados.papel
    if dados.ativo is not None:
        usuario.ativo = dados.ativo
    if dados.prefeitura_id is not None:
        usuario.prefeitura_id = dados.prefeitura_id
    if dados.nova_senha is not None:
        usuario.senha_hash = hash_senha(dados.nova_senha)
    db.commit()
    db.refresh(usuario)
    return usuario

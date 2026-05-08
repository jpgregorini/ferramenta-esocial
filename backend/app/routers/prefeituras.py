"""Router de prefeituras acessivel pelo escritorio (autenticado).

O escritorio (usuario sem prefeitura_id vinculada) gerencia as prefeituras
do proprio tenant. O superadmin tambem pode usar essa rota; quando precisa
operar em outro tenant, usa /api/admin/prefeituras.
"""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.deps import get_db, get_usuario_atual
from app.models import Prefeitura, Usuario
from app.schemas import PrefeituraOut, PrefeituraUpdate
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/prefeituras", tags=["prefeituras"])


class PrefeituraCreateEscritorio(BaseModel):
    """Payload de criacao usado pelo escritorio. tenant_id NUNCA vem do
    request — e sempre derivado do usuario autenticado."""

    nome: str
    cnpj: str


def _normalizar_cnpj(cnpj: str) -> str:
    return "".join(c for c in cnpj if c.isdigit())


@router.get("", response_model=list[PrefeituraOut])
def listar_prefeituras(
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
) -> list[Prefeitura]:
    """Escritorio: retorna todas as prefeituras do tenant.
    Prefeitura: retorna so a propria.
    Superadmin: retorna todas."""
    if usuario.superadmin:
        return db.query(Prefeitura).filter(Prefeitura.ativo.is_(True)).all()
    if usuario.prefeitura_id:
        p = db.get(Prefeitura, usuario.prefeitura_id)
        return [p] if p and p.ativo else []
    return (
        db.query(Prefeitura)
        .filter(Prefeitura.tenant_id == usuario.tenant_id, Prefeitura.ativo.is_(True))
        .all()
    )


@router.post("", response_model=PrefeituraOut, status_code=status.HTTP_201_CREATED)
def criar_prefeitura(
    dados: PrefeituraCreateEscritorio,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
) -> Prefeitura:
    """Cria uma prefeitura no tenant do usuario autenticado.

    Permitido para escritorio (sem prefeitura_id) e superadmin.
    Usuario vinculado a uma prefeitura especifica nao pode criar.
    """
    if usuario.prefeitura_id and not usuario.superadmin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario vinculado a uma prefeitura nao pode criar novas",
        )

    cnpj = _normalizar_cnpj(dados.cnpj)
    if len(cnpj) != 14:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CNPJ deve ter 14 digitos",
        )
    nome = dados.nome.strip()
    if not nome:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nome da prefeitura e obrigatorio",
        )

    existente = (
        db.query(Prefeitura)
        .filter(Prefeitura.tenant_id == usuario.tenant_id, Prefeitura.cnpj == cnpj)
        .first()
    )
    if existente:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ja existe uma prefeitura com esse CNPJ neste escritorio",
        )

    prefeitura = Prefeitura(
        tenant_id=usuario.tenant_id,
        nome=nome,
        cnpj=cnpj,
    )
    db.add(prefeitura)
    db.commit()
    db.refresh(prefeitura)
    logger.info(
        "Prefeitura criada via escritorio: %s (tenant %s, usuario %s)",
        prefeitura.nome, prefeitura.tenant_id, usuario.id,
    )
    return prefeitura


@router.patch("/{prefeitura_id}", response_model=PrefeituraOut)
def editar_prefeitura(
    prefeitura_id: uuid.UUID,
    dados: PrefeituraUpdate,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
) -> Prefeitura:
    """Edita nome/ativacao de uma prefeitura do tenant do usuario."""
    if usuario.prefeitura_id and not usuario.superadmin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario vinculado a uma prefeitura nao pode editar outras",
        )

    prefeitura = db.get(Prefeitura, prefeitura_id)
    if prefeitura is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prefeitura nao encontrada")
    if not usuario.superadmin and prefeitura.tenant_id != usuario.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prefeitura nao encontrada")

    if dados.nome is not None:
        nome = dados.nome.strip()
        if not nome:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nome nao pode ser vazio",
            )
        prefeitura.nome = nome
    if dados.ativo is not None:
        prefeitura.ativo = dados.ativo

    db.commit()
    db.refresh(prefeitura)
    logger.info(
        "Prefeitura editada via escritorio: %s (tenant %s, usuario %s)",
        prefeitura.id, prefeitura.tenant_id, usuario.id,
    )
    return prefeitura

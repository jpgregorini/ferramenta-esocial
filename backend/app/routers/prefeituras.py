"""Router publico (autenticado) de listagem de prefeituras."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.deps import get_db, get_usuario_atual
from app.models import Prefeitura, Usuario
from app.schemas import PrefeituraOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/prefeituras", tags=["prefeituras"])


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

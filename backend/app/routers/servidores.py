"""Rotas de servidores e dependentes — SPEC secao 12."""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.deps import get_db, get_prefeitura_atual
from app.models import Dependente, Prefeitura, Servidor
from app.schemas import (
    DependenteCreate,
    DependenteOut,
    ImportacaoCsvResultado,
    ServidorCreate,
    ServidorListagem,
    ServidorOut,
    ServidorUpdate,
)
from app.services.cpf import cpf_valido, normalizar_cpf
from app.services.importacao_csv import parse_csv


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api/servidores", tags=["servidores"])


def _buscar_servidor(
    db: Session, prefeitura_id: uuid.UUID, servidor_id: uuid.UUID
) -> Servidor:
    servidor = (
        db.query(Servidor)
        .filter(Servidor.id == servidor_id, Servidor.prefeitura_id == prefeitura_id)
        .first()
    )
    if servidor is None:
        raise HTTPException(status_code=404, detail="Servidor nao encontrado")
    return servidor


@router.get("", response_model=ServidorListagem)
def listar_servidores(
    pagina: int = Query(1, ge=1),
    por_pagina: int = Query(25, ge=1, le=100),
    busca: str | None = None,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> ServidorListagem:
    q = db.query(Servidor).filter(Servidor.prefeitura_id == prefeitura.id)
    if busca:
        termo = busca.strip()
        cpf_busca = normalizar_cpf(termo)
        filtros = [Servidor.nome.ilike(f"%{termo}%")]
        if cpf_busca:
            filtros.append(Servidor.cpf == cpf_busca)
        else:
            filtros.append(Servidor.cpf.like(f"%{termo}%"))
        q = q.filter(or_(*filtros))
    total = q.count()
    itens = (
        q.order_by(Servidor.nome.asc().nulls_last(), Servidor.cpf.asc())
        .offset((pagina - 1) * por_pagina)
        .limit(por_pagina)
        .all()
    )
    return ServidorListagem(
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
        itens=[ServidorOut.model_validate(s) for s in itens],
    )


@router.post("", response_model=ServidorOut, status_code=status.HTTP_201_CREATED)
def criar_servidor(
    payload: ServidorCreate,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Servidor:
    cpf = normalizar_cpf(payload.cpf)
    if cpf is None or not cpf_valido(cpf):
        raise HTTPException(status_code=422, detail="CPF invalido")

    existente = (
        db.query(Servidor)
        .filter(Servidor.prefeitura_id == prefeitura.id, Servidor.cpf == cpf)
        .first()
    )
    if existente:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Servidor com este CPF ja cadastrado nesta prefeitura",
        )

    servidor = Servidor(
        tenant_id=prefeitura.tenant_id,
        prefeitura_id=prefeitura.id,
        cpf=cpf,
        nome=payload.nome,
        matricula=payload.matricula,
        ativo=payload.ativo,
    )
    db.add(servidor)
    db.commit()
    db.refresh(servidor)
    return servidor


@router.put("/{servidor_id}", response_model=ServidorOut)
def atualizar_servidor(
    servidor_id: uuid.UUID,
    payload: ServidorUpdate,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Servidor:
    servidor = _buscar_servidor(db, prefeitura.id, servidor_id)
    if payload.nome is not None:
        servidor.nome = payload.nome
    if payload.matricula is not None:
        servidor.matricula = payload.matricula
    if payload.ativo is not None:
        servidor.ativo = payload.ativo
    db.add(servidor)
    db.commit()
    db.refresh(servidor)
    return servidor


@router.delete("/{servidor_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_servidor(
    servidor_id: uuid.UUID,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Response:
    servidor = _buscar_servidor(db, prefeitura.id, servidor_id)
    db.delete(servidor)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/importar-csv",
    response_model=ImportacaoCsvResultado,
    status_code=status.HTTP_201_CREATED,
)
async def importar_csv(
    arquivo: UploadFile = File(...),
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> ImportacaoCsvResultado:
    conteudo = await arquivo.read()
    if not conteudo:
        raise HTTPException(status_code=400, detail="CSV vazio")

    linhas, invalidos = parse_csv(conteudo)
    cpfs_existentes = {
        cpf for (cpf,) in (
            db.query(Servidor.cpf).filter(Servidor.prefeitura_id == prefeitura.id).all()
        )
    }
    criados = 0
    duplicados = 0
    for linha in linhas:
        if linha["cpf"] in cpfs_existentes:
            duplicados += 1
            continue
        db.add(
            Servidor(
                tenant_id=prefeitura.tenant_id,
                prefeitura_id=prefeitura.id,
                cpf=linha["cpf"],
                nome=linha.get("nome"),
                matricula=linha.get("matricula"),
                ativo=True,
            )
        )
        cpfs_existentes.add(linha["cpf"])
        criados += 1
    db.commit()
    logger.info(
        "CSV importado prefeitura=%s criados=%d duplicados=%d invalidos=%d",
        prefeitura.id, criados, duplicados, invalidos,
    )
    return ImportacaoCsvResultado(
        criados=criados,
        ignorados_duplicados=duplicados,
        ignorados_invalidos=invalidos,
    )


# --- Dependentes ----------------------------------------------------------


@router.get("/{servidor_id}/dependentes", response_model=list[DependenteOut])
def listar_dependentes(
    servidor_id: uuid.UUID,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> list[Dependente]:
    _buscar_servidor(db, prefeitura.id, servidor_id)
    return (
        db.query(Dependente)
        .filter(Dependente.servidor_id == servidor_id)
        .order_by(Dependente.nome.asc().nulls_last())
        .all()
    )


@router.post(
    "/{servidor_id}/dependentes",
    response_model=DependenteOut,
    status_code=status.HTTP_201_CREATED,
)
def criar_dependente(
    servidor_id: uuid.UUID,
    payload: DependenteCreate,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Dependente:
    _buscar_servidor(db, prefeitura.id, servidor_id)
    cpf_dep = normalizar_cpf(payload.cpf_dep) if payload.cpf_dep else None
    if payload.cpf_dep and cpf_dep is None:
        raise HTTPException(status_code=422, detail="CPF do dependente invalido")
    if cpf_dep and not cpf_valido(cpf_dep):
        raise HTTPException(status_code=422, detail="CPF do dependente invalido")
    dependente = Dependente(
        servidor_id=servidor_id,
        cpf_dep=cpf_dep,
        nome=payload.nome,
        dep_irrf=payload.dep_irrf,
    )
    db.add(dependente)
    db.commit()
    db.refresh(dependente)
    return dependente


@router.delete(
    "/{servidor_id}/dependentes/{dependente_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def excluir_dependente(
    servidor_id: uuid.UUID,
    dependente_id: uuid.UUID,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Response:
    _buscar_servidor(db, prefeitura.id, servidor_id)
    dep = (
        db.query(Dependente)
        .filter(
            Dependente.id == dependente_id,
            Dependente.servidor_id == servidor_id,
        )
        .first()
    )
    if dep is None:
        raise HTTPException(status_code=404, detail="Dependente nao encontrado")
    db.delete(dep)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

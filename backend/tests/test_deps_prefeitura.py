"""Testes unitarios de get_prefeitura_atual."""
from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.deps import get_prefeitura_atual
from app.models import Prefeitura, Usuario


def _prefeitura(tenant_id: uuid.UUID) -> Prefeitura:
    p = Prefeitura()
    p.id = uuid.uuid4()
    p.tenant_id = tenant_id
    p.nome = "Teste"
    p.cnpj = "12345678000195"
    p.ativo = True
    return p


def _usuario(prefeitura_id: uuid.UUID | None = None, superadmin: bool = False) -> Usuario:
    u = Usuario()
    u.id = uuid.uuid4()
    u.tenant_id = uuid.uuid4()
    u.superadmin = superadmin
    u.prefeitura_id = prefeitura_id
    return u


def test_usuario_prefeitura_usa_proprio_id() -> None:
    prefeitura = _prefeitura(uuid.uuid4())
    usuario = _usuario(prefeitura_id=prefeitura.id)
    db = MagicMock()
    db.get.return_value = prefeitura

    resultado = get_prefeitura_atual(prefeitura_id=None, usuario=usuario, db=db)
    assert resultado.id == prefeitura.id


def test_usuario_escritorio_exige_query_param() -> None:
    usuario = _usuario()
    db = MagicMock()
    with pytest.raises(HTTPException) as exc:
        get_prefeitura_atual(prefeitura_id=None, usuario=usuario, db=db)
    assert exc.value.status_code == 400


def test_usuario_escritorio_prefeitura_outro_tenant_negado() -> None:
    prefeitura = _prefeitura(uuid.uuid4())
    usuario = _usuario()
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    with pytest.raises(HTTPException) as exc:
        get_prefeitura_atual(prefeitura_id=prefeitura.id, usuario=usuario, db=db)
    assert exc.value.status_code == 404


def test_superadmin_sem_prefeitura_id_retorna_400() -> None:
    usuario = _usuario(superadmin=True)
    db = MagicMock()
    with pytest.raises(HTTPException) as exc:
        get_prefeitura_atual(prefeitura_id=None, usuario=usuario, db=db)
    assert exc.value.status_code == 400

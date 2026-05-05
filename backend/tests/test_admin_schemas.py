"""Testes de validacao dos schemas de admin e prefeitura."""
from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.schemas import PrefeituraCreate, UsuarioAdminCreate


def test_prefeitura_create_cnpj_obrigatorio() -> None:
    with pytest.raises(ValidationError):
        PrefeituraCreate(nome="Prefeitura X", tenant_id=str(uuid.uuid4()))


def test_prefeitura_create_valido() -> None:
    p = PrefeituraCreate(
        nome="Prefeitura X",
        cnpj="12345678000195",
        tenant_id=str(uuid.uuid4()),
    )
    assert p.cnpj == "12345678000195"


def test_usuario_admin_create_sem_prefeitura() -> None:
    u = UsuarioAdminCreate(
        email="x@x.com",
        senha="abc123",
        nome="Fulano",
        tenant_id=str(uuid.uuid4()),
    )
    assert u.prefeitura_id is None


def test_usuario_admin_create_com_prefeitura() -> None:
    u = UsuarioAdminCreate(
        email="x@x.com",
        senha="abc123",
        nome="Fulano",
        tenant_id=str(uuid.uuid4()),
        prefeitura_id=str(uuid.uuid4()),
    )
    assert u.prefeitura_id is not None

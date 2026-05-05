# Multi-Prefeitura, Admin, Deploy e Segurança — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Adicionar suporte a múltiplas prefeituras por escritório de contabilidade, tela de admin global, seletor de prefeitura no sidebar, deploy em 2 VMs com SSL, e correções de segurança.

**Architecture:** Nova entidade `Prefeitura` como sub-entidade de `Tenant` (escritório). Todos os modelos de dado ganham `prefeitura_id`. O frontend mantém a prefeitura selecionada em `localStorage` e injeta `?prefeitura_id=` em todas as chamadas da API. Superadmin identificado por flag `superadmin=True` no modelo `Usuario` e no JWT.

**Tech Stack:** FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL (backend); React + TypeScript + TailwindCSS + React Router (frontend); Docker Compose + Nginx + Certbot (infra).

---

## Mapa de Arquivos

### Criar
- `backend/alembic/versions/0004_prefeituras.py` — migration
- `backend/app/routers/prefeituras.py` — GET /api/prefeituras
- `backend/app/routers/admin.py` — CRUD /api/admin/*
- `backend/tests/test_deps_prefeitura.py` — testes de get_prefeitura_atual
- `backend/tests/test_admin_schemas.py` — testes de schemas admin
- `frontend/src/auth/PrefeituraContext.tsx` — contexto de prefeitura selecionada
- `frontend/src/pages/Admin.tsx` — tela de gestão (3 abas)
- `docker-compose.prod.yml` — compose sem postgres (usa VM2)
- `docs/guia-deploy.md` — passo a passo das 2 VMs

### Modificar
- `backend/app/models.py` — modelo Prefeitura + novos campos
- `backend/app/schemas.py` — schemas Prefeitura + UsuarioOut atualizado
- `backend/app/deps.py` — get_prefeitura_atual + get_superadmin
- `backend/app/auth.py` — superadmin no JWT
- `backend/app/main.py` — registrar novos routers + CORS fix
- `backend/app/routers/servidores.py` — filtrar por prefeitura_id
- `backend/app/routers/execucoes.py` — filtrar por prefeitura_id
- `backend/app/routers/uploads.py` — filtrar por prefeitura_id
- `backend/app/routers/configuracoes.py` — filtrar por prefeitura_id
- `backend/app/routers/relatorios.py` — filtrar por prefeitura_id
- `backend/app/workers/tasks.py` — passar prefeitura_id nas tasks
- `backend/scripts/criar_usuario.py` — flag --superadmin
- `frontend/src/api/tipos.ts` — tipo Prefeitura + campos em Usuario
- `frontend/src/api/client.ts` — injetar prefeitura_id nas chamadas
- `frontend/src/auth/AuthContext.tsx` — limpar prefeitura no logout
- `frontend/src/auth/ProtectedRoute.tsx` — guard para superadmin
- `frontend/src/components/Layout.tsx` — seletor de prefeitura no sidebar
- `frontend/src/App.tsx` — rota /admin
- `nginx/nginx.conf` — bloco HTTPS + redirect 80→443

---

## Task 1: Migration Alembic + Modelo Prefeitura

**Files:**
- Create: `backend/alembic/versions/0004_prefeituras.py`
- Modify: `backend/app/models.py`

- [ ] **Step 1: Adicionar modelo Prefeitura em models.py**

Em `backend/app/models.py`, após a classe `Tenant` (linha ~39), inserir:

```python
class Prefeitura(Base):
    __tablename__ = "prefeituras"
    __table_args__ = (UniqueConstraint("tenant_id", "cnpj", name="uq_prefeitura_tenant_cnpj"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    cnpj: Mapped[str] = mapped_column(String(14), nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tenant: Mapped["Tenant"] = relationship(back_populates="prefeituras")
```

Em `Tenant`, adicionar o relacionamento:
```python
prefeituras: Mapped[list["Prefeitura"]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
```

- [ ] **Step 2: Adicionar campos novos nos modelos existentes**

Em `Usuario` (após `papel`):
```python
superadmin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
```

Em `Certificado` (após `har_atualizado_em`):
```python
prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
```

Nos modelos `Servidor`, `Upload`, `Execucao`, `CacheXml`, `RegistroFicha`, `Resultado`, `Divergencia`, `Configuracao` — adicionar em cada um (após `tenant_id`):
```python
prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
```
(nullable=True durante migration; será NOT NULL após populate)

- [ ] **Step 3: Criar migration 0004_prefeituras.py**

```python
"""Adiciona tabela prefeituras e colunas prefeitura_id.

Revision ID: 0004
Revises: 0003
Create Date: 2026-05-04
"""
from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Criar tabela prefeituras
    op.create_table(
        "prefeituras",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("cnpj", sa.String(14), nullable=False),
        sa.Column("ativo", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "cnpj", name="uq_prefeitura_tenant_cnpj"),
    )

    # 2. Adicionar colunas nullable em todas as tabelas
    tabelas_dados = [
        "servidores", "execucoes", "cache_xml", "registros_ficha",
        "resultados", "divergencias", "configuracoes", "uploads",
    ]
    for tabela in tabelas_dados:
        op.add_column(tabela, sa.Column("prefeitura_id", UUID(as_uuid=True),
                      sa.ForeignKey("prefeituras.id"), nullable=True))
    op.add_column("certificados", sa.Column("prefeitura_id", UUID(as_uuid=True),
                  sa.ForeignKey("prefeituras.id"), nullable=True))
    op.add_column("usuarios", sa.Column("superadmin", sa.Boolean, nullable=False, server_default="false"))
    op.add_column("usuarios", sa.Column("prefeitura_id", UUID(as_uuid=True),
                  sa.ForeignKey("prefeituras.id"), nullable=True))

    # 3. Popular: criar uma Prefeitura por tenant existente e preencher FKs
    conn = op.get_bind()
    tenants = conn.execute(sa.text("SELECT id, nome, cnpj FROM tenants")).fetchall()
    for tenant in tenants:
        cert = conn.execute(
            sa.text("SELECT cnpj_prefeitura, nome_prefeitura FROM certificados WHERE tenant_id = :tid LIMIT 1"),
            {"tid": tenant.id},
        ).first()
        cnpj = cert.cnpj_prefeitura if cert else tenant.cnpj
        nome = cert.nome_prefeitura if cert else tenant.nome
        prefeitura_id = str(uuid.uuid4())
        conn.execute(
            sa.text(
                "INSERT INTO prefeituras (id, tenant_id, nome, cnpj, ativo, criado_em) "
                "VALUES (:id, :tid, :nome, :cnpj, true, now())"
            ),
            {"id": prefeitura_id, "tid": tenant.id, "nome": nome, "cnpj": cnpj},
        )
        for tabela in tabelas_dados:
            conn.execute(
                sa.text(f"UPDATE {tabela} SET prefeitura_id = :pid WHERE tenant_id = :tid"),
                {"pid": prefeitura_id, "tid": tenant.id},
            )
        conn.execute(
            sa.text("UPDATE certificados SET prefeitura_id = :pid WHERE tenant_id = :tid"),
            {"pid": prefeitura_id, "tid": tenant.id},
        )

    # 4. Tornar NOT NULL nas tabelas de dados (usuarios e certificados ficam nullable)
    for tabela in tabelas_dados:
        op.alter_column(tabela, "prefeitura_id", nullable=False)


def downgrade() -> None:
    tabelas_dados = [
        "servidores", "execucoes", "cache_xml", "registros_ficha",
        "resultados", "divergencias", "configuracoes", "uploads",
    ]
    for tabela in tabelas_dados:
        op.drop_column(tabela, "prefeitura_id")
    op.drop_column("certificados", "prefeitura_id")
    op.drop_column("usuarios", "superadmin")
    op.drop_column("usuarios", "prefeitura_id")
    op.drop_table("prefeituras")
```

- [ ] **Step 4: Verificar que o down_revision bate com 0003**

```bash
grep "revision = " backend/alembic/versions/0003_apenas_baixar_xmls.py
```
Esperado: `revision = "0003"` (ou equivalente). Ajustar `down_revision` se o ID real for diferente.

- [ ] **Step 5: Rodar migration**

```bash
docker-compose exec backend alembic upgrade head
```
Esperado: sem erros, `Running upgrade ... -> 0004`.

- [ ] **Step 6: Commit**

```bash
git add backend/alembic/versions/0004_prefeituras.py backend/app/models.py
git commit -m "feat: adiciona modelo Prefeitura e migration 0004"
```

---

## Task 2: Schemas Pydantic

**Files:**
- Modify: `backend/app/schemas.py`
- Create: `backend/tests/test_admin_schemas.py`

- [ ] **Step 1: Escrever testes de schema**

Criar `backend/tests/test_admin_schemas.py`:

```python
"""Testes de validacao dos schemas de admin e prefeitura."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import PrefeituraCreate, UsuarioAdminCreate


def test_prefeitura_create_cnpj_obrigatorio() -> None:
    with pytest.raises(ValidationError):
        PrefeituraCreate(nome="Prefeitura X")  # cnpj ausente


def test_prefeitura_create_valido() -> None:
    p = PrefeituraCreate(nome="Prefeitura X", cnpj="12345678000195", tenant_id="00000000-0000-0000-0000-000000000001")
    assert p.cnpj == "12345678000195"


def test_usuario_admin_create_sem_prefeitura() -> None:
    u = UsuarioAdminCreate(
        email="x@x.com",
        senha="abc123",
        nome="Fulano",
        tenant_id="00000000-0000-0000-0000-000000000001",
    )
    assert u.prefeitura_id is None


def test_usuario_admin_create_com_prefeitura() -> None:
    u = UsuarioAdminCreate(
        email="x@x.com",
        senha="abc123",
        nome="Fulano",
        tenant_id="00000000-0000-0000-0000-000000000001",
        prefeitura_id="00000000-0000-0000-0000-000000000002",
    )
    assert u.prefeitura_id is not None
```

- [ ] **Step 2: Rodar para confirmar falha**

```bash
cd backend && python -m pytest tests/test_admin_schemas.py -v
```
Esperado: `ImportError` — schemas não existem ainda.

- [ ] **Step 3: Adicionar schemas em schemas.py**

Em `backend/app/schemas.py`, adicionar os seguintes schemas (antes dos schemas de Servidores):

```python
import uuid as _uuid_mod

# --- Prefeituras ----------------------------------------------------------

class PrefeituraCreate(BaseModel):
    tenant_id: uuid.UUID
    nome: str
    cnpj: str

class PrefeituraUpdate(BaseModel):
    nome: str | None = None
    ativo: bool | None = None

class PrefeituraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    nome: str
    cnpj: str
    ativo: bool
    criado_em: datetime

# --- Tenant (Escritorio) --------------------------------------------------

class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    nome: str
    cnpj: str
    ativo: bool
    criado_em: datetime

class TenantCreate(BaseModel):
    nome: str
    cnpj: str

class TenantUpdate(BaseModel):
    nome: str | None = None
    ativo: bool | None = None

# --- Usuarios (Admin) -----------------------------------------------------

class UsuarioAdminCreate(BaseModel):
    email: EmailStr
    senha: str
    nome: str
    tenant_id: uuid.UUID
    prefeitura_id: uuid.UUID | None = None
    papel: str = "contador"

class UsuarioAdminUpdate(BaseModel):
    nome: str | None = None
    papel: str | None = None
    ativo: bool | None = None
    prefeitura_id: uuid.UUID | None = None
    nova_senha: str | None = None
```

Em `UsuarioOut`, adicionar os dois campos novos:
```python
class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    email: EmailStr
    nome: str
    papel: str
    ativo: bool
    criado_em: datetime
    superadmin: bool = False          # novo
    prefeitura_id: uuid.UUID | None = None  # novo
```

- [ ] **Step 4: Rodar testes**

```bash
cd backend && python -m pytest tests/test_admin_schemas.py -v
```
Esperado: 4 testes PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/schemas.py backend/tests/test_admin_schemas.py
git commit -m "feat: adiciona schemas Prefeitura, Tenant e UsuarioAdmin"
```

---

## Task 3: Auth JWT + deps get_prefeitura_atual

**Files:**
- Modify: `backend/app/auth.py`
- Modify: `backend/app/deps.py`
- Create: `backend/tests/test_deps_prefeitura.py`

- [ ] **Step 1: Atualizar gerar_token em auth.py**

Em `backend/app/auth.py`, localizar a função `gerar_token` e adicionar `superadmin` ao payload:

```python
def gerar_token(dados: dict, expires_delta: timedelta | None = None) -> str:
    payload = dados.copy()
    # garantir que superadmin vai no token
    if "superadmin" not in payload:
        payload["superadmin"] = False
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    payload.update({"exp": expire})
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)
```

Em `routers/auth.py`, no endpoint de login, atualizar a chamada:
```python
token = gerar_token({
    "sub": str(usuario.id),
    "tenant_id": str(usuario.tenant_id),
    "superadmin": usuario.superadmin,
})
```

- [ ] **Step 2: Escrever testes para get_prefeitura_atual**

Criar `backend/tests/test_deps_prefeitura.py`:

```python
"""Testes unitarios de get_prefeitura_atual via objetos mock."""
from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.deps import get_prefeitura_atual
from app.models import Prefeitura, Usuario


def _make_prefeitura(tenant_id: uuid.UUID) -> Prefeitura:
    p = Prefeitura()
    p.id = uuid.uuid4()
    p.tenant_id = tenant_id
    p.nome = "Teste"
    p.cnpj = "12345678000195"
    p.ativo = True
    return p


def _make_usuario(prefeitura_id: uuid.UUID | None = None, superadmin: bool = False) -> Usuario:
    u = Usuario()
    u.id = uuid.uuid4()
    u.tenant_id = uuid.uuid4()
    u.superadmin = superadmin
    u.prefeitura_id = prefeitura_id
    return u


def test_usuario_prefeitura_usa_proprio_id() -> None:
    """Usuário de prefeitura recebe sua própria prefeitura, sem query param."""
    prefeitura = _make_prefeitura(uuid.uuid4())
    usuario = _make_usuario(prefeitura_id=prefeitura.id)

    db = MagicMock()
    db.get.return_value = prefeitura

    resultado = get_prefeitura_atual.__wrapped__(
        prefeitura_id=None, usuario=usuario, db=db
    )
    assert resultado.id == prefeitura.id
    db.get.assert_called_once_with(Prefeitura, prefeitura.id)


def test_usuario_escritorio_exige_query_param() -> None:
    """Usuário de escritório sem prefeitura_id no query param → 400."""
    usuario = _make_usuario()
    db = MagicMock()

    with pytest.raises(HTTPException) as exc:
        get_prefeitura_atual.__wrapped__(prefeitura_id=None, usuario=usuario, db=db)
    assert exc.value.status_code == 400


def test_usuario_escritorio_prefeitura_outro_tenant_negado() -> None:
    """Usuário de escritório não pode acessar prefeitura de outro tenant."""
    outro_tenant = uuid.uuid4()
    prefeitura = _make_prefeitura(outro_tenant)
    usuario = _make_usuario()  # tenant diferente

    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None

    with pytest.raises(HTTPException) as exc:
        get_prefeitura_atual.__wrapped__(
            prefeitura_id=prefeitura.id, usuario=usuario, db=db
        )
    assert exc.value.status_code == 404
```

- [ ] **Step 3: Rodar para confirmar falha**

```bash
cd backend && python -m pytest tests/test_deps_prefeitura.py -v
```
Esperado: `AttributeError` — `get_prefeitura_atual` não existe ainda.

- [ ] **Step 4: Adicionar get_prefeitura_atual e get_superadmin em deps.py**

Em `backend/app/deps.py`, após a importação de `Tenant`, adicionar importação de `Prefeitura`:
```python
from app.models import Prefeitura, Tenant, Usuario
```

Adicionar após `get_tenant_atual`:

```python
def get_prefeitura_atual(
    prefeitura_id: uuid.UUID | None = Query(None),
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
) -> "Prefeitura":
    from app.models import Prefeitura  # evitar circular import
    if usuario.superadmin:
        if not prefeitura_id:
            raise HTTPException(status_code=400, detail="prefeitura_id obrigatorio")
        prefeitura = db.get(Prefeitura, prefeitura_id)
        if not prefeitura or not prefeitura.ativo:
            raise HTTPException(status_code=404, detail="Prefeitura nao encontrada")
        return prefeitura
    if usuario.prefeitura_id:
        prefeitura = db.get(Prefeitura, usuario.prefeitura_id)
        if not prefeitura or not prefeitura.ativo:
            raise HTTPException(status_code=403, detail="Prefeitura inativa")
        return prefeitura
    if not prefeitura_id:
        raise HTTPException(status_code=400, detail="prefeitura_id obrigatorio para usuario de escritorio")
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
    if not usuario.superadmin:
        raise HTTPException(status_code=403, detail="Acesso restrito ao administrador do sistema")
    return usuario
```

Adicionar no topo do arquivo:
```python
from fastapi import Depends, HTTPException, Query, status
```
(substituir a linha existente de `from fastapi import ...`)

- [ ] **Step 5: Adicionar __wrapped__ para permitir testes sem Depends**

No `get_prefeitura_atual`, extrair a lógica em função pura `_resolver_prefeitura` e fazer `get_prefeitura_atual.__wrapped__ = _resolver_prefeitura`. Alternativamente, testar via `TestClient` do FastAPI. Para simplicidade, os testes acima podem usar `get_prefeitura_atual` diretamente passando os argumentos — remover a parte `.__wrapped__` dos testes e chamar como função normal com os parâmetros posicionais. Atualizar `test_deps_prefeitura.py`:

```python
def test_usuario_prefeitura_usa_proprio_id() -> None:
    prefeitura = _make_prefeitura(uuid.uuid4())
    usuario = _make_usuario(prefeitura_id=prefeitura.id)
    db = MagicMock()
    db.get.return_value = prefeitura
    resultado = get_prefeitura_atual(prefeitura_id=None, usuario=usuario, db=db)
    assert resultado.id == prefeitura.id

def test_usuario_escritorio_exige_query_param() -> None:
    usuario = _make_usuario()
    db = MagicMock()
    with pytest.raises(HTTPException) as exc:
        get_prefeitura_atual(prefeitura_id=None, usuario=usuario, db=db)
    assert exc.value.status_code == 400

def test_usuario_escritorio_prefeitura_outro_tenant_negado() -> None:
    prefeitura = _make_prefeitura(uuid.uuid4())
    usuario = _make_usuario()
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    with pytest.raises(HTTPException) as exc:
        get_prefeitura_atual(prefeitura_id=prefeitura.id, usuario=usuario, db=db)
    assert exc.value.status_code == 404
```

- [ ] **Step 6: Rodar testes**

```bash
cd backend && python -m pytest tests/test_deps_prefeitura.py -v
```
Esperado: 3 testes PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/app/auth.py backend/app/deps.py backend/app/routers/auth.py backend/tests/test_deps_prefeitura.py
git commit -m "feat: superadmin no JWT e dependencias get_prefeitura_atual/get_superadmin"
```

---

## Task 4: Routers /api/prefeituras e /api/admin

**Files:**
- Create: `backend/app/routers/prefeituras.py`
- Create: `backend/app/routers/admin.py`

- [ ] **Step 1: Criar router prefeituras.py**

```python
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
    """Escritório: retorna todas as prefeituras do tenant.
    Prefeitura: retorna só a própria.
    Superadmin: retorna todas (sem filtro de tenant)."""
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
```

- [ ] **Step 2: Criar router admin.py**

```python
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


# ─── Escritórios (Tenant) ─────────────────────────────────────────────────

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


# ─── Usuarios ────────────────────────────────────────────────────────────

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
```

- [ ] **Step 3: Registrar routers em main.py**

Em `backend/app/main.py`:

```python
from app.routers import admin as admin_router
from app.routers import prefeituras as prefeituras_router
```

E nas linhas de `app.include_router(...)`:
```python
app.include_router(admin_router.router)
app.include_router(prefeituras_router.router)
```

Também corrigir CORS (segurança — ver Task 14):
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://ferramentaesocial.com.br", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

- [ ] **Step 4: Verificar que o backend sobe sem erros**

```bash
docker-compose restart backend
docker-compose logs backend --tail=20
```
Esperado: `Application startup complete.` sem erros de import.

- [ ] **Step 5: Atualizar scripts/criar_usuario.py para suportar --superadmin**

```python
parser.add_argument("--superadmin", action="store_true", default=False,
                    help="Cria usuario com privilegios de superadmin global")
```

Na criação do usuario:
```python
usuario = Usuario(
    tenant_id=tenant.id,
    email=email,
    senha_hash=hash_senha(args.senha),
    nome=args.nome,
    papel=args.papel,
    superadmin=args.superadmin,
    ativo=True,
)
```

Para promover o admin existente a superadmin:
```bash
docker-compose exec backend python -c "
from app.database import SessionLocal
from app.models import Usuario
with SessionLocal() as db:
    u = db.query(Usuario).filter(Usuario.email == 'admin@exemplo.com').first()
    if u:
        u.superadmin = True
        db.commit()
        print('Superadmin ativado para', u.email)
    else:
        print('Usuario nao encontrado')
"
```

- [ ] **Step 6: Commit**

```bash
git add backend/app/routers/prefeituras.py backend/app/routers/admin.py backend/app/main.py backend/scripts/criar_usuario.py
git commit -m "feat: routers /api/prefeituras e /api/admin com CRUD completo"
```

---

## Task 5: Atualizar Router Servidores

**Files:**
- Modify: `backend/app/routers/servidores.py`

- [ ] **Step 1: Atualizar imports**

Em `servidores.py`, alterar o import de deps:
```python
from app.deps import get_db, get_prefeitura_atual, get_tenant_atual
from app.models import Dependente, Prefeitura, Servidor, Tenant
```

- [ ] **Step 2: Atualizar helper _buscar_servidor**

```python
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
```

- [ ] **Step 3: Atualizar listar_servidores**

```python
@router.get("", response_model=ServidorListagem)
def listar_servidores(
    pagina: int = Query(1, ge=1),
    por_pagina: int = Query(25, ge=1, le=100),
    busca: str | None = None,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> ServidorListagem:
    q = db.query(Servidor).filter(Servidor.prefeitura_id == prefeitura.id)
    # ... resto igual, mas filtrar por prefeitura.id
```

- [ ] **Step 4: Atualizar criar_servidor**

```python
@router.post("", response_model=ServidorOut, status_code=status.HTTP_201_CREATED)
def criar_servidor(
    dados: ServidorCreate,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Servidor:
    cpf = normalizar_cpf(dados.cpf)
    if not cpf or not cpf_valido(cpf):
        raise HTTPException(422, "CPF invalido")
    if db.query(Servidor).filter(
        Servidor.prefeitura_id == prefeitura.id, Servidor.cpf == cpf
    ).first():
        raise HTTPException(409, "CPF ja cadastrado nesta prefeitura")
    servidor = Servidor(
        tenant_id=prefeitura.tenant_id,
        prefeitura_id=prefeitura.id,
        cpf=cpf,
        nome=dados.nome,
        matricula=dados.matricula,
        ativo=dados.ativo,
    )
    db.add(servidor)
    db.commit()
    db.refresh(servidor)
    return servidor
```

- [ ] **Step 5: Atualizar todos os demais endpoints de servidores**

Para cada endpoint que recebe `tenant: Tenant = Depends(get_tenant_atual)`, substituir por `prefeitura: Prefeitura = Depends(get_prefeitura_atual)` e atualizar as queries para usar `prefeitura_id`. Endpoints afetados: `obter_servidor`, `atualizar_servidor`, `excluir_servidor`, `listar_dependentes`, `criar_dependente`, `excluir_dependente`, `importar_csv`.

Para `importar_csv`, ao criar cada servidor:
```python
servidor = Servidor(
    tenant_id=prefeitura.tenant_id,
    prefeitura_id=prefeitura.id,
    cpf=linha["cpf"],
    nome=linha.get("nome"),
    matricula=linha.get("matricula"),
)
```

- [ ] **Step 6: Rodar testes existentes**

```bash
cd backend && python -m pytest tests/test_fase6.py -v
```
Esperado: todos PASS (esses testes não usam o router, só helpers).

- [ ] **Step 7: Commit**

```bash
git add backend/app/routers/servidores.py
git commit -m "feat: router servidores filtrado por prefeitura_id"
```

---

## Task 6: Atualizar Router Execuções

**Files:**
- Modify: `backend/app/routers/execucoes.py`

- [ ] **Step 1: Atualizar imports**

```python
from app.deps import get_db, get_prefeitura_atual, get_tenant_atual
from app.models import Certificado, Execucao, Prefeitura, Servidor, Upload
```

- [ ] **Step 2: Atualizar endpoint criar_execucao**

Substituir `tenant: Tenant = Depends(get_tenant_atual)` por `prefeitura: Prefeitura = Depends(get_prefeitura_atual)` e ao criar a execução:

```python
execucao = Execucao(
    tenant_id=prefeitura.tenant_id,
    prefeitura_id=prefeitura.id,
    cnpj_prefeitura=prefeitura.cnpj,
    periodo_inicio=date(ano_ini, mes_ini, 1),
    periodo_fim=date(ano_fim, mes_fim, 1),
    upload_id=dados.upload_id,
    cookie_criptografado=criptografar_str(dados.cookie),
    apenas_baixar_xmls=dados.apenas_baixar_xmls,
)
```

Validar que os servidores_ids pertencem à prefeitura:
```python
servidores = (
    db.query(Servidor)
    .filter(
        Servidor.id.in_(dados.servidores_ids),
        Servidor.prefeitura_id == prefeitura.id,
        Servidor.ativo.is_(True),
    )
    .all()
)
if len(servidores) != len(dados.servidores_ids):
    raise HTTPException(422, "Um ou mais servidores nao pertencem a esta prefeitura")
```

- [ ] **Step 3: Atualizar listar_execucoes e obter_progresso**

Filtrar por `prefeitura_id`:
```python
q = db.query(Execucao).filter(Execucao.prefeitura_id == prefeitura.id)
```

- [ ] **Step 4: Rodar testes**

```bash
cd backend && python -m pytest tests/test_execucoes.py -v
```
Esperado: todos PASS (testa helpers, não o router).

- [ ] **Step 5: Commit**

```bash
git add backend/app/routers/execucoes.py
git commit -m "feat: router execucoes filtrado por prefeitura_id"
```

---

## Task 7: Atualizar Routers Uploads, Configurações e Relatórios

**Files:**
- Modify: `backend/app/routers/uploads.py`
- Modify: `backend/app/routers/configuracoes.py`
- Modify: `backend/app/routers/relatorios.py`

- [ ] **Step 1: Atualizar uploads.py**

Substituir `get_tenant_atual` por `get_prefeitura_atual`. Ao criar upload:
```python
upload = Upload(
    tenant_id=prefeitura.tenant_id,
    prefeitura_id=prefeitura.id,
    nome_arquivo=arquivo.filename or "sem_nome.pdf",
    tamanho_bytes=tamanho,
)
```

Ao listar uploads:
```python
q = db.query(Upload).filter(Upload.prefeitura_id == prefeitura.id)
```

- [ ] **Step 2: Atualizar configuracoes.py**

Todas as queries passam a filtrar por `prefeitura_id`:
```python
q = db.query(Configuracao).filter(
    Configuracao.prefeitura_id == prefeitura.id,
    Configuracao.chave == chave,
)
```

Ao criar configuração:
```python
conf = Configuracao(
    tenant_id=prefeitura.tenant_id,
    prefeitura_id=prefeitura.id,
    chave=chave,
    valor=str(dados.valor),
    vigencia_inicio=dados.vigencia_inicio,
)
```

Para os endpoints do HAR/certificado (que usam `Certificado`), filtrar por `prefeitura_id`:
```python
cert = db.query(Certificado).filter(
    Certificado.prefeitura_id == prefeitura.id,
).first()
```

- [ ] **Step 3: Atualizar relatorios.py**

```python
q = db.query(Resultado).filter(
    Resultado.execucao_id == execucao_id,
    Resultado.prefeitura_id == prefeitura.id,
)
```

Idem para queries de `Divergencia` e `Execucao`.

- [ ] **Step 4: Verificar servidor sobe**

```bash
docker-compose restart backend && docker-compose logs backend --tail=10
```
Esperado: `Application startup complete.`

- [ ] **Step 5: Commit**

```bash
git add backend/app/routers/uploads.py backend/app/routers/configuracoes.py backend/app/routers/relatorios.py
git commit -m "feat: routers uploads/configuracoes/relatorios filtrados por prefeitura_id"
```

---

## Task 8: Atualizar workers/tasks.py

**Files:**
- Modify: `backend/app/workers/tasks.py`

- [ ] **Step 1: Buscar todos os pontos onde Resultado, Divergencia, CacheXml e RegistroFicha são criados**

```bash
grep -n "Resultado\|Divergencia\|CacheXml\|RegistroFicha\|Execucao\|Upload" backend/app/workers/tasks.py | head -40
```

- [ ] **Step 2: Adicionar prefeitura_id ao criar cada modelo nas tasks**

Para cada `Resultado(...)`, `Divergencia(...)`, `CacheXml(...)`, `RegistroFicha(...)` criado nas tasks, recuperar a `Execucao` correspondente e usar `execucao.prefeitura_id`:

```python
# Exemplo: ao criar CacheXml
execucao = db.get(Execucao, execucao_id)
cache = CacheXml(
    tenant_id=execucao.tenant_id,
    prefeitura_id=execucao.prefeitura_id,
    servidor_id=servidor_id,
    competencia=competencia,
    xml_conteudo=xml,
)
```

- [ ] **Step 3: Verificar que a task é serializável**

```bash
cd backend && python -c "from app.workers.tasks import executar_conferencia; print('OK')"
```
Esperado: `OK`

- [ ] **Step 4: Commit**

```bash
git add backend/app/workers/tasks.py
git commit -m "feat: workers passam prefeitura_id ao criar registros de resultado"
```

---

## Task 9: Frontend — tipos.ts + client.ts

**Files:**
- Modify: `frontend/src/api/tipos.ts`
- Modify: `frontend/src/api/client.ts`

- [ ] **Step 1: Atualizar tipos.ts**

Em `frontend/src/api/tipos.ts`:

No tipo `Usuario`, adicionar campos:
```typescript
export interface Usuario {
  id: string;
  tenant_id: string;
  email: string;
  nome: string;
  papel: string;
  ativo: boolean;
  criado_em: string;
  superadmin: boolean;          // novo
  prefeitura_id: string | null; // novo
}
```

Adicionar novo tipo:
```typescript
export interface Prefeitura {
  id: string;
  tenant_id: string;
  nome: string;
  cnpj: string;
  ativo: boolean;
  criado_em: string;
}

export interface Tenant {
  id: string;
  nome: string;
  cnpj: string;
  ativo: boolean;
  criado_em: string;
}
```

- [ ] **Step 2: Atualizar client.ts para injetar prefeitura_id**

Em `frontend/src/api/client.ts`, adicionar após `TOKEN_KEY`:

```typescript
const PREFEITURA_KEY = "esocial.prefeitura_id";

export function getPrefeituraId(): string | null {
  return localStorage.getItem(PREFEITURA_KEY);
}

export function setPrefeituraId(id: string | null): void {
  if (id) localStorage.setItem(PREFEITURA_KEY, id);
  else localStorage.removeItem(PREFEITURA_KEY);
}
```

Na função `pedir`, antes de `const resp = ...`, adicionar injeção do `prefeitura_id`:

```typescript
// Injetar prefeitura_id em todas as chamadas (ignorado por endpoints que não usam)
const prefeituraId = getPrefeituraId();
let fullPath = path;
if (prefeituraId && !path.includes("prefeitura_id=")) {
  const sep = path.includes("?") ? "&" : "?";
  fullPath = `${path}${sep}prefeitura_id=${prefeituraId}`;
}
```

Substituir `fetch(path, ...)` por `fetch(fullPath, ...)` e `dispatchMock(path, ...)` por `dispatchMock(fullPath, ...)`.

- [ ] **Step 3: Verificar que o frontend compila**

```bash
cd frontend && npm run build 2>&1 | tail -10
```
Esperado: sem erros de TypeScript.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/api/tipos.ts frontend/src/api/client.ts
git commit -m "feat: tipo Prefeitura e injecao automatica de prefeitura_id no client"
```

---

## Task 10: Frontend — PrefeituraContext + AuthContext

**Files:**
- Create: `frontend/src/auth/PrefeituraContext.tsx`
- Modify: `frontend/src/auth/AuthContext.tsx`
- Modify: `frontend/src/main.tsx`

- [ ] **Step 1: Criar PrefeituraContext.tsx**

```tsx
import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import { apiGet } from "../api/client";
import { getPrefeituraId, setPrefeituraId } from "../api/client";
import type { Prefeitura, Usuario } from "../api/tipos";

interface PrefeituraState {
  prefeituras: Prefeitura[];
  selecionada: Prefeitura | null;
  selecionar: (id: string) => void;
  carregando: boolean;
}

const PrefeituraContext = createContext<PrefeituraState | null>(null);

export function PrefeituraProvider({
  usuario,
  children,
}: {
  usuario: Usuario | null;
  children: ReactNode;
}) {
  const [prefeituras, setPrefeituras] = useState<Prefeitura[]>([]);
  const [selecionada, setSelecionada] = useState<Prefeitura | null>(null);
  const [carregando, setCarregando] = useState(false);

  useEffect(() => {
    if (!usuario) {
      setPrefeituras([]);
      setSelecionada(null);
      return;
    }
    setCarregando(true);
    apiGet<Prefeitura[]>("/api/prefeituras")
      .then((lista) => {
        setPrefeituras(lista);
        // Usuário de prefeitura: usa o próprio prefeitura_id
        if (usuario.prefeitura_id) {
          const propria = lista.find((p) => p.id === usuario.prefeitura_id) ?? null;
          setSelecionada(propria);
          if (propria) setPrefeituraId(propria.id);
          return;
        }
        // Escritório: restaura seleção do localStorage ou auto-seleciona a primeira
        const salvo = getPrefeituraId();
        const encontrada = lista.find((p) => p.id === salvo) ?? lista[0] ?? null;
        setSelecionada(encontrada);
        if (encontrada) setPrefeituraId(encontrada.id);
      })
      .catch(() => setPrefeituras([]))
      .finally(() => setCarregando(false));
  }, [usuario?.id]);

  function selecionar(id: string) {
    const encontrada = prefeituras.find((p) => p.id === id) ?? null;
    setSelecionada(encontrada);
    setPrefeituraId(encontrada?.id ?? null);
  }

  return (
    <PrefeituraContext.Provider value={{ prefeituras, selecionada, selecionar, carregando }}>
      {children}
    </PrefeituraContext.Provider>
  );
}

export function usePrefeitura(): PrefeituraState {
  const ctx = useContext(PrefeituraContext);
  if (!ctx) throw new Error("usePrefeitura precisa estar dentro de PrefeituraProvider");
  return ctx;
}
```

- [ ] **Step 2: Atualizar AuthContext.tsx — limpar prefeitura no logout**

Na função `sair`:
```typescript
import { setPrefeituraId } from "../api/client";

function sair(): void {
  setToken(null);
  setPrefeituraId(null);   // limpar prefeitura selecionada
  setUsuario(null);
  window.location.href = "/login";
}
```

- [ ] **Step 3: Atualizar main.tsx para incluir PrefeituraProvider**

Em `frontend/src/main.tsx`, envolver `App` com `PrefeituraProvider`. Como `PrefeituraProvider` precisa do `usuario`, a forma mais limpa é movê-lo para dentro de `AuthProvider`. Em `AuthContext.tsx`, expor o `usuario` via context e envolver com `PrefeituraProvider`:

No final do `AuthProvider`, antes do `return`:
```tsx
// PrefeituraProvider fica dentro de AuthProvider para acessar o usuario
return (
  <AuthContext.Provider value={{ usuario, carregando, entrar, sair }}>
    <PrefeituraProvider usuario={usuario}>
      {children}
    </PrefeituraProvider>
  </AuthContext.Provider>
);
```

Adicionar import no topo de `AuthContext.tsx`:
```tsx
import { PrefeituraProvider } from "./PrefeituraContext";
```

- [ ] **Step 4: Verificar compilação**

```bash
cd frontend && npm run build 2>&1 | tail -10
```
Esperado: sem erros.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/auth/PrefeituraContext.tsx frontend/src/auth/AuthContext.tsx
git commit -m "feat: PrefeituraContext com selecao persistida em localStorage"
```

---

## Task 11: Frontend — Layout com Seletor de Prefeitura

**Files:**
- Modify: `frontend/src/components/Layout.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/auth/ProtectedRoute.tsx`

- [ ] **Step 1: Atualizar Layout.tsx com seletor de prefeitura**

```tsx
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { usePrefeitura } from "../auth/PrefeituraContext";
import { DEMO_ATIVO } from "../api/mock";

interface ItemNav {
  para: string;
  rotulo: string;
  icone: string;
}

const itens: ItemNav[] = [
  { para: "/dashboard", rotulo: "Dashboard", icone: "📊" },
  { para: "/servidores", rotulo: "Servidores", icone: "👥" },
  { para: "/execucoes/nova", rotulo: "Nova Execução", icone: "▶" },
  { para: "/configuracoes", rotulo: "Configurações", icone: "⚙" },
];

export function Layout() {
  const { usuario, sair } = useAuth();
  const { prefeituras, selecionada, selecionar } = usePrefeitura();
  const ehEscritorio = usuario && !usuario.prefeitura_id;

  return (
    <div className="flex h-screen bg-slate-50">
      <aside className="flex w-64 flex-col border-r border-slate-200 bg-white">
        <div className="border-b px-5 py-4">
          <div className="text-lg font-semibold text-brand-700">Conferência eSocial</div>
          <div className="text-xs text-slate-500">vs Ficha Financeira</div>
        </div>

        {ehEscritorio && prefeituras.length > 0 && (
          <div className="border-b px-3 py-3">
            <label className="mb-1 block text-xs font-medium text-slate-500">Prefeitura</label>
            <select
              value={selecionada?.id ?? ""}
              onChange={(e) => selecionar(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-800 focus:border-brand-500 focus:outline-none"
            >
              {prefeituras.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.nome}
                </option>
              ))}
            </select>
          </div>
        )}

        <nav className="flex-1 space-y-1 px-3 py-4">
          {itens.map((i) => (
            <NavLink
              key={i.para}
              to={i.para}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-brand-50 text-brand-700"
                    : "text-slate-700 hover:bg-slate-100"
                }`
              }
            >
              <span className="w-5 text-center">{i.icone}</span>
              {i.rotulo}
            </NavLink>
          ))}
          {usuario?.superadmin && (
            <NavLink
              to="/admin"
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  isActive ? "bg-brand-50 text-brand-700" : "text-slate-700 hover:bg-slate-100"
                }`
              }
            >
              <span className="w-5 text-center">🔑</span>
              Admin
            </NavLink>
          )}
        </nav>

        <div className="border-t p-4">
          <div className="mb-2 text-sm font-medium text-slate-800">{usuario?.nome}</div>
          <div className="mb-3 text-xs text-slate-500">{usuario?.email}</div>
          <button onClick={sair} className="text-sm text-red-600 hover:underline">
            Sair
          </button>
        </div>
      </aside>
      <main className="flex-1 overflow-y-auto">
        {DEMO_ATIVO && (
          <div className="sticky top-0 z-10 border-b border-amber-300 bg-amber-100 px-6 py-2 text-center text-sm font-medium text-amber-900">
            MODO DEMO — dados fictícios, backend desligado.
          </div>
        )}
        <div className="p-8">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
```

- [ ] **Step 2: Atualizar App.tsx com rota /admin**

```tsx
import { Admin } from "./pages/Admin";

// dentro das Routes, no bloco do Layout:
<Route path="/admin" element={<Admin />} />
```

- [ ] **Step 3: Verificar no browser**

```bash
cd frontend && npm run dev
```
Abrir `http://localhost:5173`, fazer login. Verificar:
- Usuário escritório: seletor de prefeitura aparece no sidebar
- Item "Admin" aparece só para superadmin
- Trocar prefeitura no seletor persiste após reload

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/Layout.tsx frontend/src/App.tsx
git commit -m "feat: seletor de prefeitura no sidebar e link admin para superadmin"
```

---

## Task 12: Frontend — Página Admin (3 abas)

**Files:**
- Create: `frontend/src/pages/Admin.tsx`

- [ ] **Step 1: Criar Admin.tsx**

```tsx
import { useEffect, useState } from "react";
import { apiGet, apiPost, apiPut } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import type { Prefeitura, Tenant, Usuario } from "../api/tipos";
import { Modal } from "../components/Modal";
import { useNavigate } from "react-router-dom";

type Aba = "escritorios" | "prefeituras" | "usuarios";

export function Admin() {
  const { usuario } = useAuth();
  const navigate = useNavigate();
  const [aba, setAba] = useState<Aba>("escritorios");

  useEffect(() => {
    if (!usuario?.superadmin) navigate("/dashboard");
  }, [usuario]);

  return (
    <div>
      <h1 className="mb-6 text-2xl font-bold text-slate-900">Administração do Sistema</h1>

      <div className="mb-6 flex gap-2 border-b border-slate-200">
        {(["escritorios", "prefeituras", "usuarios"] as Aba[]).map((a) => (
          <button
            key={a}
            onClick={() => setAba(a)}
            className={`px-4 py-2 text-sm font-medium capitalize transition-colors ${
              aba === a
                ? "border-b-2 border-brand-600 text-brand-700"
                : "text-slate-500 hover:text-slate-800"
            }`}
          >
            {a === "escritorios" ? "Escritórios" : a === "prefeituras" ? "Prefeituras" : "Usuários"}
          </button>
        ))}
      </div>

      {aba === "escritorios" && <AbaEscritorios />}
      {aba === "prefeituras" && <AbaPrefeituras />}
      {aba === "usuarios" && <AbaUsuarios />}
    </div>
  );
}

// ─── Aba Escritórios ──────────────────────────────────────────────────────

function AbaEscritorios() {
  const [lista, setLista] = useState<Tenant[]>([]);
  const [modalAberto, setModalAberto] = useState(false);
  const [nome, setNome] = useState("");
  const [cnpj, setCnpj] = useState("");
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState("");

  useEffect(() => {
    apiGet<Tenant[]>("/api/admin/escritorios").then(setLista).catch(() => {});
  }, []);

  async function criar() {
    setSalvando(true);
    setErro("");
    try {
      const novo = await apiPost<Tenant>("/api/admin/escritorios", { nome, cnpj });
      setLista((l) => [...l, novo]);
      setModalAberto(false);
      setNome(""); setCnpj("");
    } catch (e: any) {
      setErro(e.detail ?? "Erro ao criar escritório");
    } finally {
      setSalvando(false);
    }
  }

  return (
    <div>
      <div className="mb-4 flex justify-end">
        <button
          onClick={() => setModalAberto(true)}
          className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700"
        >
          + Novo Escritório
        </button>
      </div>

      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b bg-slate-50">
            <th className="px-4 py-2 text-left font-medium text-slate-600">Nome</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">CNPJ</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Status</th>
          </tr>
        </thead>
        <tbody>
          {lista.map((t) => (
            <tr key={t.id} className="border-b hover:bg-slate-50">
              <td className="px-4 py-2">{t.nome}</td>
              <td className="px-4 py-2 font-mono text-xs">{t.cnpj}</td>
              <td className="px-4 py-2">
                <span className={`rounded px-2 py-0.5 text-xs ${t.ativo ? "bg-green-100 text-green-700" : "bg-slate-100 text-slate-500"}`}>
                  {t.ativo ? "Ativo" : "Inativo"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <Modal isOpen={modalAberto} onClose={() => setModalAberto(false)} title="Novo Escritório">
        <div className="space-y-4">
          {erro && <p className="text-sm text-red-600">{erro}</p>}
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Nome</label>
            <input value={nome} onChange={(e) => setNome(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">CNPJ (14 dígitos)</label>
            <input value={cnpj} onChange={(e) => setCnpj(e.target.value)} maxLength={14}
              className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm focus:border-brand-500 focus:outline-none" />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button onClick={() => setModalAberto(false)} className="rounded-md border px-4 py-2 text-sm text-slate-600 hover:bg-slate-50">Cancelar</button>
            <button onClick={criar} disabled={salvando || !nome || !cnpj}
              className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">
              {salvando ? "Salvando..." : "Criar"}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

// ─── Aba Prefeituras ──────────────────────────────────────────────────────

function AbaPrefeituras() {
  const [lista, setLista] = useState<Prefeitura[]>([]);
  const [escritorios, setEscritorios] = useState<Tenant[]>([]);
  const [modalAberto, setModalAberto] = useState(false);
  const [nome, setNome] = useState("");
  const [cnpj, setCnpj] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState("");

  useEffect(() => {
    apiGet<Prefeitura[]>("/api/admin/prefeituras").then(setLista).catch(() => {});
    apiGet<Tenant[]>("/api/admin/escritorios").then(setEscritorios).catch(() => {});
  }, []);

  const nomeEscritorio = (id: string) => escritorios.find((e) => e.id === id)?.nome ?? id;

  async function criar() {
    setSalvando(true);
    setErro("");
    try {
      const nova = await apiPost<Prefeitura>("/api/admin/prefeituras", { nome, cnpj, tenant_id: tenantId });
      setLista((l) => [...l, nova]);
      setModalAberto(false);
      setNome(""); setCnpj(""); setTenantId("");
    } catch (e: any) {
      setErro(e.detail ?? "Erro ao criar prefeitura");
    } finally {
      setSalvando(false);
    }
  }

  return (
    <div>
      <div className="mb-4 flex justify-end">
        <button onClick={() => setModalAberto(true)}
          className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">
          + Nova Prefeitura
        </button>
      </div>

      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b bg-slate-50">
            <th className="px-4 py-2 text-left font-medium text-slate-600">Nome</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">CNPJ</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Escritório</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Status</th>
          </tr>
        </thead>
        <tbody>
          {lista.map((p) => (
            <tr key={p.id} className="border-b hover:bg-slate-50">
              <td className="px-4 py-2">{p.nome}</td>
              <td className="px-4 py-2 font-mono text-xs">{p.cnpj}</td>
              <td className="px-4 py-2 text-xs text-slate-500">{nomeEscritorio(p.tenant_id)}</td>
              <td className="px-4 py-2">
                <span className={`rounded px-2 py-0.5 text-xs ${p.ativo ? "bg-green-100 text-green-700" : "bg-slate-100 text-slate-500"}`}>
                  {p.ativo ? "Ativa" : "Inativa"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <Modal isOpen={modalAberto} onClose={() => setModalAberto(false)} title="Nova Prefeitura">
        <div className="space-y-4">
          {erro && <p className="text-sm text-red-600">{erro}</p>}
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Escritório</label>
            <select value={tenantId} onChange={(e) => setTenantId(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none">
              <option value="">Selecionar...</option>
              {escritorios.map((e) => <option key={e.id} value={e.id}>{e.nome}</option>)}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Nome da Prefeitura</label>
            <input value={nome} onChange={(e) => setNome(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">CNPJ (14 dígitos)</label>
            <input value={cnpj} onChange={(e) => setCnpj(e.target.value)} maxLength={14}
              className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm focus:border-brand-500 focus:outline-none" />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button onClick={() => setModalAberto(false)} className="rounded-md border px-4 py-2 text-sm text-slate-600 hover:bg-slate-50">Cancelar</button>
            <button onClick={criar} disabled={salvando || !nome || !cnpj || !tenantId}
              className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">
              {salvando ? "Salvando..." : "Criar"}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

// ─── Aba Usuários ─────────────────────────────────────────────────────────

function AbaUsuarios() {
  const [lista, setLista] = useState<Usuario[]>([]);
  const [escritorios, setEscritorios] = useState<Tenant[]>([]);
  const [prefeituras, setPrefeituras] = useState<Prefeitura[]>([]);
  const [modalAberto, setModalAberto] = useState(false);
  const [email, setEmail] = useState("");
  const [nome, setNome] = useState("");
  const [senha, setSenha] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [prefeituraId, setPrefeituraIdLocal] = useState("");
  const [papel, setPapel] = useState("contador");
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState("");

  useEffect(() => {
    apiGet<Usuario[]>("/api/admin/usuarios").then(setLista).catch(() => {});
    apiGet<Tenant[]>("/api/admin/escritorios").then(setEscritorios).catch(() => {});
    apiGet<Prefeitura[]>("/api/admin/prefeituras").then(setPrefeituras).catch(() => {});
  }, []);

  const prefeiturasFiltradas = prefeituras.filter((p) => !tenantId || p.tenant_id === tenantId);
  const nomeEscritorio = (id: string) => escritorios.find((e) => e.id === id)?.nome ?? "—";
  const nomePrefeitura = (id: string | null) =>
    id ? (prefeituras.find((p) => p.id === id)?.nome ?? id) : "Escritório (todas)";

  async function criar() {
    setSalvando(true);
    setErro("");
    try {
      const novo = await apiPost<Usuario>("/api/admin/usuarios", {
        email,
        nome,
        senha,
        tenant_id: tenantId,
        prefeitura_id: prefeituraId || null,
        papel,
      });
      setLista((l) => [...l, novo]);
      setModalAberto(false);
      setEmail(""); setNome(""); setSenha(""); setTenantId(""); setPrefeituraIdLocal(""); setPapel("contador");
    } catch (e: any) {
      setErro(e.detail ?? "Erro ao criar usuário");
    } finally {
      setSalvando(false);
    }
  }

  return (
    <div>
      <div className="mb-4 flex justify-end">
        <button onClick={() => setModalAberto(true)}
          className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">
          + Novo Usuário
        </button>
      </div>

      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b bg-slate-50">
            <th className="px-4 py-2 text-left font-medium text-slate-600">Nome</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">E-mail</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Escritório</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Acesso</th>
            <th className="px-4 py-2 text-left font-medium text-slate-600">Status</th>
          </tr>
        </thead>
        <tbody>
          {lista.map((u) => (
            <tr key={u.id} className="border-b hover:bg-slate-50">
              <td className="px-4 py-2">{u.nome}</td>
              <td className="px-4 py-2 text-xs text-slate-600">{u.email}</td>
              <td className="px-4 py-2 text-xs text-slate-500">{nomeEscritorio(u.tenant_id)}</td>
              <td className="px-4 py-2 text-xs">{nomePrefeitura(u.prefeitura_id)}</td>
              <td className="px-4 py-2">
                <span className={`rounded px-2 py-0.5 text-xs ${u.ativo ? "bg-green-100 text-green-700" : "bg-slate-100 text-slate-500"}`}>
                  {u.ativo ? "Ativo" : "Inativo"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <Modal isOpen={modalAberto} onClose={() => setModalAberto(false)} title="Novo Usuário">
        <div className="space-y-4">
          {erro && <p className="text-sm text-red-600">{erro}</p>}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">Nome</label>
              <input value={nome} onChange={(e) => setNome(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
            </div>
            <div>
              <label className="mb-1 block text-sm font-medium text-slate-700">E-mail</label>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Senha inicial</label>
            <input type="password" value={senha} onChange={(e) => setSenha(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Escritório</label>
            <select value={tenantId} onChange={(e) => { setTenantId(e.target.value); setPrefeituraIdLocal(""); }}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none">
              <option value="">Selecionar...</option>
              {escritorios.map((e) => <option key={e.id} value={e.id}>{e.nome}</option>)}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">
              Prefeitura (deixe em branco para acesso a todas)
            </label>
            <select value={prefeituraId} onChange={(e) => setPrefeituraIdLocal(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none">
              <option value="">— Acesso a todas as prefeituras do escritório —</option>
              {prefeiturasFiltradas.map((p) => <option key={p.id} value={p.id}>{p.nome}</option>)}
            </select>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button onClick={() => setModalAberto(false)} className="rounded-md border px-4 py-2 text-sm text-slate-600 hover:bg-slate-50">Cancelar</button>
            <button onClick={criar} disabled={salvando || !nome || !email || !senha || !tenantId}
              className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">
              {salvando ? "Salvando..." : "Criar"}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
```

- [ ] **Step 2: Verificar no browser**

```bash
cd frontend && npm run dev
```
Logar como `admin@exemplo.com`. Verificar:
- Item "Admin" aparece na sidebar
- Aba Escritórios: lista e modal de criação funcionam
- Aba Prefeituras: lista escritórios no dropdown do modal
- Aba Usuários: lista e criação com seletor de prefeitura

- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/Admin.tsx
git commit -m "feat: pagina Admin com 3 abas (escritorios, prefeituras, usuarios)"
```

---

## Task 13: Auditoria de Segurança

**Files:**
- Modify: `backend/app/main.py` (CORS já corrigido na Task 4)
- Modify: `backend/app/routers/uploads.py` (validação MIME)
- Modify: `backend/app/routers/auth.py` (rate limiting)

- [ ] **Step 1: Validar MIME type e tamanho no upload de PDF**

Em `backend/app/routers/uploads.py`, no endpoint de upload, adicionar antes de salvar:

```python
import magic  # python-magic já está no requirements? Se não, usar mimetypes como fallback

TAMANHO_MAXIMO_BYTES = 50 * 1024 * 1024  # 50 MB

# Ler primeiros bytes para verificar magic number
cabecalho = await arquivo.read(8)
await arquivo.seek(0)

# PDF começa com %PDF
if not cabecalho.startswith(b"%PDF"):
    raise HTTPException(415, "Apenas arquivos PDF sao aceitos")

tamanho = arquivo.size or 0
if tamanho > TAMANHO_MAXIMO_BYTES:
    raise HTTPException(413, "Arquivo excede 50 MB")

# Sanitizar nome do arquivo (sem path traversal)
import os
nome_seguro = os.path.basename(arquivo.filename or "upload.pdf")
if not nome_seguro.endswith(".pdf"):
    nome_seguro += ".pdf"
```

- [ ] **Step 2: Verificar logs — nenhum campo sensível**

```bash
grep -rn "cookie\|pfx\|senha\|fernet\|secret" backend/app/ \
  --include="*.py" | grep "logger\." | grep -v "test_"
```
Esperado: zero resultados (nenhum `logger.xxx` com esses termos).

- [ ] **Step 3: Verificar SECRET_KEY e FERNET_KEY não têm defaults inseguros**

Em `backend/app/config.py`:
```bash
grep -n "troque-me\|changeme\|secret\|default" backend/app/config.py
```
Se houver valor default inseguro para `SECRET_KEY`, alterar para:
```python
class Settings(BaseSettings):
    secret_key: str  # sem default — obriga variável de ambiente
    fernet_key: str  # sem default
```
(Isso faz o app falhar no start se não tiver as vars configuradas — comportamento correto em produção.)

- [ ] **Step 4: Verificar queries de tenant_id + prefeitura_id**

```bash
grep -rn "db.query" backend/app/routers/ --include="*.py" | grep -v "tenant_id\|prefeitura_id\|admin\|auth\|prefeituras.py"
```
Esperado: zero resultados (toda query de dado filtra por um dos dois). Corrigir qualquer que aparecer.

- [ ] **Step 5: Verificar CORS em main.py**

```bash
grep -A5 "CORSMiddleware" backend/app/main.py
```
Confirmar que `allow_origins` não é `["*"]` (corrigido na Task 4).

- [ ] **Step 6: Atualizar requirements.txt se adicionou python-magic**

Se `python-magic` foi adicionado:
```bash
docker-compose exec backend pip freeze | grep magic
```
Adicionar ao `backend/requirements.txt` se necessário.

- [ ] **Step 7: Commit**

```bash
git add backend/app/routers/uploads.py backend/app/main.py backend/app/config.py
git commit -m "security: validacao MIME no upload, CORS restrito, config sem defaults inseguros"
```

---

## Task 14: docker-compose.prod.yml + nginx SSL

**Files:**
- Create: `docker-compose.prod.yml`
- Modify: `nginx/nginx.conf`

- [ ] **Step 1: Criar docker-compose.prod.yml**

```yaml
# Usado na VM1 (app). PostgreSQL fica na VM2 — DATABASE_URL no .env.
services:
  redis:
    image: redis:7-alpine
    container_name: esocial_redis
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10

  backend:
    build: ./backend
    container_name: esocial_backend
    restart: unless-stopped
    depends_on:
      redis:
        condition: service_healthy
    environment:
      DATABASE_URL: ${DATABASE_URL}
      REDIS_URL: ${REDIS_URL:-redis://redis:6379/0}
      SECRET_KEY: ${SECRET_KEY}
      FERNET_KEY: ${FERNET_KEY}
      ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}
      UPLOADS_DIR: /app/data/uploads
      HARS_DIR: /app/data/hars
    volumes:
      - uploads_data:/app/data/uploads
      - hars_data:/app/data/hars
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000

  worker:
    build: ./backend
    container_name: esocial_worker
    restart: unless-stopped
    depends_on:
      redis:
        condition: service_healthy
    environment:
      DATABASE_URL: ${DATABASE_URL}
      REDIS_URL: ${REDIS_URL:-redis://redis:6379/0}
      SECRET_KEY: ${SECRET_KEY}
      FERNET_KEY: ${FERNET_KEY}
      ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}
      UPLOADS_DIR: /app/data/uploads
      HARS_DIR: /app/data/hars
    volumes:
      - uploads_data:/app/data/uploads
      - hars_data:/app/data/hars
    command: celery -A app.workers.celery_app worker --loglevel=info -Q conferencia

  frontend:
    build: ./frontend
    container_name: esocial_frontend
    restart: unless-stopped

  nginx:
    build: ./nginx
    container_name: esocial_nginx
    restart: unless-stopped
    depends_on:
      - backend
      - frontend
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - /etc/letsencrypt:/etc/letsencrypt:ro
      - /var/www/certbot:/var/www/certbot:ro

volumes:
  uploads_data:
  hars_data:
```

- [ ] **Step 2: Atualizar nginx/nginx.conf com HTTPS**

```nginx
server {
    listen 80;
    server_name ferramentaesocial.com.br www.ferramentaesocial.com.br;

    # Desafio ACME do Certbot
    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }

    # Redirecionar todo o resto para HTTPS
    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl;
    server_name ferramentaesocial.com.br www.ferramentaesocial.com.br;

    ssl_certificate /etc/letsencrypt/live/ferramentaesocial.com.br/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/ferramentaesocial.com.br/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;

    # Frontend
    location / {
        proxy_pass http://frontend:80;
        proxy_set_header Host $host;
    }

    # API
    location /api/ {
        proxy_pass http://backend:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        client_max_body_size 51M;
    }
}
```

- [ ] **Step 3: Commit**

```bash
git add docker-compose.prod.yml nginx/nginx.conf
git commit -m "infra: docker-compose.prod sem postgres e nginx com HTTPS/SSL"
```

---

## Task 15: Guia de Deploy nas 2 VMs

**Files:**
- Create: `docs/guia-deploy.md`

- [ ] **Step 1: Criar guia-deploy.md**

```markdown
# Guia de Deploy — ferramentaesocial.com.br

## Pré-requisitos

- VM1 (App): Ubuntu 22.04 LTS, mínimo 2 vCPU / 4 GB RAM, IP público fixo
- VM2 (Banco): Ubuntu 22.04 LTS, mínimo 2 vCPU / 4 GB RAM, mesma rede privada que VM1
- Domínio `ferramentaesocial.com.br` apontando para o IP público da VM1 (registro A no DNS)
- Conta GitHub com acesso ao repositório privado

---

## 1. Configurar VM2 — PostgreSQL

```bash
# Na VM2
sudo apt update && sudo apt install -y postgresql-16

# Criar banco e usuário
sudo -u postgres psql <<EOF
CREATE USER esocial WITH PASSWORD 'SENHA_FORTE_AQUI';
CREATE DATABASE esocial_conf OWNER esocial;
EOF

# Liberar conexão da VM1
echo "host esocial_conf esocial IP_PRIVADO_VM1/32 md5" \
  | sudo tee -a /etc/postgresql/16/main/pg_hba.conf

# Ouvir em todas as interfaces (ou só na privada)
sudo sed -i "s/#listen_addresses = 'localhost'/listen_addresses = '*'/" \
  /etc/postgresql/16/main/postgresql.conf

sudo systemctl restart postgresql

# Firewall: liberar 5432 só para VM1
sudo ufw allow from IP_PRIVADO_VM1 to any port 5432
sudo ufw enable
```

---

## 2. Configurar VM1 — Docker + App

```bash
# Instalar Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER

# Instalar Certbot (no host, não no container)
sudo snap install --classic certbot
sudo ln -s /snap/bin/certbot /usr/bin/certbot

# Clonar repositório
git clone https://github.com/SEU_USUARIO/ferramentaesocial.git /srv/esocial
cd /srv/esocial
```

---

## 3. Criar arquivo .env na VM1

```bash
cat > /srv/esocial/.env <<EOF
DATABASE_URL=postgresql+psycopg2://esocial:SENHA_FORTE_AQUI@IP_PRIVADO_VM2:5432/esocial_conf
REDIS_URL=redis://redis:6379/0
SECRET_KEY=$(openssl rand -hex 32)
FERNET_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
ANTHROPIC_API_KEY=sk-ant-...
EOF
```

---

## 4. Obter certificado SSL (antes de subir nginx com HTTPS)

```bash
# Subir apenas nginx na porta 80 temporariamente para validar o domínio
cd /srv/esocial
docker compose -f docker-compose.prod.yml up -d nginx

# Obter certificado
sudo certbot certonly --webroot -w /var/www/certbot \
  -d ferramentaesocial.com.br -d www.ferramentaesocial.com.br \
  --email seu@email.com --agree-tos --non-interactive

# Parar nginx temporário
docker compose -f docker-compose.prod.yml stop nginx
```

---

## 5. Subir a aplicação completa

```bash
cd /srv/esocial

# Build e subir
docker compose -f docker-compose.prod.yml up -d --build

# Rodar migrações (incluindo 0004_prefeituras)
docker compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Criar superadmin (trocar email/senha antes)
docker compose -f docker-compose.prod.yml exec backend \
  python -m scripts.criar_usuario \
  --nome-tenant "Sistema" \
  --cnpj-tenant 00000000000191 \
  --email admin@ferramentaesocial.com.br \
  --senha SENHA_ADMIN_FORTE \
  --nome "Administrador" \
  --superadmin

# Promover superadmin se o usuario já existe
docker compose -f docker-compose.prod.yml exec backend python -c "
from app.database import SessionLocal
from app.models import Usuario
with SessionLocal() as db:
    u = db.query(Usuario).filter(Usuario.email == 'admin@ferramentaesocial.com.br').first()
    if u:
        u.superadmin = True
        db.commit()
        print('OK')
"
```

---

## 6. Deploy de atualizações

```bash
cd /srv/esocial
git pull origin main
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec backend alembic upgrade head
```

---

## 7. Renovação automática do certificado SSL

```bash
# Adicionar ao crontab (sudo crontab -e)
0 3 * * * certbot renew --quiet && docker compose -f /srv/esocial/docker-compose.prod.yml restart nginx
```

---

## 8. Backup do banco (VM2)

```bash
# Adicionar ao crontab da VM2 (sudo crontab -e)
0 2 * * * pg_dump -U esocial esocial_conf | gzip > /backups/esocial_$(date +\%Y\%m\%d).sql.gz
# Manter últimos 7 dias
0 3 * * * find /backups -name "esocial_*.sql.gz" -mtime +7 -delete

# Criar pasta
sudo mkdir -p /backups
```
```

- [ ] **Step 2: Criar .gitignore adequado**

Verificar que `.gitignore` tem as entradas corretas:
```bash
grep -E "\.env|\.pfx|\.har|\.venv|/data" .gitignore
```
Se não estiverem, adicionar ao `.gitignore`:
```
.env
*.pfx
fluxo.har
scraper_web/minerva.pfx
.venv/
backend/.venv/
data/
```

- [ ] **Step 3: Commit**

```bash
git add docs/guia-deploy.md .gitignore
git commit -m "docs: guia de deploy 2 VMs com PostgreSQL separado, SSL e backup"
```

---

## Self-Review

### Cobertura do spec

| Requisito do spec | Task |
|-------------------|------|
| Tabela `prefeituras` + migração | Task 1 |
| Campos em tabelas existentes | Task 1 |
| Schemas PrefeituraOut, TenantOut, UsuarioAdminCreate | Task 2 |
| `get_prefeitura_atual`, `get_superadmin` | Task 3 |
| JWT com `superadmin` | Task 3 |
| `GET /api/prefeituras` | Task 4 |
| `GET/POST/PATCH /api/admin/escritorios` | Task 4 |
| `GET/POST/PATCH /api/admin/prefeituras` | Task 4 |
| `GET/POST/PATCH /api/admin/usuarios` | Task 4 |
| Registrar routers + CORS fix | Task 4 |
| `--superadmin` em criar_usuario.py | Task 4 |
| Router servidores com prefeitura_id | Task 5 |
| Router execuções com prefeitura_id | Task 6 |
| Routers uploads/configs/relatorios | Task 7 |
| Workers com prefeitura_id | Task 8 |
| Frontend tipos + client injeção | Task 9 |
| PrefeituraContext + AuthContext | Task 10 |
| Layout seletor + App rota /admin | Task 11 |
| Página Admin 3 abas | Task 12 |
| Auditoria segurança | Task 13 |
| docker-compose.prod.yml | Task 14 |
| nginx SSL | Task 14 |
| Guia deploy 2 VMs | Task 15 |

Todos os requisitos cobertos. ✓
```

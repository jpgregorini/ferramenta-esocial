# Design: Gestão de Usuários, Multi-Prefeitura, Deploy e Segurança

**Data:** 2026-05-04
**Status:** aprovado pelo usuário

---

## 1. Contexto

O sistema de Conferência eSocial vs Ficha Financeira opera como SaaS multi-tenant. Até agora o modelo assume `Tenant = 1 prefeitura`. Este spec define as mudanças para suportar:

1. Superadmin global com tela de gestão de escritórios, prefeituras e usuários
2. Escritório de contabilidade gerenciando múltiplas prefeituras (seletor no sidebar)
3. Prefeitura com acesso completo restrito aos próprios dados
4. Deploy em 2 VMs com domínio próprio
5. Auditoria e correções de segurança

---

## 2. Papéis de Usuário

| Papel | `superadmin` | `prefeitura_id` | Acesso |
|-------|-------------|-----------------|--------|
| Superadmin | `True` | null | Tudo — cria escritórios, prefeituras, usuários |
| Escritório | `False` | null | Todas as prefeituras do próprio tenant (seletor no sidebar) |
| Prefeitura | `False` | UUID | Apenas os dados da própria prefeitura (sem seletor) |

O campo `papel` existente (`"contador"` etc.) é mantido para compatibilidade. A autorização passa a depender de `superadmin` (flag) e `prefeitura_id` (scope).

---

## 3. Modelo de Dados

### 3.1 Nova tabela `prefeituras`

```sql
CREATE TABLE prefeituras (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    nome        VARCHAR(200) NOT NULL,
    cnpj        VARCHAR(14) NOT NULL,
    ativo       BOOLEAN NOT NULL DEFAULT TRUE,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, cnpj)
);
```

`Tenant` passa a representar o **escritório de contabilidade** (ou uma organização standalone). A `Prefeitura` é a entidade cliente gerenciada por esse escritório.

### 3.2 Alterações em tabelas existentes

| Tabela | Nova coluna | Tipo | Null? |
|--------|-------------|------|-------|
| `usuarios` | `superadmin` | Boolean | NOT NULL default False |
| `usuarios` | `prefeitura_id` | UUID FK → prefeituras | nullable |
| `certificados` | `prefeitura_id` | UUID FK → prefeituras | nullable (retrocompat) |
| `servidores` | `prefeitura_id` | UUID FK → prefeituras | NOT NULL |
| `execucoes` | `prefeitura_id` | UUID FK → prefeituras | NOT NULL |
| `cache_xml` | `prefeitura_id` | UUID FK → prefeituras | NOT NULL |
| `registros_ficha` | `prefeitura_id` | UUID FK → prefeituras | NOT NULL |
| `resultados` | `prefeitura_id` | UUID FK → prefeituras | NOT NULL |
| `divergencias` | `prefeitura_id` | UUID FK → prefeituras | NOT NULL |
| `configuracoes` | `prefeitura_id` | UUID FK → prefeituras | NOT NULL |
| `uploads` | `prefeitura_id` | UUID FK → prefeituras | NOT NULL |

`tenant_id` permanece em todas as tabelas — não é removido. Serve para queries cross-prefeitura do escritório.

### 3.3 Migração Alembic

Arquivo: `backend/alembic/versions/0004_prefeituras.py`

Estratégia:
1. Criar tabela `prefeituras`
2. Adicionar todas as colunas `prefeitura_id` como **nullable** (permite rodar a migration sem travar o banco)
3. Popula inline na migration: para cada `Tenant` existente, cria uma `Prefeitura` usando o `cnpj_prefeitura` + `nome_prefeitura` do primeiro `Certificado` do tenant (fallback: `cnpj = tenant.cnpj`, `nome = tenant.nome`)
4. Preenche todos os `prefeitura_id` nulos usando a prefeitura recém-criada de cada tenant
5. Adiciona constraint `NOT NULL` nas colunas que o modelo define como obrigatórias (`servidores`, `execucoes`, `cache_xml`, `registros_ficha`, `resultados`, `divergencias`, `configuracoes`, `uploads`)

---

## 4. Backend

### 4.1 `backend/app/models.py`

Adicionar classe `Prefeitura` e os campos listados na seção 3.2.

### 4.2 `backend/app/deps.py`

**Nova dependência `get_prefeitura_atual`:**

```python
def get_prefeitura_atual(
    prefeitura_id: uuid.UUID | None = Query(None),
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
) -> Prefeitura:
    # Usuário de prefeitura: escopo fixo, ignora query param
    if usuario.prefeitura_id:
        prefeitura = db.get(Prefeitura, usuario.prefeitura_id)
        if not prefeitura or not prefeitura.ativo:
            raise HTTPException(403, "Prefeitura inativa")
        return prefeitura
    # Usuário de escritório: prefeitura_id obrigatório, deve pertencer ao tenant
    if not prefeitura_id:
        raise HTTPException(400, "prefeitura_id obrigatorio para usuario de escritorio")
    prefeitura = db.query(Prefeitura).filter(
        Prefeitura.id == prefeitura_id,
        Prefeitura.tenant_id == usuario.tenant_id,
        Prefeitura.ativo.is_(True),
    ).first()
    if not prefeitura:
        raise HTTPException(404, "Prefeitura nao encontrada ou sem acesso")
    return prefeitura
```

**Nova dependência `get_superadmin`:**

```python
def get_superadmin(usuario: Usuario = Depends(get_usuario_atual)) -> Usuario:
    if not usuario.superadmin:
        raise HTTPException(403, "Acesso restrito ao administrador do sistema")
    return usuario
```

### 4.3 `backend/app/auth.py`

`gerar_token` inclui `superadmin` no payload JWT:
```python
{"sub": str(usuario.id), "tenant_id": str(usuario.tenant_id), "superadmin": usuario.superadmin}
```

### 4.4 Novo router `backend/app/routers/admin.py`

Prefixo `/api/admin`. Todas as rotas dependem de `get_superadmin`.

| Método | Rota | Ação |
|--------|------|------|
| GET | `/api/admin/escritorios` | Lista todos os tenants |
| POST | `/api/admin/escritorios` | Cria tenant + usuário inicial |
| PATCH | `/api/admin/escritorios/{id}` | Edita nome/ativo |
| DELETE | `/api/admin/escritorios/{id}` | Desativa (soft delete) |
| GET | `/api/admin/prefeituras` | Lista todas as prefeituras (com filtro `?tenant_id=`) |
| POST | `/api/admin/prefeituras` | Cria prefeitura dentro de um tenant |
| PATCH | `/api/admin/prefeituras/{id}` | Edita nome/ativo |
| GET | `/api/admin/usuarios` | Lista usuários (com filtros `?tenant_id=` `?prefeitura_id=`) |
| POST | `/api/admin/usuarios` | Cria usuário (escritório ou prefeitura) |
| PATCH | `/api/admin/usuarios/{id}` | Edita nome/papel/ativo/reset senha |

### 4.5 Novo router `backend/app/routers/prefeituras.py`

Prefixo `/api/prefeituras`. Acessível por qualquer usuário autenticado (escritório ou prefeitura).

| Método | Rota | Ação |
|--------|------|------|
| GET | `/api/prefeituras` | Lista prefeituras do tenant do usuário logado (escritório vê todas; prefeitura vê só a sua) |

Usado pelo `PrefeituraContext` do frontend para popular o seletor de prefeituras no sidebar.

### 4.6 Routers existentes

Todos os endpoints de servidores, execuções, uploads, configurações, relatórios e cache passam a:
- Depender de `get_prefeitura_atual` além de `get_tenant_atual`
- Filtrar por `prefeitura_id` em todas as queries (`.filter(Modelo.prefeitura_id == prefeitura.id)`)
- Preencher `prefeitura_id` ao criar registros

---

## 5. Frontend

### 5.1 Novo tipo `Prefeitura` em `api/tipos.ts`

```typescript
export interface Prefeitura {
  id: string;
  tenant_id: string;
  nome: string;
  cnpj: string;
  ativo: boolean;
  criado_em: string;
}
```

`Usuario` ganha campos: `superadmin: boolean` e `prefeitura_id: string | null`.

### 5.2 Novo `PrefeituraContext`

Arquivo: `frontend/src/auth/PrefeituraContext.tsx`

- Busca lista de prefeituras via `GET /api/prefeituras` (endpoint não-admin; escritório recebe todas do seu tenant, prefeitura recebe só a sua)
- Persiste `prefeitura_selecionada_id` em `localStorage` (chave `esocial_prefeitura_id`)
- Exporta `usePrefeitura()` hook

### 5.3 `api/client.ts`

Funções `apiGet`, `apiPost`, `apiPut`, `apiDelete` injetam automaticamente `?prefeitura_id=...` quando `PrefeituraContext` tem uma selecionada.

### 5.4 `Layout.tsx`

Seletor de prefeitura na sidebar, abaixo do título, visível apenas quando `!usuario.prefeitura_id` (escritório):

```
┌─────────────────────────────┐
│ Conferência eSocial         │
│ vs Ficha Financeira         │
├─────────────────────────────┤
│ 🏛  [Pref. de Campinas  ▾] │
├─────────────────────────────┤
│ 📊 Dashboard                │
│ 👥 Servidores               │
│ ▶  Nova Execução            │
│ ⚙  Configurações           │
│ 🔑 Admin          ← só superadmin
└─────────────────────────────┘
```

### 5.5 Nova página `Admin.tsx`

Rota: `/admin`. Acessível apenas quando `usuario.superadmin === true` (verificado em `ProtectedRoute`).

Três abas:
- **Escritórios** — tabela com nome, CNPJ, status + modal criar/editar
- **Prefeituras** — tabela com nome, CNPJ, escritório, status + modal criar/editar. Dropdown de escritório para vincular.
- **Usuários** — tabela com nome, e-mail, tipo, escritório/prefeitura + modal criar/editar/resetar senha

### 5.6 `App.tsx`

Adicionar rota `/admin` com guard `superadmin`.

---

## 6. Deploy — 2 VMs + GitHub + Domínio

### 6.1 Estrutura das VMs

**VM1 — Aplicação** (`ferramentaesocial.com.br`)
- Serviços Docker: `nginx`, `frontend`, `backend`, `worker`, `redis`
- Portas públicas: 80 e 443
- `DATABASE_URL` aponta para IP privado da VM2

**VM2 — Banco de Dados**
- PostgreSQL 16 (host direto ou container)
- Porta 5432 aberta apenas para o IP da VM1 (firewall)
- Backup: `pg_dump` via cron diário, retenção 7 dias

### 6.2 `docker-compose.prod.yml`

Variante sem o serviço `postgres` (que fica na VM2). Usado na VM1:
```yaml
# Remove serviço postgres; DATABASE_URL aponta para VM2
```

### 6.3 GitHub

- Repo privado: `ferramentaesocial`
- `.gitignore` adiciona: `.env`, `*.pfx`, `fluxo.har`, `scraper_web/minerva.pfx`, `data/`, `.venv/`
- Deploy: `git pull` + `docker-compose -f docker-compose.prod.yml up -d --build`

### 6.4 SSL e Domínio

- DNS: registro A `ferramentaesocial.com.br` → IP público VM1
- Certbot no host da VM1: `certbot --nginx -d ferramentaesocial.com.br`
- `nginx/nginx.conf` atualizado com bloco HTTPS e redirect 80→443

---

## 7. Auditoria de Segurança

Varredura sistemática com correções inline nas seguintes áreas:

| # | Área | Verificação |
|---|------|-------------|
| 1 | Isolamento | Toda query tem `tenant_id` + `prefeitura_id` no WHERE |
| 2 | JWT | `SECRET_KEY` do `.env`; expiração configurada; `superadmin` no payload não eleva privilege sem re-check no banco |
| 3 | Fernet | Chave só em env var; nunca logada; cookie apagado pós-execução |
| 4 | Upload PDF | Validação MIME type + tamanho máximo + sem path traversal no nome |
| 5 | Brute force | Rate limiting em `POST /api/auth/login` |
| 6 | CORS | Origens explícitas no `main.py` (não `*`) |
| 7 | Logs | Nenhum campo sensível em qualquer nível de log |
| 8 | Dependências | `pip list --outdated` — atualizar libs com CVEs conhecidos |

---

## 8. Ordem de Implementação

1. **Migration + models** — tabela `prefeituras`, colunas novas (base para tudo)
2. **Backend deps + auth** — `get_prefeitura_atual`, `get_superadmin`, JWT com `superadmin`
3. **Router `/api/prefeituras`** — endpoint de listagem para o frontend
4. **Router `/api/admin`** — CRUD de escritórios, prefeituras, usuários
5. **Atualizar routers existentes** — adicionar `prefeitura_id` em todas as queries
6. **Frontend tipos + PrefeituraContext** — base para telas
7. **Layout — seletor de prefeitura** — sidebar atualizado
8. **Página Admin** — tela de gestão (3 abas)
9. **Auditoria de segurança** — varredura e correções
10. **docker-compose.prod.yml** — variante sem postgres
11. **nginx.conf SSL** — bloco HTTPS + Let's Encrypt
12. **Guia de deploy** — documento passo a passo para as 2 VMs

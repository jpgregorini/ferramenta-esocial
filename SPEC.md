# SPEC.md — Sistema de Conferência eSocial vs Ficha Financeira

Versão: 2.0 (arquitetura final confirmada em produção)
Data: Abril 2026

---

## 1. Visão Geral

Sistema SaaS multi-tenant para escritórios de contabilidade que atendem prefeituras brasileiras. Automatiza a conferência entre os XMLs do evento **S-5002 (evtIrrfBenef)** baixados da API oficial do eSocial e as fichas financeiras da folha de pagamento municipal (PDF).

O sistema identifica divergências campo a campo entre os valores declarados ao eSocial e os valores registrados na folha, gerando relatórios que o contador usa para corrigi-las antes do fechamento fiscal.

**Usuários-alvo:** contadores e assistentes contábeis de escritórios que atendem prefeituras.
**Modelo comercial:** assinatura mensal por prefeitura atendida (tenant).

---

## 2. Stack Tecnológica

### Backend
- Python 3.12
- FastAPI — API REST
- Celery + Redis — fila de tarefas assíncronas
- PostgreSQL — banco principal (tabelas únicas com tenant_id)
- SQLAlchemy 2.x + Alembic — ORM e migrações
- lxml — parsing de XML
- pdfplumber + PyMuPDF — extração de texto de PDF
- pandas — lógica de confronto tabular
- cryptography + signxml — certificado A1 e assinatura XMLDSig RSA-SHA256
- requests — chamadas HTTP com TLS mútuo (mTLS)
- Anthropic SDK (claude-sonnet-4-5) — fallback para PDFs com layout não reconhecido, via Batch API

### Frontend
- Next.js 14 (App Router)
- TypeScript
- Tailwind CSS
- React Query — estado assíncrono e polling

### Infraestrutura
- Hetzner VPS (Ubuntu 24)
- Docker Compose — orquestração
- Nginx — reverse proxy

---

## 3. Estrutura de Pastas

```
esocial-conferencia/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── auth.py
│   │   ├── deps.py
│   │   ├── routers/
│   │   │   ├── auth.py
│   │   │   ├── servidores.py
│   │   │   ├── execucoes.py
│   │   │   ├── relatorios.py
│   │   │   └── configuracoes.py
│   │   ├── services/
│   │   │   ├── esocial/
│   │   │   │   └── api_soap.py     
│   │   │   ├── parsers/
│   │   │   │   ├── base.py
│   │   │   │   ├── betha_v1.py
│   │   │   │   └── ia_fallback.py
│   │   │   ├── confronto.py
│   │   │   └── certificado.py
│   │   └── workers/
│   │       ├── celery_app.py
│   │       └── tasks.py
│   ├── alembic/
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   └── lib/
│   └── package.json
├── api_soap.py                      
├── docker-compose.yml
└── .env.example
```

---

## 4. Schema do Banco de Dados

```sql
-- Tenants (escritórios de contabilidade)
CREATE TABLE tenants (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome        VARCHAR(200) NOT NULL,
    cnpj        VARCHAR(14) UNIQUE NOT NULL,
    ativo       BOOLEAN DEFAULT TRUE,
    criado_em   TIMESTAMPTZ DEFAULT NOW()
);

-- Usuários
CREATE TABLE usuarios (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID REFERENCES tenants(id) ON DELETE CASCADE,
    email         VARCHAR(200) UNIQUE NOT NULL,
    senha_hash    VARCHAR(200) NOT NULL,
    nome          VARCHAR(200) NOT NULL,
    papel         VARCHAR(20) NOT NULL DEFAULT 'contador',
    ativo         BOOLEAN DEFAULT TRUE,
    criado_em     TIMESTAMPTZ DEFAULT NOW()
);

-- Certificados A1 das prefeituras
CREATE TABLE certificados (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id                UUID NOT NULL REFERENCES tenants(id),
    cnpj_prefeitura          VARCHAR(14) NOT NULL,
    nome_prefeitura          VARCHAR(200) NOT NULL,
    pfx_criptografado        BYTEA NOT NULL,
    senha_criptografada      VARCHAR(500) NOT NULL,
    valido_ate               DATE NOT NULL,
    -- HAR + parametros do template do scraper web (cookie-run).
    -- Cadastrado uma vez por tenant na mesma tela do certificado.
    -- Conteudo do HAR fica em disco em /app/data/hars/<tenant>/<cert>.har.
    har_storage_path         VARCHAR(500),
    har_template_index       INTEGER,
    har_template_cpf         VARCHAR(20),
    har_template_competencia VARCHAR(10),
    har_atualizado_em        TIMESTAMPTZ,
    criado_em                TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(tenant_id, cnpj_prefeitura)
);

-- Configurações por tenant (chave-valor com vigência)
-- Chave: 'vlr_deducao_dependente'
CREATE TABLE configuracoes (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id        UUID NOT NULL REFERENCES tenants(id),
    chave            VARCHAR(100) NOT NULL,
    valor            VARCHAR(500) NOT NULL,
    vigencia_inicio  DATE NOT NULL,
    vigencia_fim     DATE,
    criado_em        TIMESTAMPTZ DEFAULT NOW()
);

-- Servidores municipais
CREATE TABLE servidores (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id),
    cpf         VARCHAR(11) NOT NULL,
    nome        VARCHAR(200),
    matricula   VARCHAR(50),
    ativo       BOOLEAN DEFAULT TRUE,
    criado_em   TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(tenant_id, cpf)
);

-- Dependentes do servidor
CREATE TABLE dependentes (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    servidor_id   UUID NOT NULL REFERENCES servidores(id) ON DELETE CASCADE,
    cpf_dep       VARCHAR(11),
    nome          VARCHAR(200),
    dep_irrf      BOOLEAN DEFAULT FALSE,
    criado_em     TIMESTAMPTZ DEFAULT NOW()
);

-- Uploads de fichas financeiras (PDF)
CREATE TABLE uploads (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id        UUID NOT NULL REFERENCES tenants(id),
    nome_arquivo     VARCHAR(300) NOT NULL,
    tamanho_bytes    INTEGER,
    parser_detectado VARCHAR(50),
    status           VARCHAR(20) DEFAULT 'pendente',
    criado_em        TIMESTAMPTZ DEFAULT NOW()
);

-- Execuções de conferência
CREATE TABLE execucoes (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id            UUID NOT NULL REFERENCES tenants(id),
    cnpj_prefeitura      VARCHAR(14) NOT NULL,
    periodo_inicio       DATE NOT NULL,
    periodo_fim          DATE NOT NULL,
    upload_id            UUID REFERENCES uploads(id),
    status               VARCHAR(20) DEFAULT 'pendente',
    progresso            JSONB DEFAULT '{}',
    -- Cookie do eSocial WEB criptografado (Fernet). Limpo no fim da execucao.
    cookie_criptografado TEXT,
    -- Quando true, pula Fase A (parser) e Fase C (confronto) — so baixa XMLs.
    apenas_baixar_xmls   BOOLEAN NOT NULL DEFAULT FALSE,
    iniciado_em          TIMESTAMPTZ,
    concluido_em         TIMESTAMPTZ,
    criado_em            TIMESTAMPTZ DEFAULT NOW()
);
-- status: pendente | em_andamento | concluido | erro_parcial
--       | erro_sessao | erro_har | erro | cancelado
-- progresso: {fase, mensagem, total_pares, xmls_baixados, xmls_cache,
--             xmls_sem_evento, xmls_erros, confrontos_feitos, divergencias,
--             apenas_baixar_xmls}

-- Cache de XMLs S-5002 baixados
CREATE TABLE cache_xml (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id),
    servidor_id   UUID NOT NULL REFERENCES servidores(id),
    competencia   VARCHAR(7) NOT NULL,
    xml_conteudo  TEXT NOT NULL,
    id_evento     VARCHAR(100),
    baixado_em    TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(tenant_id, servidor_id, competencia)
);

-- Registros extraídos da ficha financeira
CREATE TABLE registros_ficha (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id),
    upload_id     UUID NOT NULL REFERENCES uploads(id),
    servidor_id   UUID NOT NULL REFERENCES servidores(id),
    competencia   VARCHAR(7) NOT NULL,
    dados         JSONB NOT NULL,
    parser_usado  VARCHAR(50),
    ia_usado      BOOLEAN DEFAULT FALSE,
    criado_em     TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(tenant_id, servidor_id, competencia, upload_id)
);

-- Resultados do confronto
CREATE TABLE resultados (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id),
    execucao_id   UUID NOT NULL REFERENCES execucoes(id),
    servidor_id   UUID NOT NULL REFERENCES servidores(id),
    competencia   VARCHAR(7) NOT NULL,
    status        VARCHAR(30) NOT NULL,
    dados         JSONB NOT NULL,
    criado_em     TIMESTAMPTZ DEFAULT NOW()
);
-- status: ok | divergente | ausente_xml | ausente_ficha | erro_scraping | erro_parser

-- Divergências desnormalizadas (para relatórios rápidos)
CREATE TABLE divergencias (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id),
    execucao_id   UUID NOT NULL REFERENCES execucoes(id),
    servidor_id   UUID NOT NULL REFERENCES servidores(id),
    competencia   VARCHAR(7) NOT NULL,
    secao         VARCHAR(20) NOT NULL,
    campo         VARCHAR(50) NOT NULL,
    campo_label   VARCHAR(100) NOT NULL,
    val_esocial   NUMERIC(12,2),
    val_ficha     NUMERIC(12,2),
    delta         NUMERIC(12,2),
    criado_em     TIMESTAMPTZ DEFAULT NOW()
);
-- secao: 'mensal' | 'decimo_terceiro'
```

---

## 5. scraper_web.py — Cliente HTTP via HAR + cookie

**Arquivo:** `backend/app/services/esocial/scraper_web.py` (em produção desde 2026-05-01).

> Antes desta abordagem, o sistema usava `api_soap.py` (mTLS + XMLDSig + SOAP). A API SOAP funcionou em laboratório mas era inviável na prática por causa do limite de **10 downloads/dia/certificado** — para um lote de 200 servidores × 6 meses (1.200 pares) seria preciso 120 dias só de downloads. O arquivo `api_soap.py` permanece no repositório por conter `formatar_lote_xml`/`extrair_xmls_de_lote` (utilitários puros), mas a operação SOAP em si está desativada.

### Como funciona

O scraper reproduz manualmente uma consulta web bem-sucedida no portal `www.esocial.gov.br`. A autenticação é por **cookie de sessão** (não mais por certificado), e a estrutura da requisição vem de um **HAR** capturado uma única vez.

**HAR (molde técnico, durável):**
- Snapshot de uma consulta manual exportado pelo Chrome DevTools.
- Informa: URL da página do totalizador, URL do POST, nome dos campos do form, tokens hidden ASP.NET (`__VIEWSTATE`, `__EVENTVALIDATION`, etc.), qual campo é CPF, qual é competência.
- Cadastrado uma vez por tenant em `POST /api/configuracoes/har`. Só precisa ser recapturado quando o portal mudar a tela.

**Cookie (sessão autenticada, efêmero):**
- Valor do cabeçalho `Cookie` copiado do Chrome após login com gov.br/certificado e seleção do perfil de procurador.
- Expira em horas. Enviado em cada `POST /api/execucoes` no body, criptografado com Fernet em `Execucao.cookie_criptografado`, apagado ao fim da execução.
- Validação no backend: rejeita cookie sem `ASP.NET_SessionId` (sinaliza cookie incompleto/incorreto antes de gastar uma execução inteira).

**Fluxo por (CPF, competência):**
1. Keep-alive em `/portal/Login/ManterSessaoAtiva` (antes do 1º par e a cada 10).
2. `GET` na página do totalizador para colher os tokens hidden frescos.
3. `POST` na URL de consulta com o form preenchido (CPF + competência substituídos no template).
4. Coleta links `DownloadEvento` da resposta HTML.
5. `GET` em cada link → recebe um XML `<eSocial>` por link.
6. Empacota tudo em `<lote_s5002>` (ver "Multiplicidade de XMLs" abaixo) e grava no `cache_xml`.

### Auto-detecção do `template_index`

O HAR exportado tem centenas de entries; o usuário precisa apontar o índice do POST que representa a consulta. O endpoint `POST /api/configuracoes/har/inspecionar` recebe o HAR sozinho e devolve uma lista ordenada de candidatos com pontuação:

| Sinal | Pontos |
|---|---|
| URL contém `TotalizadorImpostoRenda` | +100 |
| URL contém `Totalizador` (mas não `ImpostoRenda`) | +30 |
| Resposta contém links `DownloadEvento` | +50 |
| Resposta é HTML | +5 |

O frontend mostra os candidatos e o usuário escolhe — depois envia `POST /api/configuracoes/har` com o índice escolhido. O backend valida que o índice realmente é um POST e que os campos de CPF/competência batem com os valores informados.

### Multiplicidade de XMLs por (servidor, competência)

A consulta web pode retornar **N links `DownloadEvento`** para o mesmo (CPF, competência), tipicamente em dezembro:
- 1× S-5002 mensal (`perRef="YYYY-MM"`)
- 1× S-5002 do 13º (`perRef="YYYY"`)
- 0..N retificações ou complementares

O scraper baixa todos. `formatar_lote_xml` empacota num wrapper único:

```xml
<lote_s5002 cpf="..." competencia="..." baixadoEm="..." qtdEventos="3">
  <eSocial>...</eSocial>  <!-- mensal -->
  <eSocial>...</eSocial>  <!-- 13o -->
  <eSocial>...</eSocial>  <!-- retificacao -->
</lote_s5002>
```

`cache_xml.xml_conteudo` armazena esse lote como TEXT. O parser `parse_s5002` (seção 7) é responsável por iterar pelos eventos e separar mensal vs 13º vs retificações — o downloader não toma essa decisão.

### Erros tipados

- **`SessionExpired`**: cookie venceu ou perfil errado. Status final da execução: `erro_sessao`. Mensagem orienta o usuário a recapturar o cookie no Chrome e criar nova execução.
- **`HarTemplateChanged`**: portal mudou a tela ou campos hidden esperados sumiram. Status final: `erro_har`. Orienta a recapturar o HAR.
- Demais erros (rede, HTTP 5xx individual): contam em `xmls_erros` e seguem o lote.

### Restrições

- **Disponível todos os dias do mês.** A trava "dias 1 a 7 bloqueados" valia para a API SOAP oficial; o portal do Totalizador IRRF que o scraper consulta funciona sem restrição de data.
- **Sem limite por certificado** (era 10/dia no SOAP). O limite prático é a janela de validade do cookie (algumas horas) e o keep-alive.
- **Sequencial por design.** Múltiplas requisições paralelas para o mesmo cookie podem ser detectadas como bot pelo portal.
- **Não usar Playwright/automação.** O gov.br/hCaptcha rejeita navegadores controlados; o cookie copiado de um Chrome normal é a abordagem confiável.

### Interface para uso no sistema

```python
from app.services.esocial.scraper_web import (
    baixar_xmls_s5002_web,
    criar_sessao_com_cookie,
    criar_template_de_har,
    inspecionar_har_para_indices,
    keep_alive_sessao,
    validar_cookie_esocial,
    SessionExpired,
    HarTemplateChanged,
)

# Setup uma vez por execucao
sessao = criar_sessao_com_cookie(cookie)
template = criar_template_de_har(har_bytes, template_index, cpf, competencia)

# Loop por (servidor, competencia)
xmls = baixar_xmls_s5002_web(sessao, template, cpf="92470610168", competencia="2025-12")
# Retorna: list[str] de XMLs <eSocial>. Lista vazia se nao houver eventos.
```

---

## 6. Schemas JSON Canônicos

### RegistroServidor

Estrutura intermediária que representa os dados extraídos de uma fonte (XML ou PDF).

```json
{
  "cpf": "92470610168",
  "competencia": "2025-12",
  "fonte": "esocial",
  "parser": "api_soap",
  "mensal": {
    "vlrRendTrib": 9901.91,
    "vlrPrevOficial": 951.62,
    "vlrCRMen": 1500.46,
    "qtdDependentes": 1,
    "vlrDedDependentes": 189.59
  },
  "decimo_terceiro": {
    "vlrRendTrib13": 9901.91,
    "vlrPrevOficial13": 951.62,
    "vlrCR13Men": 1500.46,
    "qtdDependentes": 1,
    "vlrDedDependentes": 189.59
  },
  "dependentes": [
    {"cpf": "07562261121", "nome": "LORENA GAROFALO DE ASSIS", "dep_irrf": true}
  ]
}
```

Quando não há 13º na competência, `decimo_terceiro` é `null`.

### ResultadoConfronto

```json
{
  "cpf": "92470610168",
  "competencia": "2025-12",
  "status": "divergente",
  "mensal": {
    "vlrRendTrib":     {"esocial": 9901.91, "ficha": 9901.91, "delta": 0.00, "status": "ok"},
    "vlrPrevOficial":  {"esocial": 951.62,  "ficha": 951.62,  "delta": 0.00, "status": "ok"},
    "vlrCRMen":        {"esocial": 1500.46, "ficha": 1356.78, "delta": 143.68, "status": "divergente"},
    "qtdDependentes":  {"esocial": 1,       "ficha": 1,       "delta": 0,    "status": "ok"},
    "vlrDedDependentes": {"esocial": 189.59, "ficha": 189.59, "delta": 0.00, "status": "ok"}
  },
  "decimo_terceiro": null
}
```

Status por campo: `ok` | `divergente`
Status geral: `ok` | `divergente` | `ausente_xml` | `ausente_ficha` | `erro_scraping` | `erro_parser`

### CAMPO_LABELS (para relatórios)

```python
CAMPO_LABELS = {
    "vlrRendTrib":       "Rendimento tributável mensal",
    "vlrRendTrib13":     "Rendimento tributável 13º",
    "vlrPrevOficial":    "INSS mensal",
    "vlrPrevOficial13":  "INSS 13º",
    "vlrCRMen":          "IRRF mensal",
    "vlrCR13Men":        "IRRF sobre 13º",
    "qtdDependentes":    "Número de dependentes",
    "vlrDedDependentes": "Dedução por dependentes",
}
```

---

## 7. Parser XML S-5002 (scraper_web → RegistroAnualEsocial)

O parser XML expõe duas APIs em `backend/app/services/esocial/parser_xml.py`:

- **`parse_s5002_anual(xmls: list[str | bytes]) -> dict`** — API atual usada pelo worker. Recebe N eventos S-5002 do mesmo (servidor, ano), mergeia retificações e devolve um registro **anual** com 12 meses (vazios onde não houve evento) + bloco `decimo_terceiro` único + dependentes consolidados. O worker chama uma vez por servidor por execução, juntando todos os caches do período.

- **`parse_s5002(xml: str | bytes) -> RegistroServidor`** — API legada, mensal. Mantida para compatibilidade com testes e com a task standalone `confrontar_servidor`.

### Estrutura do retorno anual

```python
{
    "cpf": "00852624123",
    "ano": 2025,
    "fonte": "esocial",
    "parser": "scraper_web",
    "meses": {
        "2025-01": None,                                 # mês sem evento
        ...
        "2025-12": {                                     # mês com evento
            "vlrRendTrib": 9901.91,
            "vlrPrevOficial": 951.62,
            "vlrCRMen": 1344.05,
            "qtdDependentes": 4.0,
            "vlrDedDependentes": 758.36,
        },
    },
    "decimo_terceiro": {                                  # único para o ano
        "vlrRendTrib13": 9901.91,
        "vlrPrevOficial13": 951.62,
        "vlrCR13Men": 1344.05,
        "qtdDependentes": 4.0,
        "vlrDedDependentes": 0.0,
    },
    "dependentes": [
        {"cpf": "...", "nome": "...", "dep_irrf": True}, ...
    ],
}
```

### Como o parser anual chega aí

- Itera sobre cada `<evtIrrfBenef>` da lista (cada XML pode ter um evento; o lote `<lote_s5002>` pode ter vários).
- Para cada evento extrai `cpfBenef`, `perApur`, e os `<dmDev>`.
- Distinção mensal vs 13º: `<perRef>` com `YYYY-MM` é mensal (vai para `meses[YYYY-MM]`), `<perRef>` com só `YYYY` é 13º (vai para `decimo_terceiro`).
- **Retificações:** se dois eventos compartilham o mesmo `perRef`, o último prevalece. Worker passa caches em ordem cronológica ascendente.
- **Validação:** se houver eventos com CPFs diferentes ou anos diferentes na mesma lista, levanta `ValueError`.
- **Dependentes:** consolidados por CPF do dependente — duplicatas viram um único registro.

### Estrutura do XML (referência)

### Estrutura do XML

```xml
<evtIrrfBenef>
  <ideEvento>
    <perApur>2025-12</perApur>
  </ideEvento>
  <ideEmpregador>...</ideEmpregador>
  <ideTrabalhador>
    <cpfBenef>92470610168</cpfBenef>

    <!-- Pode haver múltiplos dmDev: um para mensal, um para 13º -->
    <dmDev>
      <perRef>2025-12</perRef>     <!-- mensal: YYYY-MM -->
      <totApurMen>
        <vlrRendTrib>9901.91</vlrRendTrib>
        <vlrRendTrib13>0</vlrRendTrib13>
        <vlrPrevOficial>951.62</vlrPrevOficial>
        <vlrCRMen>1500.46</vlrCRMen>
        <vlrCR13Men>0</vlrCR13Men>
      </totApurMen>
    </dmDev>

    <dmDev>
      <perRef>2025</perRef>         <!-- 13º: apenas o ano -->
      <totApurMen>
        <vlrRendTrib>0</vlrRendTrib>
        <vlrRendTrib13>9901.91</vlrRendTrib13>
        <vlrPrevOficial>0</vlrPrevOficial>
        <vlrPrevOficial13>951.62</vlrPrevOficial13>
        <vlrCRMen>0</vlrCRMen>
        <vlrCR13Men>1500.46</vlrCR13Men>
      </totApurMen>
    </dmDev>

    <!-- Totais consolidados (usar para conferência) -->
    <totInfoIR>
      <consolidApurMen>
        <vlrRendTrib>9901.91</vlrRendTrib>
        <vlrRendTrib13>9901.91</vlrRendTrib13>
        <vlrPrevOficial>951.62</vlrPrevOficial>
        <vlrPrevOficial13>951.62</vlrPrevOficial13>
        <vlrCRMen>1500.46</vlrCRMen>
        <vlrCR13Men>1500.46</vlrCR13Men>
      </consolidApurMen>
    </totInfoIR>

    <!-- Dependentes -->
    <infoIRComplem>
      <ideDep>
        <cpfDep>07562261121</cpfDep>
        <depIRRF>S</depIRRF>
        <nome>LORENA GAROFALO DE ASSIS</nome>
      </ideDep>
      <infoIRCR>
        <dedDepen>
          <tpRend>11</tpRend>   <!-- 11=mensal, 13=13º -->
          <vlrDedDep>189.59</vlrDedDep>
        </dedDepen>
      </infoIRCR>
    </infoIRComplem>
  </ideTrabalhador>
</evtIrrfBenef>
```

### Algoritmo de extração (passo a passo)

```
1. Extrair cpfBenef e perApur

2. Identificar o dmDev mensal: perRef == perApur (ex: "2025-12")
   - Extrair vlrRendTrib, vlrPrevOficial, vlrCRMen do seu totApurMen
   - Se vlrRendTrib > 0 → campo mensal preenchido

3. Identificar o dmDev do 13º: perRef == ano (ex: "2025")
   - Extrair vlrRendTrib13, vlrPrevOficial13, vlrCR13Men do seu totApurMen
   - Se vlrRendTrib13 > 0 → campo decimo_terceiro preenchido
   - Caso contrário → decimo_terceiro = null

4. Contar dependentes: filtrar ideDep onde depIRRF == "S"
   - qtdDependentes = count
   - Para mensal: somar vlrDedDep de dedDepen onde tpRend == "11"
   - Para 13º: somar vlrDedDep de dedDepen onde tpRend == "13"

5. Montar RegistroServidor
   - fonte = "esocial"
   - parser = "api_soap"
```

---

## 8. Parser Ficha Financeira Betha v1

### Identificação

```python
def identificar(self, texto_pdf: str, metadados: dict) -> bool:
    return "ARFicha_Financeira" in texto_pdf
```

### Estrutura do PDF

A ficha financeira anual do sistema Betha gera **2 páginas por servidor**:
- Página 1: cabeçalho + **PRIMEIRO SEMESTRE** (colunas: Janeiro a Junho + coluna em branco)
- Página 2: cabeçalho + **SEGUNDO SEMESTRE** (colunas: Julho a Dezembro + **13º Salário**)

O cabeçalho de cada página contém: Secretaria, Departamento, Lotação, Servidor (código - nome), Cargo Carreira, Cargo Comissão, Nascimento, CPF, RG, UF, Órgão, Banco/Agência/Conta, datas de admissão/nomeação/posse/exercício/exoneração.

A tabela de verbas tem colunas: `CÓD | Verba | INSS | IRRF | [mês1] | [mês2] | ... | [mês6] | -`

Cada célula de valor tem o formato `quantidade - valor` separados por ` - `:
- `30.00 - 9.901,91` → quantidade 30, valor 9901.91
- `V - 5.941,15` → quantidade variável, valor 5941.15
- Célula vazia ou zero → 0.00

### Extração do CPF

No cabeçalho, linha com `CPF:` no formato `CPF: 008.526.241-23`. Remover pontos e hífen.

### Conversão de valor monetário

```python
def parse_valor_celula(celula: str) -> float:
    # "30.00 - 9.901,91" → 9901.91
    # "V - 5.941,15" → 5941.15
    # "" ou "0,00" → 0.0
    if not celula or celula.strip() == "":
        return 0.0
    partes = celula.strip().split(" - ")
    if len(partes) == 2:
        valor_str = partes[1].replace(".", "").replace(",", ".")
        return float(valor_str)
    # Apenas valor sem quantidade
    return float(celula.replace(".", "").replace(",", "."))
```

### Verbas relevantes para o confronto

Verbas de provento (presentes no Betha da Câmara de São José do Rio Claro):

| Cód | Verba | INSS | IRRF | Observação |
|---|---|---|---|---|
| 3 | SUBSIDIO FIXO | S | S | Rendimento tributável principal |
| 25 | VERBA INDENIZATÓRIA - LEIS Nº 1.543/24 E 1.589/25 | N | N | Isento — não entra na base IRRF |
| 4071 | 13 SALARIO | S | S | Aparece apenas na coluna 13º Salário |

Verbas de desconto:

| Cód | Verba | INSS | IRRF |
|---|---|---|---|
| 8000 | I.N.S.S. | N | S | Desconto INSS mensal |
| 9000 | I.R.R.F. | N | N | Desconto IRRF mensal |
| 5013 | CONSIGNACAO SICREDI | N | N | Consignado (não entra no confronto) |
| 9001 | IRRF 13º SALARIO | N | N | Desconto IRRF sobre o 13º |
| 4 | INSS 13º SALARIO | N | S | Desconto INSS sobre o 13º |

### Mapeamento dos campos do confronto (validado contra XML real em 2026-05-01)

| Campo confronto | De onde vem na ficha |
|---|---|
| `vlrRendTrib` | Linha `BASE PREVIDÊNCIA` do mês — **não** `BASE IRRF` |
| `vlrPrevOficial` | Valor do desconto código `8000 I.N.S.S.` do mês |
| `vlrCRMen` | Valor do desconto código `9000 I.R.R.F.` do mês |
| `vlrRendTrib13` | Linha `BASE PREVIDÊNCIA` na coluna `13º Salário` |
| `vlrPrevOficial13` | Valor do desconto código `4 INSS 13º SALARIO` na coluna `13º Salário` |
| `vlrCR13Men` | Valor do desconto código `9001 IRRF 13º SALARIO` na coluna `13º Salário` |

> **Por que `BASE PREVIDÊNCIA` e não `BASE IRRF`?** O eSocial reporta em `vlrRendTrib` o **rendimento bruto tributável** (antes de subtrair INSS e dependentes). A linha `BASE IRRF` do PDF Betha já vem **líquida** de INSS + dependentes — não bate com o XML. A linha `BASE PREVIDÊNCIA` (= soma das verbas com INSS=S, que coincide com a soma das verbas tributáveis em todos os casos vistos) bate. O parser `betha_v1` original usou `BASE IRRF` por engano e produzia divergências falsas em todos os meses; o `betha_v2` corrige isso.

### Pdf da Betha — uma célula multilinha

A linha de bases no PDF Betha vem **agrupada numa única célula** com 3 sub-linhas separadas por `\n`:

```
celula[col_rotulo]  = "BASE PREVIDÊNCIA\nBASE IRRF\nBASE FGTS"
celula[col_janeiro] = "9.901,91\n8.191,93\n0,00"
celula[col_fevereiro] = ...
```

O parser identifica o índice da sub-linha que contém "BASE PREVIDÊNCIA" e extrai o valor do mês na **mesma posição** dentro da célula multilinha do mês. `_parse_valor` aceita um parâmetro `sub_linha=N` para isso.

### Dependentes — Não vêm da ficha

A ficha financeira não contém informação de dependentes. O `qtdDependentes` e `vlrDedDependentes` da fonte "ficha" são calculados a partir do banco de dados:

```python
# qtdDependentes da ficha
qtd = db.query(Dependente).filter(
    Dependente.servidor_id == servidor.id,
    Dependente.dep_irrf == True
).count()

# vlrDedDependentes da ficha
vlr_deducao = get_configuracao(tenant_id, "vlr_deducao_dependente", competencia)
vlrDedDependentes = qtd * vlr_deducao
```

### Algoritmo de extração completo (passo a passo)

```
1. Abrir PDF com pdfplumber
2. Agrupar páginas em pares (página ímpar = 1º semestre, par = 2º semestre)
3. Para cada par de páginas:

   a. Extrair CPF do cabeçalho da primeira página (linha "CPF:")
   b. Se CPF não está na lista de servidores esperados → pular

   c. PRIMEIRA PÁGINA (1º semestre — meses Jan a Jun):
      - Localizar início da tabela (linha com "CÓD" ou "COD")
      - Ler linhas de verbas até encontrar "TOTAL BRUTO"
      - Para cada verba: capturar código, nome, flag INSS, flag IRRF, valores dos 6 meses
      - Capturar linhas de totais: TOTAL BRUTO, TOTAL DESCONTOS, TOTAL LÍQUIDO,
        BASE PREVIDÊNCIA, BASE IRRF, BASE FGTS
      - Para cada mês (1 a 6):
        - vlrRendTrib[mes] = BASE PREVIDÊNCIA[mes] (sub-linha 0 da célula multilinha)
        - vlrPrevOficial[mes] = valor do código 8000 neste mês
        - vlrCRMen[mes] = valor do código 9000 neste mês

   d. SEGUNDA PÁGINA (2º semestre — meses Jul a Dez + 13º):
      - Mesma extração para meses 7 a 12
      - Para a coluna "13º Salário":
        - vlrRendTrib13 = BASE PREVIDÊNCIA da coluna 13º
        - vlrPrevOficial13 = valor do código 4 (INSS 13º) na coluna 13º
        - vlrCR13Men = valor do código 9001 (IRRF 13º) na coluna 13º
        - Se vlrRendTrib13 == 0 → decimo_terceiro = null

4. Para cada mês com dados:
   - Montar RegistroServidor(cpf, competencia="YYYY-MM", fonte="ficha", parser="betha_v2")
   - Consultar banco para qtdDependentes e vlrDedDependentes
   - Salvar em registros_ficha

5. Se pdfplumber falhar em uma página → acionar ia_fallback para aquele servidor
```

---

## 9. Parser IA Fallback

Acionado quando nenhum parser estrutural identifica o PDF, ou quando o parser Betha falha.

### Funcionamento

```
1. Rasterizar a página do PDF em imagem PNG (300 DPI) com PyMuPDF
2. Codificar em base64
3. Enviar para Claude Sonnet via Batch API com prompt estruturado
4. Aguardar resultado do batch (Batch API é assíncrona)
5. Parsear resposta JSON
6. Validar campos numéricos (sem campos negativos inválidos, etc.)
7. Registrar ia_usado = True em registros_ficha
```

### Prompt para a IA

```
Você está analisando uma ficha financeira de servidor público municipal brasileiro.
Extraia os seguintes campos para o servidor nesta imagem:

- CPF do servidor
- Para cada mês/ano presente na ficha:
  - vlrRendTrib: base de cálculo do IRRF (campo "BASE IRRF" ou equivalente)
  - vlrPrevOficial: contribuição previdenciária (campo "BASE PREVIDÊNCIA" ou desconto INSS)
  - vlrCRMen: imposto de renda retido na fonte (desconto IRRF)
- Se houver coluna "13º Salário":
  - vlrRendTrib13, vlrPrevOficial13, vlrCR13Men

Retorne SOMENTE um JSON válido, sem markdown, sem texto antes ou depois:
{
  "cpf": "...",
  "competencias": [
    {
      "competencia": "YYYY-MM",
      "vlrRendTrib": 0.00,
      "vlrPrevOficial": 0.00,
      "vlrCRMen": 0.00,
      "vlrRendTrib13": null,
      "vlrPrevOficial13": null,
      "vlrCR13Men": null
    }
  ]
}
```

---

## 10. Lógica de Confronto

### 10.1 Campos Comparados

```python
CAMPOS_MENSAL = [
    "vlrRendTrib",
    "vlrPrevOficial",
    "vlrCRMen",
    "qtdDependentes",
    "vlrDedDependentes",
]

CAMPOS_DECIMO_TERCEIRO = [
    "vlrRendTrib13",
    "vlrPrevOficial13",
    "vlrCR13Men",
]
```

### 10.2 Algoritmo de Confronto (passo a passo)

```
Para cada (servidor, competência) da execução:

PASSO 1 — Obter dados do eSocial:
  - Buscar cache_xml onde (tenant_id, servidor_id, competencia)
  - Se não encontrado: salvar status = "ausente_xml" → próximo

PASSO 2 — Obter dados da ficha:
  - Buscar registros_ficha onde (tenant_id, servidor_id, competencia, upload_id)
  - Se não encontrado: salvar status = "ausente_ficha" → próximo

PASSO 3 — Confrontar campos mensais:
  resultado_mensal = {}
  tem_divergencia = False

  Para cada campo em CAMPOS_MENSAL:
    val_esocial = esocial.mensal[campo]
    val_ficha   = ficha.mensal[campo]
    delta = round(val_esocial - val_ficha, 2)
    status_campo = "ok" if delta == 0.0 else "divergente"
    if status_campo == "divergente":
      tem_divergencia = True
    resultado_mensal[campo] = {
      "esocial": val_esocial,
      "ficha": val_ficha,
      "delta": delta,
      "status": status_campo
    }

PASSO 4 — Confrontar 13º (se presente):
  resultado_13 = None
  if esocial.decimo_terceiro is not None:
    resultado_13 = {}
    Para cada campo em CAMPOS_DECIMO_TERCEIRO:
      (mesma lógica acima)

PASSO 5 — Determinar status geral:
  status_geral = "divergente" if tem_divergencia else "ok"

PASSO 6 — Persistir:
  Salvar ResultadoConfronto em tabela resultados
  Se status_geral == "divergente":
    Para cada campo divergente:
      Salvar linha em tabela divergencias (desnormalizada)
```

### 10.3 Regra de Tolerância

**Tolerância zero.** Qualquer `delta ≠ 0.00` (incluindo R$ 0,01) é divergência. Sem exceções.

### 10.4 Atenção — Dezembro e 13º Salário

Em dezembro, o XML contém dois blocos `dmDev`:
- `perRef = "2025-12"` → dados mensais (mês de dezembro)
- `perRef = "2025"` → dados do 13º salário

O parser do XML deve separar corretamente mensal de 13º. O `consolidApurMen` consolida os dois e é apenas informativo — não usar para o confronto direto, pois confunde mensal com 13º.

Na ficha financeira, os dados do 13º ficam exclusivamente na coluna `13º Salário` da segunda página (segundo semestre). Se essa coluna for toda zero, `decimo_terceiro = null` e não há confronto de 13º para aquele servidor.

---

## 11. Workers Celery

```python
# backend/app/workers/tasks.py

@celery_app.task
def executar_conferencia(execucao_id: str):
    """
    Task principal — sequencial dentro de uma execucao.

    Setup (uma vez):
      - Le HAR do disco + cookie de Execucao.cookie_criptografado
      - Monta requests.Session e template via scraper_web

    Fase A (pulada se apenas_baixar_xmls=True):
      - processar_ficha_pdf — extrai RegistroServidor do PDF do upload

    Fase B:
      - Para cada (servidor, competencia):
          - Cache hit -> reaproveita
          - Cache miss -> keep-alive (a cada 10) + baixar_xmls_s5002_web
          - Empacota com formatar_lote_xml e grava em cache_xml

    Fase C (pulada se apenas_baixar_xmls=True):
      Pre-parsing anual (uma vez por servidor):
        - parsear_anual_do_servidor() junta todos os caches do periodo,
          desempacota com extrair_xmls_de_lote, e chama parse_s5002_anual
          para gerar um dict anual com 12 meses + 13o
        - resultado fica em registros_anuais: dict[uuid, dict] em memoria

      Para cada (servidor, competencia):
        - _registro_mensal_de_anual recorta o mes do dict anual
        - RegistroFicha enriquecido com qtd_dependentes x vlr_deducao
        - confrontar() -> persiste resultados e divergencias

    Erros tipados:
      - SessionExpired   -> status final "erro_sessao"
      - HarTemplateChanged -> status final "erro_har"
      - Outros erros de download contam em xmls_erros e seguem o lote.

    Limpa cookie_criptografado ao final (sucesso ou erro).
    """

@celery_app.task
def processar_ficha_pdf(upload_id: str, tenant_id: str):
    """Detecta parser, extrai todos os RegistroServidor do PDF."""

@celery_app.task
def confrontar_servidor(
    tenant_id: str, execucao_id: str,
    servidor_id: str, competencia: str,
    upload_id: str | None,
):
    """Confronto para um par (servidor, competencia) especifico."""
```

> **Importante:** o download não é mais uma task standalone com retry. Todo o ciclo de download acontece dentro de `executar_conferencia` porque depende da `requests.Session` (cookie) e do template (HAR) que são montados uma única vez por execução. A task `baixar_xml_servidor` foi removida (agora levanta `NotImplementedError`).

---

## 12. API Endpoints

### Auth
```
POST /api/auth/login           {email, senha} → {access_token, token_type}
POST /api/auth/logout
GET  /api/auth/me              → Usuario
```

### Configurações
```
GET  /api/configuracoes/certificado
POST /api/configuracoes/certificado         multipart/form-data: {pfx_file, senha}
GET  /api/configuracoes/har                 → {template_index, template_cpf, template_competencia, atualizado_em} | null
POST /api/configuracoes/har/inspecionar     multipart/form-data: {har_file} → {candidatos: [{index, url, score, motivos}]}
POST /api/configuracoes/har                 multipart/form-data: {har_file, template_index, template_cpf, template_competencia}
GET  /api/configuracoes/deducao-dependente  → {valor_vigente, historico: [...]}
POST /api/configuracoes/deducao-dependente  {valor, vigencia_inicio}
```

### Servidores
```
GET    /api/servidores                  ?pagina=1&busca=cpf_ou_nome
POST   /api/servidores                  {cpf, nome, matricula}
PUT    /api/servidores/{id}
DELETE /api/servidores/{id}
POST   /api/servidores/importar-csv     multipart/form-data
GET    /api/servidores/{id}/dependentes
POST   /api/servidores/{id}/dependentes {cpf_dep, nome, dep_irrf}
DELETE /api/servidores/{id}/dependentes/{dep_id}
```

### Execuções
```
GET    /api/execucoes                   ?pagina=1
POST   /api/execucoes                   {competencia_inicio, competencia_fim, servidores_ids,
                                         cookie, upload_id?, apenas_baixar_xmls?}
GET    /api/execucoes/{id}
GET    /api/execucoes/{id}/progresso    polling endpoint
POST   /api/execucoes/{id}/cancelar
POST   /api/execucoes/{id}/reprocessar-falhas
```

**Pré-condições:**
- Certificado e HAR cadastrados em `Configuracoes` (409 se faltar).
- Cookie do eSocial WEB no body, validado (deve conter `ASP.NET_SessionId`).
- Se `apenas_baixar_xmls=false` (default), `upload_id` é obrigatório.
- Se `apenas_baixar_xmls=true`, `upload_id` é ignorado e a execução pula Fase A (parser) e Fase C (confronto).
- Pode rodar em qualquer data — a limitação "dias 1 a 7" valia só para a API SOAP descontinuada.

**Status finais possíveis:** `concluido`, `erro_parcial`, `erro_sessao` (cookie expirou), `erro_har` (HAR ficou velho), `erro` (falha geral), `cancelado`.

### Uploads
```
POST   /api/uploads                     multipart/form-data: {arquivo_pdf}
```

### Relatórios
```
GET    /api/relatorios/{execucao_id}
GET    /api/relatorios/{execucao_id}/divergencias  ?competencia=&campo=&busca=
GET    /api/relatorios/{execucao_id}/exportar-xlsx
GET    /api/relatorios/{execucao_id}/exportar-pdf
```

---

## 13. Frontend — Telas Detalhadas

### Tela 1: Login

**Rota:** `/login`

Página centrada verticalmente. Contém:
- Logo + nome do sistema
- Campo email com validação de formato
- Campo senha com toggle mostrar/ocultar
- Botão "Entrar" com estado de loading (spinner) durante o request
- Mensagem de erro inline abaixo do formulário quando credenciais inválidas

Ao fazer login com sucesso: salvar token, redirecionar para `/dashboard`.

---

### Tela 2: Dashboard

**Rota:** `/dashboard`

**Cards de resumo (linha superior, 4 cards):**
1. Total de servidores cadastrados
2. Execuções realizadas este mês
3. Divergências encontradas este mês (contagem total)
4. Status do certificado — verde ("Válido até DD/MM/AAAA") ou vermelho ("Expirado")

**Alertas (banners no topo, condicionais):**
- Banner vermelho se certificado expirado: "Certificado digital expirado. Acesse Configurações para renovar."
- Banner amarelo se certificado vence em menos de 30 dias: "Certificado vence em X dias."
<!-- Banner de dias 1-7 removido: aplicava-se a API SOAP descontinuada. -->

**Tabela de execuções recentes:**
Colunas: Data | Prefeitura | Período | Servidores | Divergências | Status | Ações

Status com badge colorido:
- Azul: em_andamento (com spinner)
- Verde: concluido sem divergências
- Amarelo: concluido com divergências ou erro_parcial
- Vermelho: erro

Ações por linha: "Ver relatório" (link) | "Reprocessar" (botão, aparece se erro ou erro_parcial)

Paginação: 10 por página.

Botão destaque "Nova Execução" no canto superior direito.

---

### Tela 3: Servidores

**Rota:** `/servidores`

**Barra de ações:**
- Campo de busca (CPF ou nome, debounce 300ms, busca ao digitar)
- Botão "Importar CSV"
- Botão "Novo Servidor"

**Tabela:**
Colunas: CPF (formatado 000.000.000-00) | Nome | Matrícula | Dependentes IRRF (contagem) | Status (badge Ativo/Inativo) | Ações (Editar | Dependentes | Inativar)

**Modal "Novo Servidor / Editar":**
- CPF com máscara automática
- Nome (obrigatório)
- Matrícula (opcional)
- Status (toggle Ativo/Inativo)
- Botões: Cancelar | Salvar

**Modal "Dependentes":**
- Título: "Dependentes de [Nome do Servidor]"
- Tabela: CPF | Nome | Dep. IRRF (checkbox) | Data nascimento
- Linha em branco para adicionar novo dependente inline
- Cada linha existente: botão remover (X)
- Botão "Salvar alterações"

**Modal "Importar CSV":**
- Área drag & drop com instrução: "Arraste o arquivo CSV ou clique para selecionar"
- Formato esperado: `cpf;nome;matricula` (sem cabeçalho, ou com cabeçalho ignorado automaticamente)
- Ao selecionar: mostrar preview das primeiras 5 linhas em tabela
- Botão "Confirmar importação"
- Resultado: toast com "X servidores importados, Y ignorados (CPF duplicado)"

---

### Tela 4: Nova Execução (wizard 4 passos)

**Rota:** `/execucoes/nova`

Indicador de progresso no topo: Período → Servidores → Ficha → Confirmar

**Passo 1 — Período:**
- Título: "Selecione o período de apuração"
- Campo "Competência início" (seletor mês/ano, ex: 01/2025)
- Campo "Competência fim" (seletor mês/ano)
- Validação: fim deve ser >= início; período máximo 12 meses
<!-- Aviso de dias 1-7 removido. -->
- Botão "Próximo"

**Passo 2 — Servidores:**
- Título: "Selecione os servidores"
- Dois modos via radio button:
  - "Todos os servidores ativos" (padrão)
  - "Selecionar manualmente"
- Se manual: tabela de servidores com checkbox, campo de busca, botão "Selecionar todos"
- Contador visível: "X servidores selecionados"
- Botões: "Voltar" | "Próximo"

**Passo 3 — Ficha Financeira:**
- Título: "Faça upload da ficha financeira (PDF)"
- Área drag & drop grande
- Ao selecionar arquivo:
  - Mostrar nome e tamanho do arquivo
  - Iniciar detecção automática do parser (chamada assíncrona ao backend)
  - Resultado da detecção:
    - "✅ Formato reconhecido: Ficha Betha v1" (verde)
    - "⚠️ Formato não reconhecido. O arquivo será processado por inteligência artificial. Custo adicional estimado: ~R$ X,XX" (amarelo)
- Botões: "Voltar" | "Próximo"

**Passo 4 — Confirmar:**
- Título: "Confirme os dados da execução"
- Resumo em card:
  - Período: Jan/2025 a Dez/2025
  - Servidores: 45 servidores
  - Ficha: ficha_2025.pdf (Betha v1)
  - Estimativa: ~12 minutos
<!-- Aviso de dias 1-7 removido. -->
- Botões: "Voltar" | "Iniciar Execução" (destaque)

---

### Tela 5: Progresso da Execução

**Rota:** `/execucoes/{id}/progresso`

Polling a cada 3 segundos em `GET /api/execucoes/{id}/progresso`.

**Fase atual (texto grande):**
- "Preparando execução..."
- "Baixando XMLs do eSocial... (X/Y)"
- "Processando ficha financeira..."
- "Confrontando dados... (X/Y)"
- "Finalizando..."

**Barra de progresso geral** (0-100%)

**Contadores em tempo real:**
- XMLs baixados: X / Y
- Cache aproveitado: X
- Erros de download: X

**Log de atividade** (lista scrollável, máximo 30 linhas visíveis, mais antigas saem do topo):
- "✅ CPF 008.526.241-23 (Edmar Fidelis) — XML baixado"
- "⏭ CPF 012.345.678-90 (João Silva) — Usando cache"
- "❌ CPF 111.222.333-44 (Maria Santos) — Falha no download (tentativa 1/3)"
- "🤖 CPF 987.654.321-00 (Pedro Costa) — Usando IA para processar ficha"

**Quando concluído (status "concluido"):**
- Banner verde: "✅ Execução concluída com sucesso!"
- Resumo: X sem divergências | Y com divergências | Z erros
- Botão grande "Ver Relatório"

**Quando erro_parcial:**
- Banner amarelo: "⚠️ Execução concluída com X erros"
- Botão "Ver Relatório" + Botão "Reprocessar servidores com erro"

**Quando erro total:**
- Banner vermelho com descrição do erro
- Botão "Tentar novamente"

---

### Tela 6: Relatório de Divergências

**Rota:** `/relatorios/{execucao_id}`

**Cabeçalho do relatório:**
- Nome da prefeitura | CNPJ | Período | Data da execução
- Resumo: X servidores | Y divergências | Z ok | W não processados

**Botões de exportação:**
- "Exportar Excel" (ícone planilha)
- "Exportar PDF" (ícone documento)

**3 abas com badges de contagem:**
1. **Divergentes** (badge vermelho com número)
2. **Sem divergências** (badge verde com número)
3. **Não processados** (badge cinza com número)

**Aba Divergentes:**

Filtros acima da tabela:
- Dropdown "Competência" (todos os meses do período + "Todas")
- Dropdown "Campo" (todos os campos + "Todos")
- Campo de busca "Servidor" (CPF ou nome)

Tabela:
- Colunas: Servidor (CPF + Nome) | Competência | Seção | Campo | Valor eSocial | Valor Ficha | Diferença
- Cada divergência = uma linha
- Seção: "Mensal" ou "13º Salário"
- Diferença positiva = fundo vermelho claro | negativa = fundo azul claro
- Ordenação padrão: Competência ASC → Servidor ASC → Campo (ordem de CAMPO_LABELS)
- Paginação: 50 por página

**Aba Sem Divergências:**
Tabela simples: Servidor (CPF + Nome) | Competências conferidas (lista)

**Aba Não Processados:**
Colunas: Servidor (CPF + Nome) | Motivo | Ações

Motivos possíveis:
- "XML não encontrado no eSocial"
- "Servidor não encontrado na ficha financeira"
- "Erro no download (ver detalhes)"
- "Parser falhou"

Ações: "Reprocessar" (botão individual)

---

### Tela 7: Configurações

**Rota:** `/configuracoes`

**Seção 1 — Certificado Digital:**

Card com informações do certificado atual:
- Nome da prefeitura
- CNPJ
- Válido até: DD/MM/AAAA
- Badge de status: verde (válido) | amarelo (vence em menos de 30 dias) | vermelho (expirado)

Botão "Atualizar certificado" → abre modal:
- Upload do arquivo .pfx (drag & drop)
- Campo senha do certificado (type=password)
- Ao salvar: o backend valida o PFX (extrai o cert, verifica validade) antes de criptografar e persistir
- Erro inline se senha incorreta ou certificado inválido

**Seção 2 — Valor da Dedução por Dependente IRRF:**

Card com valor vigente destacado (ex: "R$ 189,59")
Subtítulo explicativo: "Utilizado para calcular a dedução de dependentes na ficha financeira. Atualize quando a tabela da Receita Federal for revisada."

Tabela histórica de vigências:
- Colunas: Valor | Vigente desde | Vigente até
- Linha mais recente marcada como "Atual"

Botão "Atualizar valor" → modal:
- Campo valor (ex: 189,59)
- Campo "Vigente a partir de" (data)
- Aviso: "A alteração afeta apenas execuções futuras. Resultados anteriores não são recalculados."

---

## 14. Variáveis de Ambiente

```bash
# Banco de dados
DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/esocial_conf

# Redis / Celery
REDIS_URL=redis://localhost:6379/0

# Segurança
SECRET_KEY=gere-com-openssl-rand-hex-32
FERNET_KEY=gere-com-python-cryptography-fernet-generate-key

# Anthropic (fallback IA)
ANTHROPIC_API_KEY=sk-ant-...

# Testes com dados reais
TEST_CERT_PATH=/caminho/para/certificado.pfx
TEST_CERT_SENHA=senha_do_certificado
TEST_CPF_SERVIDOR=92470610168
TEST_CNPJ_RAIZ=37500949
```

---

## 15. Testes

### Unitários

- `tests/test_parser_xml.py` — usa XML S-5002 real, valida que `RegistroServidor` é montado corretamente
- `tests/test_parser_betha.py` — usa ficha financeira PDF real (TEST_FICHA_PATH), valida extração campo a campo
- `tests/test_confronto.py` — cobre: ok, divergente em cada campo, ausente_xml, ausente_ficha, dezembro com 13º, múltiplas competências

### Integração

- `tests/test_api_soap.py` — usa certificado real (TEST_CERT_PATH), faz chamada real à API, valida que retorna `evtIrrfBenef` com campos esperados

### Regra geral

Se um teste falha por dados reais ausentes (TEST_CERT_PATH não configurado), marcar como `pytest.mark.skip`. Nunca mockar o comportamento do eSocial nos testes de integração.

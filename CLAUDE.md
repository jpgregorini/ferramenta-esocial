# CLAUDE.md — Instruções para o Claude Code

Este arquivo contém as instruções de desenvolvimento para o sistema de Conferência eSocial vs Ficha Financeira. Leia o SPEC.md para a especificação técnica completa antes de começar qualquer fase.

---

## Contexto do Projeto

Sistema SaaS multi-tenant que automatiza a conferência entre XMLs S-5002 do eSocial e fichas financeiras da folha de pagamento municipal. O download dos XMLs é feito via portal web `www.esocial.gov.br` reproduzindo uma consulta autenticada (cookie de sessão + HAR como molde técnico).

---

## Convenções Obrigatórias

### Idioma

Todo o código é em **português brasileiro**: nomes de variáveis, funções, classes, comentários, mensagens de log, strings de usuário. A única exceção são palavras técnicas da linguagem Python e bibliotecas.

```python
# Correto
def calcular_confronto(registro_esocial, registro_ficha):
    resultado = {}
    for campo in CAMPOS_MENSAL:
        delta = round(registro_esocial[campo] - registro_ficha[campo], 2)
        status_campo = "ok" if delta == 0.0 else "divergente"

# Errado
def calculate_comparison(esocial_record, payroll_record):
```

### Estrutura das respostas da API

Sempre retornar dicionários com chaves em português:

```python
# Correto
return {"status": "ok", "mensagem": "Execução iniciada", "dados": {...}}

# Errado
return {"status": "ok", "message": "Execution started", "data": {...}}
```

### Logs

```python
import logging
logger = logging.getLogger(__name__)

logger.info("Baixando XML do servidor CPF %s competência %s", cpf, competencia)
logger.error("Falha no download CPF %s: %s", cpf, str(erro))
```

---

## Fases de Desenvolvimento

Implementar nesta ordem exata. Não avançar para a próxima fase sem que a atual esteja funcionando.

### Fase 1 — Fundação

Objetivo: banco de dados rodando, autenticação JWT funcionando, servidor iniciando sem erros.

Tarefas:
1. Criar `docker-compose.yml` com PostgreSQL, Redis, backend, frontend, nginx
2. Criar `backend/app/database.py` com engine SQLAlchemy e SessionLocal
3. Criar `backend/app/models.py` com todos os modelos do SPEC (seção 4)
4. Rodar `alembic init` e criar a migração inicial
5. Criar `backend/app/auth.py` com hash de senha (bcrypt) e geração de JWT
6. Criar endpoint `POST /api/auth/login` e `GET /api/auth/me`
7. Criar `backend/app/deps.py` com `get_db` e `get_tenant_atual`

Verificar: `docker-compose up` sobe sem erros, login retorna token válido.

---

### Fase 2 — Scraper Web (scraper_web.py)

Objetivo: o sistema consegue baixar XMLs S-5002 do portal `www.esocial.gov.br` reproduzindo uma consulta web autenticada.

**Estado atual: implementado e em uso desde 2026-05-01.** Detalhes técnicos completos no SPEC.md seção 5.

> **Histórico:** o sistema começou com `api_soap.py` (mTLS + XMLDSig + SOAP) seguindo a documentação oficial. Funcionou em laboratório mas é inviável em produção por causa do limite de **10 downloads/dia/certificado** — para um lote típico (200 servidores × 6 meses = 1.200 pares) seriam 120 dias só de downloads. O arquivo `api_soap.py` permanece no repositório por causa de duas funções utilitárias puras (`formatar_lote_xml` e `extrair_xmls_de_lote`), mas a operação SOAP não é mais executada. **Não tente reativar nem editar a `api_soap.py`** — qualquer ajuste de scraper deve ser feito em `scraper_web.py`.

Resumo do que está em `backend/app/services/esocial/scraper_web.py`:

- **Autenticação por cookie de sessão.** O usuário copia o header `Cookie` do Chrome após login com gov.br/certificado e seleção do perfil de procurador. Cookie criptografado com Fernet em `Execucao.cookie_criptografado`, apagado ao fim da execução.
- **HAR como molde técnico.** Cadastrado uma vez por tenant em `POST /api/configuracoes/har`. Salvo em disco (`/app/data/hars/<tenant>/<cert>.har`) e referenciado por `certificados.har_storage_path`. O HAR informa: URL da página, URL do POST, nome dos campos do form, tokens hidden ASP.NET.
- **Auto-detecção do `template_index`.** O endpoint `POST /api/configuracoes/har/inspecionar` recebe um HAR e devolve POSTs candidatos ranqueados (procura `TotalizadorImpostoRenda` na URL e `DownloadEvento` na resposta). O frontend mostra os candidatos e o usuário escolhe.
- **Validador de cookie.** `validar_cookie_esocial()` rejeita cookie sem `ASP.NET_SessionId` antes de criar a execução — evita lote inteiro abortando no 1º keep-alive.
- **Keep-alive.** Antes do 1º par e a cada 10 pares (servidor × competência), bate em `/portal/Login/ManterSessaoAtiva`. Mantém a sessão viva em lotes longos.
- **Sequencial.** Cookie é único por sessão; paralelizar levanta suspeita de bot. Não paralelizar.
- **Erros tipados:** `SessionExpired` (cookie expirou) → status final `erro_sessao`; `HarTemplateChanged` (portal mudou) → `erro_har`. Ambos são terminais e contêm mensagem orientando o usuário.
- **Modo só-download.** `ExecucaoCreate.apenas_baixar_xmls=True` faz a execução baixar os XMLs e finalizar, pulando Fase A (parser) e Fase C (confronto). Útil para o operador adiantar downloads enquanto não tem o PDF da folha.

**O que NÃO existe nesta fase (e não deve aparecer):**

- mTLS, certificado A1 no TLS, XMLDSig, namespaces SOAP, `signxml`, ICP-Brasil — tudo isso era da `api_soap.py`. O certificado A1 ainda existe na tabela `certificados` mas não é mais usado para o download (fica lá para a UI/relatórios mostrarem o CNPJ da prefeitura).
- Playwright/automação de browser. O gov.br/hCaptcha rejeita navegadores controlados; o cookie copiado de um Chrome normal é a única abordagem confiável.
- Limite de 10/dia. O scraper web não tem essa restrição. O limite real é a janela de validade do cookie (algumas horas) e o ritmo do throttle.

Tarefas restantes desta fase:
- Endpoints `GET/POST /api/configuracoes/har` e `POST /api/configuracoes/har/inspecionar` (já implementados).
- Frontend: tela de Configurações com upload de HAR e fluxo "inspecionar → escolher candidato → enviar".
- Frontend: campo "Cookie" no wizard de Nova Execução, com checkbox "apenas baixar XMLs".

Verificar: `docker-compose up`, criar tenant + certificado + HAR + servidores, copiar cookie do Chrome logado, criar execução, acompanhar progresso até `concluido`.

---

### Fase 3 — Parser Betha v1

Objetivo: o sistema extrai todos os campos necessários da ficha financeira do Betha.

Tarefas:
1. Criar `backend/app/services/parsers/base.py` com a classe abstrata BaseParser
2. Criar `backend/app/services/parsers/betha_v2.py` implementando extração completa (seção 8 do SPEC). `betha_v1.py` permanece como fallback histórico mas tem o mapeamento de `vlrRendTrib` errado (BASE IRRF) — não usar.
3. Criar `backend/app/services/parsers/ia_fallback.py` com chamada ao Claude Sonnet Batch API
4. Criar lógica de detecção automática: testar parsers em cascata, acionar IA se nenhum identificar
5. Criar endpoint `POST /api/uploads` para receber o PDF
6. Escrever `tests/test_parser_betha.py` — usa ficha financeira PDF real

**Atenção crítica ao mapeamento de campos (corrigido em 2026-05-01 — `betha_v2`):**
- `vlrRendTrib` vem da linha **BASE PREVIDÊNCIA** (não BASE IRRF como o `betha_v1` original assumia). O eSocial reporta o rendimento **bruto** tributável; `BASE IRRF` do PDF já vem líquida de INSS+dependentes e não bate.
- `vlrPrevOficial` vem do valor do desconto código 8000 (I.N.S.S.)
- `vlrCRMen` vem do valor do desconto código 9000 (I.R.R.F.)
- Para o 13º (coluna "13º Salário" da segunda página): `vlrRendTrib13` ← BASE PREVIDÊNCIA, `vlrPrevOficial13` ← código 4 (INSS 13º), `vlrCR13Men` ← código 9001 (IRRF 13º)
- A linha de bases vem **multilinha numa célula só** (`"BASE PREVIDÊNCIA\nBASE IRRF\nBASE FGTS"`) — extrair o índice 0 da sub-linha de cada célula do mês
- Dependentes **não vêm do PDF** — vêm do banco de dados + configuração
- Células com `V - valor` significam quantidade variável — extrair apenas o valor monetário

Verificar: `pytest tests/test_parser_betha.py` valida todos os campos contra valores conhecidos.

---

### Fase 4 — Lógica de Confronto

Objetivo: o sistema compara campo a campo e gera divergências.

Tarefas:
1. Criar `backend/app/services/confronto.py` implementando o algoritmo do SPEC (seção 10)
2. Criar models de resultado e divergência
3. Escrever `tests/test_confronto.py` cobrindo todos os casos:
   - Todos os campos ok
   - Cada campo individualmente divergente
   - ausente_xml (sem XML para o servidor)
   - ausente_ficha (servidor não na ficha)
   - Dezembro com 13º salário
   - Múltiplas competências no mesmo lote

**Regra inviolável:** tolerância zero — qualquer delta != 0.00 é divergência, mesmo R$ 0,01.

Verificar: todos os testes de confronto passam.

---

### Fase 5 — Workers Celery + API de Execuções

Objetivo: execução assíncrona completa funcionando de ponta a ponta.

Tarefas:
1. Criar `backend/app/workers/celery_app.py` com configuração Celery + Redis
2. Criar `backend/app/workers/tasks.py` com as tasks do SPEC (seção 11):
   - `executar_conferencia` — orquestra as fases A (parser ficha), B (download via scraper web), C (confronto)
   - `processar_ficha_pdf`
   - `confrontar_servidor`
3. Criar endpoints de execuções: `POST /api/execucoes`, `GET /api/execucoes/{id}/progresso`
4. ~~Verificação de dias 1-7~~ — **removido em 2026-05-02.** Era uma restrição da API SOAP oficial; o scraper web (que usamos agora) acessa o totalizador IRRF que está disponível todos os dias.
5. Implementar cache_xml: pular download se já existe para (servidor, competência)

**Tratamento de erros por zona (ver SPEC seção 9.2):**
- Download falha → retry 3x com backoff (30s, 2min, 5min) → status `erro_scraping`, continuar lote
- Parser falha → acionar ia_fallback → se falhar → status `erro_parser`, continuar lote
- Nunca abortar o lote inteiro por falha de um servidor

Verificar: execução completa de ponta a ponta com 1 servidor real retorna resultado correto.

---

### Fase 6 — API REST Completa

Objetivo: todos os endpoints do SPEC funcionando.

Tarefas:
1. Endpoints de servidores (CRUD + importação CSV + dependentes)
2. Endpoints de relatórios (divergências com filtros + exportação Excel)
3. Endpoints de configuração de dedução por dependente
4. Implementar multi-tenant em todas as queries (WHERE tenant_id = ?)

**Regra inviolável:** toda query ao banco deve filtrar por `tenant_id`. Nunca retornar dados de outro tenant, nem acidentalmente.

---

### Fase 7 — Frontend

Objetivo: as 7 telas do SPEC implementadas e funcionando.

Tarefas (implementar nesta ordem):
1. Layout base com sidebar/navbar e rota de autenticação
2. Tela de Login
3. Dashboard com cards e tabela de execuções
4. Tela de Servidores com modais
5. Wizard Nova Execução (4 passos)
6. Tela de Progresso com polling
7. Tela de Relatório com abas e filtros
8. Tela de Configurações

Ver SPEC seção 13 para especificação detalhada de cada tela.

---

## Regras Invioláveis

### Segurança

1. **Não loggar certificados, senhas ou chaves Fernet.** Nunca. Nem em nível DEBUG.
2. **Certificado A1 criptografado com Fernet antes de entrar no banco.** A chave Fernet fica apenas em variável de ambiente, nunca no código ou banco.
3. **Toda query filtra por tenant_id.** Qualquer query sem tenant_id no WHERE é um bug de segurança.
4. **JWT com expiração.** Usar `SECRET_KEY` do .env, nunca hardcodar.
5. **Senha de certificado nunca retornada pela API.** O endpoint de detalhes do certificado retorna apenas nome, CNPJ e validade — nunca a senha.

### Negócio

1. **Tolerância zero no confronto.** delta != 0.00 → divergente. Sem exceções, sem configuração.
2. ~~Dias 1-7 do mês bloqueados~~ — **regra revogada.** Era válida apenas para a API SOAP oficial (descontinuada). O scraper web não tem essa restrição.
3. **Cache XML imutável dentro da execução.** Se o cache existe para (servidor, competência), nunca re-baixar durante a mesma execução.
4. **Lote nunca aborta por falha de um servidor.** Se um servidor falha (download, parser, confronto), registrar o erro, continuar com o próximo.

### Integração com o eSocial (scraper web — abordagem em uso)

1. **O download é via `scraper_web.py`, não via SOAP.** Não tente reativar `api_soap.py`; ele permanece só pelas funções utilitárias `formatar_lote_xml`/`extrair_xmls_de_lote`.
2. **Cookie é per-execução, HAR é per-tenant.** Cookie expira em horas e vai criptografado em `Execucao.cookie_criptografado`. HAR é cadastrado uma vez na mesma tela do certificado e fica em `/app/data/hars/<tenant>/<cert>.har`.
3. **Sempre validar cookie** antes de criar a execução (deve conter `ASP.NET_SessionId`). Use `validar_cookie_esocial()`.
4. **Sempre filtrar links por `DownloadEvento`** ao processar a resposta da consulta. Outros links (paginação, navegação) ignoram.
5. **Sempre baixar todos os links retornados.** Em dezembro pode haver múltiplos S-5002 no mesmo (cpf, competência) — mensal + 13º + retificações. Empacotar tudo em `<lote_s5002>` via `formatar_lote_xml`. O parser separa depois.
6. **Sequencial — não paralelizar requisições para o mesmo cookie.** O portal pode detectar como bot. Keep-alive a cada 10 pares antes do problema aparecer.
7. **Não usar Playwright nem qualquer automação de navegador.** O gov.br/hCaptcha rejeita; só funciona com cookie copiado de um Chrome normal.
8. **`SessionExpired` e `HarTemplateChanged` são terminais.** Não retentar — refletir como status `erro_sessao`/`erro_har` na execução com mensagem clara para o usuário recapturar o que estiver velho.
9. **Sem restrição de dias do mês.** O portal do Totalizador IRRF responde todos os dias — a trava 1-7 valia só para a API SOAP descontinuada.
10. **Multiplicidade de XMLs por (servidor, competência).** O cache pode armazenar 1..N eventos `<eSocial>` num wrapper `<lote_s5002>`. Consumer (parser, relatórios) não pode assumir um único evento por chave.

---

## O que NÃO Implementar

- **Não implementar Playwright nem qualquer automação de navegador no scraper web.** O gov.br/hCaptcha rejeita navegadores controlados; o cookie é capturado manualmente pelo usuário no Chrome e enviado para o sistema.
- **Não tentar reativar `api_soap.py`.** O caminho SOAP foi descontinuado por causa do limite de 10/dia. Mexer em scraper = mexer em `scraper_web.py`.
- **Não persistir cookie além da execução.** Cookie é apagado de `Execucao.cookie_criptografado` ao final (sucesso ou erro).
- **Não logar o conteúdo do HAR, do cookie ou do PFX.** Nem em DEBUG.
- **Não hardcodar o valor da dedução por dependente.** Fica em `configuracoes` no banco com vigência.
- **Não implementar múltiplas prefeituras por tenant no MVP.** Cada tenant tem exatamente uma prefeitura (um certificado + um HAR).
- **Não implementar notificações por email no MVP.**
- **Não implementar 2FA no MVP.**

---

## Comandos para Rodar

```bash
# Subir ambiente completo
docker-compose up -d

# Rodar migrações
docker-compose exec backend alembic upgrade head

# Rodar testes unitários
docker-compose exec backend pytest tests/test_confronto.py tests/test_parser_betha.py -v

# Rodar teste de integração real (precisa de certificado configurado)
# (test_api_soap.py existe mas testa o caminho SOAP descontinuado — ignorar)

# Acessar worker Celery
docker-compose exec backend celery -A app.workers.celery_app worker --loglevel=info

# Ver logs do worker
docker-compose logs -f worker
```

---

## Checklist de Segurança antes de Deploy

- [ ] SECRET_KEY gerada com `openssl rand -hex 32` (não usar o padrão do exemplo)
- [ ] FERNET_KEY gerada com `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- [ ] ANTHROPIC_API_KEY configurada com chave real
- [ ] DATABASE_URL aponta para banco de produção
- [ ] Certificados A1 armazenados criptografados (nunca em texto plano)
- [ ] Logs não expõem senhas nem chaves
- [ ] Nginx configurado com HTTPS
- [ ] Todas as queries filtram por tenant_id

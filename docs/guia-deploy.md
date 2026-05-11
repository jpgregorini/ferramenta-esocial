# Guia de Deploy — vefagos.com.br
## AWS Lightsail + RDS PostgreSQL + Cloudflare

---

## Visão Geral da Arquitetura

```
Usuário (navegador)
        │  HTTPS (certificado Cloudflare publico)
        ▼
  ┌─────────────────────────────────────────┐
  │  Cloudflare (DNS + WAF + CDN + SSL)     │
  │  Modo SSL: Full (strict)                │
  └────────────────────┬────────────────────┘
                       │  HTTPS (Cloudflare Origin Cert, 15 anos)
                       │  /etc/cloudflare-ssl/cert.pem + key.pem
                       ▼
  ┌─────────────────────────────────────────────────────┐
  │  AWS Lightsail — Ubuntu 22.04                       │
  │  IP estatico (apenas Cloudflare consegue alcançar)  │
  │                                                     │
  │  Stack Docker (docker-compose.prod.yml):            │
  │  ┌─────────────────────────────────────────────┐   │
  │  │  nginx        80/443, termina SSL           │   │
  │  │     │                                        │   │
  │  │     ├─→ frontend (nginx servindo React)     │   │
  │  │     └─→ backend  (FastAPI/uvicorn :8000)    │   │
  │  │                                              │   │
  │  │  worker (Celery, queue: conferencia)         │   │
  │  │  redis  (broker do Celery)                   │   │
  │  └─────────────────────────────────────────────┘   │
  └─────────────────────┬───────────────────────────────┘
                        │  porta 5432 (VPC AWS)
                        ▼
  ┌─────────────────────────────────────────┐
  │  AWS RDS — PostgreSQL 16 (gerenciado)   │
  │  Backups automaticos, multi-AZ          │
  └─────────────────────────────────────────┘
```

**Por que essa arquitetura?**
- **Cloudflare** protege contra DDoS, oculta o IP real do Lightsail e termina TLS para o visitante. O certificado Origin do Cloudflare na VM é válido por 15 anos — não precisa do certbot/Let's Encrypt.
- **Lightsail** é mais barato que EC2 para cargas previsíveis e inclui IP estático e firewall simplificado.
- **RDS** gerencia backups automáticos, patches e alta disponibilidade do banco. Postgres **não roda na VM** — toda persistência vai pro RDS via `DATABASE_URL`.

**Volumes Docker persistentes na VM:**
- `uploads_data` → `/app/data/uploads` (PDFs de ficha financeira)
- `hars_data` → `/app/data/hars` (HARs de cada tenant para o scraper web)

Backups desses volumes não são automáticos — precisam ser feitos manualmente (ver seção 7).

---

## Pré-requisitos (antes de começar)

Antes de iniciar, certifique-se de ter:

- [ ] Conta AWS ativa com permissões de Lightsail e RDS
- [ ] Domínio `vefagos.com.br` já registrado em qualquer registrador (ex: Registro.br, GoDaddy, etc.)
- [ ] Conta no Cloudflare (gratuita): https://dash.cloudflare.com
- [ ] Conta no GitHub com o repositório do projeto (privado ou público)
- [ ] Acesso SSH no seu computador local (`ssh` disponível no terminal)

---

## PARTE 1 — AWS RDS: Criar o Banco de Dados

### 1.1 Acessar o Console RDS

1. Acesse https://console.aws.amazon.com/rds
2. No canto superior direito, selecione a **região** onde vai criar tudo. Escolha **us-east-1 (N. Virginia)** ou **sa-east-1 (São Paulo)** — use a mesma região para o Lightsail e o RDS.

### 1.2 Criar a instância RDS

1. Clique em **"Create database"**
2. Escolha **"Standard create"**
3. **Engine:** PostgreSQL
4. **Engine version:** PostgreSQL 16.x (escolha a versão mais recente disponível)
5. **Templates:** Free tier (se elegível) ou Production
6. **Settings:**
   - **DB instance identifier:** `esocial-db`
   - **Master username:** `esocial`
   - **Master password:** Crie uma senha forte (mínimo 16 caracteres, letras maiúsculas, minúsculas, números e símbolos). **Anote essa senha — você vai precisar dela.**
7. **Instance configuration:**
   - **DB instance class:** `db.t3.micro` (suficiente para começar; upgrade depois se necessário)
8. **Storage:**
   - **Storage type:** gp3
   - **Allocated storage:** 20 GB
   - Marque **"Enable storage autoscaling"** com máximo de 100 GB
9. **Connectivity:**
   - **VPC:** Use a VPC padrão (Default VPC)
   - **DB subnet group:** default
   - **Public access:** **Yes** (vamos restringir quem pode acessar via Security Group)
   - **VPC security group:** Selecione **"Create new"**, nomeie `esocial-rds-sg`
   - **Availability zone:** Sem preferência
   - **Database port:** 5432
10. **Database authentication:** Password authentication
11. **Additional configuration:**
    - **Initial database name:** `esocial_conf`
    - **Backup retention period:** 7 days
    - **Enable automated backups:** marcado
    - **Backup window:** Deixe automático
    - **Enable deletion protection:** Marque em produção
12. Clique em **"Create database"**

A criação leva de 5 a 10 minutos. Enquanto aguarda, continue para a próxima etapa.

### 1.3 Anotar o endpoint do RDS

Após a instância estar **Available**:
1. Clique no nome da instância (`esocial-db`)
2. Na aba **"Connectivity & security"**, anote o **Endpoint** — ele tem o formato:
   ```
   esocial-db.xxxxxxxxxxxx.us-east-1.rds.amazonaws.com
   ```
   Você vai usar esse endereço na variável `DATABASE_URL` mais tarde.

---

## PARTE 2 — AWS Lightsail: Criar o Servidor da Aplicação

### 2.1 Criar a instância Lightsail

1. Acesse https://lightsail.aws.amazon.com
2. Clique em **"Create instance"**
3. **Instance location:** Selecione a **mesma região** escolhida para o RDS
4. **Select a platform:** Linux/Unix
5. **Select a blueprint:** OS Only → **Ubuntu 22.04 LTS**
6. **Choose your instance plan:**
   - Recomendado: **$20/mês** (4 GB RAM, 2 vCPUs, 80 GB SSD) — suporta bem Docker com múltiplos serviços
   - Mínimo viável: **$10/mês** (2 GB RAM) — pode ter lentidão nos builds
7. **Identify your instance:** nomeie `esocial-app`
8. Clique em **"Create instance"**

### 2.2 Criar e anexar um IP estático

Por padrão, o Lightsail usa um IP dinâmico que muda ao reiniciar. Precisamos de um IP fixo:

1. No painel Lightsail, clique na aba **"Networking"**
2. Clique em **"Create static IP"**
3. Selecione a instância `esocial-app`
4. Nomeie `esocial-static-ip`
5. Clique em **"Create and attach"**
6. **Anote o IP estático** — você vai precisar dele para configurar o Cloudflare e o RDS.

### 2.3 Configurar o Firewall do Lightsail

O Lightsail tem seu próprio firewall (separado do UFW do Ubuntu). Você precisa abrir as portas necessárias:

1. Na instância `esocial-app`, clique na aba **"Networking"**
2. Na seção **"IPv4 Firewall"**, adicione as seguintes regras clicando em **"+ Add rule"**:

| Application | Protocol | Port | Source |
|-------------|----------|------|--------|
| SSH | TCP | 22 | Any IPv4 (ou restrinja ao seu IP) |
| HTTP | TCP | 80 | Any IPv4 |
| HTTPS | TCP | 443 | Any IPv4 |

> **Dica de segurança:** Para a porta 22 (SSH), se você tem um IP fixo na sua casa/escritório, restrinja somente ao seu IP em vez de "Any IPv4". Isso impede tentativas de força bruta.

3. Clique em **"Save"** após adicionar cada regra.

### 2.4 Configurar o Security Group do RDS para aceitar conexões do Lightsail

Agora precisamos liberar a porta 5432 do RDS exclusivamente para o IP do Lightsail:

1. No Console AWS, acesse **VPC → Security Groups** (ou EC2 → Security Groups)
2. Encontre o security group `esocial-rds-sg` criado anteriormente
3. Clique em **"Inbound rules"** → **"Edit inbound rules"**
4. Clique em **"Add rule"**:
   - **Type:** PostgreSQL
   - **Protocol:** TCP
   - **Port range:** 5432
   - **Source:** Custom → Cole o **IP estático do Lightsail** seguido de `/32`
     Exemplo: `54.123.45.67/32`
5. Remova qualquer outra regra de entrada que exista (especialmente `0.0.0.0/0`)
6. Clique em **"Save rules"**

> **Por quê `/32`?** O `/32` significa que estamos liberando acesso para exatamente **um** IP (o do Lightsail), e não para uma faixa de endereços.

### 2.5 Testar a conexão ao RDS a partir do Lightsail

1. Conecte-se ao Lightsail via SSH. Há duas formas:
   - **Pelo navegador:** Na instância, clique em **"Connect using SSH"**
   - **Pelo terminal local:**
     ```bash
     # Baixe a chave SSH do Lightsail: Account → SSH keys → Download
     chmod 400 ~/Downloads/LightsailDefaultKey-us-east-1.pem
     ssh -i ~/Downloads/LightsailDefaultKey-us-east-1.pem ubuntu@IP_ESTATICO_DO_LIGHTSAIL
     ```

2. No Lightsail, teste a conexão ao RDS:
   ```bash
   # Instalar cliente psql para testar
   sudo apt update && sudo apt install -y postgresql-client-16

   # Testar conexão (substitua os valores)
   psql -h SEU_ENDPOINT_RDS.rds.amazonaws.com \
        -U esocial \
        -d esocial_conf \
        -c "SELECT version();"
   ```
   
   Digite a senha quando solicitado. Se aparecer a versão do PostgreSQL, a conexão está funcionando.

---

## PARTE 3 — Cloudflare: DNS e Certificado SSL

### 3.1 Adicionar o domínio vefagos.com.br ao Cloudflare

1. Acesse https://dash.cloudflare.com e faça login
2. Clique em **"Add a Site"**
3. Digite `vefagos.com.br` e clique em **"Add site"**
4. Selecione o plano **Free** e clique em **"Continue"**
5. O Cloudflare vai escanear seus registros DNS existentes. Clique em **"Continue"**
6. O Cloudflare vai mostrar os **nameservers** que você precisa configurar no seu registrador. Serão dois endereços no formato:
   ```
   nome.ns.cloudflare.com
   nina.ns.cloudflare.com
   ```
   **Anote esses dois nameservers.**

### 3.2 Atualizar os nameservers no seu registrador de domínio

O processo varia conforme o registrador:

**Se o domínio está no Registro.br:**
1. Acesse https://registro.br e faça login
2. Clique no domínio `vefagos.com.br`
3. Clique em **"Editar Domínio"**
4. Na seção **"Servidores DNS"**, remova os servidores atuais e adicione os dois do Cloudflare
5. Salve as alterações

**Se o domínio está em outro registrador:** Procure pela seção "Nameservers" ou "DNS" nas configurações do domínio e substitua pelos dois nameservers do Cloudflare.

> **Importante:** A propagação dos nameservers pode levar de 15 minutos até 48 horas. O Cloudflare vai enviar um e-mail quando a transferência for confirmada. Você pode verificar o status em https://dash.cloudflare.com.

### 3.3 Criar registro DNS apontando para o Lightsail

Após o Cloudflare confirmar que o domínio foi transferido:

1. No painel do Cloudflare, clique no domínio `vefagos.com.br`
2. Clique em **"DNS"** no menu lateral
3. Clique em **"Add record"**:
   - **Type:** A
   - **Name:** `@` (representa o domínio raiz `vefagos.com.br`)
   - **IPv4 address:** IP estático do Lightsail
   - **Proxy status:** Deixe **laranja** (Proxied) — isso ativa a proteção Cloudflare
   - **TTL:** Auto
4. Clique em **"Save"**

5. Adicione também o subdomínio `www`:
   - **Type:** CNAME
   - **Name:** `www`
   - **Target:** `vefagos.com.br`
   - **Proxy status:** Proxied (laranja)
   - **TTL:** Auto

### 3.4 Configurar o modo SSL no Cloudflare

1. No painel do Cloudflare, clique em **"SSL/TLS"** no menu lateral
2. Clique em **"Overview"**
3. Selecione o modo **"Full (strict)"**

> **Por que "Full (strict)"?** 
> - **Flexible:** Cloudflare → seu servidor usa HTTP (inseguro, não use)
> - **Full:** Usa HTTPS mas não valida o certificado do servidor
> - **Full (strict):** Usa HTTPS e valida o certificado — é a opção mais segura e é o que vamos usar com o certificado Origin do Cloudflare

### 3.5 Criar o Certificado Origin do Cloudflare

O certificado Origin é um certificado SSL emitido pelo Cloudflare para ser instalado no seu servidor. Ele é gratuito, válido por 15 anos, e funciona perfeitamente com o modo "Full (strict)".

1. No painel Cloudflare, clique em **"SSL/TLS"** → **"Origin Server"**
2. Clique em **"Create Certificate"**
3. Configurações:
   - **Private key type:** RSA (2048)
   - **Hostnames:** Deixe os padrões `vefagos.com.br` e `*.vefagos.com.br`
   - **Certificate Validity:** 15 years
4. Clique em **"Create"**

5. Você verá dois campos:
   - **Origin Certificate** (começa com `-----BEGIN CERTIFICATE-----`)
   - **Private Key** (começa com `-----BEGIN PRIVATE KEY-----`)

6. **Copie e salve os dois imediatamente** — a chave privada não será mostrada novamente. Salve em arquivos temporários no seu computador:
   - `cloudflare-cert.pem` (o certificado)
   - `cloudflare-key.pem` (a chave privada)

---

## PARTE 4 — Lightsail: Configurar o Servidor

### 4.1 Instalar Docker no Lightsail

Conecte-se ao Lightsail via SSH e execute:

```bash
# Atualizar o sistema
sudo apt update && sudo apt upgrade -y

# Instalar dependências
sudo apt install -y ca-certificates curl gnupg lsb-release git

# Instalar Docker (script oficial)
curl -fsSL https://get.docker.com | sh

# Adicionar o usuário ubuntu ao grupo docker
# (assim você não precisa usar sudo em cada comando docker)
sudo usermod -aG docker ubuntu

# IMPORTANTE: Desconecte e reconecte ao SSH para o grupo entrar em efeito
exit
```

Reconecte ao SSH e verifique:
```bash
ssh -i ~/Downloads/LightsailDefaultKey-us-east-1.pem ubuntu@IP_ESTATICO

# Verificar que Docker está funcionando sem sudo
docker --version
docker compose version
```

Esperado: algo como `Docker version 26.x.x` e `Docker Compose version v2.x.x`.

### 4.2 Clonar o repositório

```bash
# Clonar o repositório (substitua pela URL do seu repositório)
git clone https://github.com/SEU_USUARIO/ferramentaesocial.git ~/ferramenta-esocial
cd ~/ferramenta-esocial

# Verificar que os arquivos estão lá
ls -la
```

Se o repositório for **privado**, você vai precisar de um Personal Access Token do GitHub:
```bash
# Use a URL com token:
git clone https://SEU_TOKEN@github.com/SEU_USUARIO/ferramentaesocial.git ~/ferramenta-esocial

# Ou configure uma chave SSH no Lightsail:
ssh-keygen -t ed25519 -C "lightsail-esocial"
cat ~/.ssh/id_ed25519.pub
# Adicione essa chave pública em GitHub → Settings → SSH and GPG keys
```

### 4.3 Instalar o certificado Cloudflare no servidor

Vamos copiar os arquivos de certificado do seu computador para o Lightsail:

```bash
# No seu computador local (não no SSH):
scp -i ~/Downloads/LightsailDefaultKey-us-east-1.pem \
    cloudflare-cert.pem cloudflare-key.pem \
    ubuntu@IP_ESTATICO:/tmp/
```

De volta no SSH do Lightsail:
```bash
# Criar pasta para os certificados
sudo mkdir -p /etc/cloudflare-ssl

# Mover e proteger os arquivos
sudo mv /tmp/cloudflare-cert.pem /etc/cloudflare-ssl/cert.pem
sudo mv /tmp/cloudflare-key.pem  /etc/cloudflare-ssl/key.pem

# Restringir permissões (só root lê a chave privada)
sudo chmod 644 /etc/cloudflare-ssl/cert.pem
sudo chmod 600 /etc/cloudflare-ssl/key.pem
sudo chown root:root /etc/cloudflare-ssl/cert.pem /etc/cloudflare-ssl/key.pem
```

### 4.4 Atualizar o nginx.conf para usar o certificado Cloudflare

O `nginx/nginx.conf` versionado no repositório aponta para caminhos do Let's Encrypt (configuração histórica). Em produção, usamos o **Origin Certificate da Cloudflare**, montado em `/etc/cloudflare-ssl/`. Substitua o arquivo pelo conteúdo abaixo — esse é o conteúdo **idêntico ao que está rodando hoje** em `vefagos.com.br`.

```bash
nano ~/ferramenta-esocial/nginx/nginx.conf
```

Substitua tudo por:

```nginx
server {
    listen 80;
    server_name vefagos.com.br www.vefagos.com.br;

    # Atras do Cloudflare, redirecionar HTTP -> HTTPS
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name vefagos.com.br www.vefagos.com.br;

    # Certificado Origin emitido pela Cloudflare (validade longa, ate 15 anos)
    ssl_certificate     /etc/cloudflare-ssl/cert.pem;
    ssl_certificate_key /etc/cloudflare-ssl/key.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_ciphers         HIGH:!aNULL:!MD5;

    # Frontend (React build servido pelo nginx interno do servico frontend)
    location / {
        proxy_pass http://frontend:80;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # API (FastAPI). client_max_body_size 51M acomoda PDFs grandes da ficha financeira.
    location /api/ {
        proxy_pass http://backend:8000;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        client_max_body_size 51M;
    }
}
```

Salve com `Ctrl+O`, `Enter`, `Ctrl+X`.

> **Melhoria opcional (não está em produção hoje):** se quiser que `X-Real-IP` carregue o IP do visitante real em vez do IP do Cloudflare, adicione `real_ip_header CF-Connecting-IP;` dentro do bloco 443 e configure `set_real_ip_from` com os ranges do Cloudflare. Sem isso, todos os logs do nginx e do FastAPI mostram IPs do edge da Cloudflare (~104.21.x.x), não o do visitante final.

### 4.5 Atualizar docker-compose.prod.yml com o estado canônico de produção

O `docker-compose.prod.yml` versionado no repositório monta `/etc/letsencrypt` e `/var/www/certbot` (configuração histórica). Em produção, montamos apenas `/etc/cloudflare-ssl`. Substitua o arquivo pelo conteúdo abaixo — esse é o conteúdo **idêntico ao que está rodando hoje** em `vefagos.com.br`.

```bash
nano ~/ferramenta-esocial/docker-compose.prod.yml
```

Substitua tudo por:

```yaml
# Compose de producao — usado na VM Lightsail (aplicacao).
# Postgres fica no AWS RDS (gerenciado, externo). DATABASE_URL configurada no .env.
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
      - /etc/cloudflare-ssl:/etc/cloudflare-ssl:ro

volumes:
  uploads_data:
  hars_data:
```

Salve e feche.

> **Por que essa é a única fonte de verdade:** se o conteúdo do compose ou do nginx.conf na VM divergir do que está aqui (ou no repositório), você vai esbarrar exatamente no problema que travou o sistema com o erro "Web server is down" (Cloudflare 521): o nginx tenta carregar um cert que não existe, o container morre em loop e o Cloudflare não consegue completar o handshake TCP. Manter os dois arquivos versionados e idênticos à VM evita esse trilho.

### 4.6 Criar o arquivo .env

Este arquivo contém todas as variáveis de ambiente da aplicação. **Nunca commite esse arquivo no GitHub.**

```bash
cd ~/ferramenta-esocial

# Gerar SECRET_KEY e FERNET_KEY automaticamente
SECRET_KEY=$(openssl rand -hex 32)
FERNET_KEY=$(docker run --rm python:3.12-slim sh -c \
  "pip install -q cryptography && python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"

# Criar o arquivo .env
cat > .env <<EOF
# Banco de dados (RDS)
DATABASE_URL=postgresql+psycopg2://esocial:SENHA_DO_RDS_AQUI@SEU_ENDPOINT_RDS.rds.amazonaws.com:5432/esocial_conf

# Redis (local no container)
REDIS_URL=redis://redis:6379/0

# Chaves de segurança (geradas automaticamente acima)
SECRET_KEY=${SECRET_KEY}
FERNET_KEY=${FERNET_KEY}

# API da Anthropic (para o parser IA fallback)
ANTHROPIC_API_KEY=sk-ant-COLOQUE_SUA_CHAVE_AQUI

# Diretórios de dados (dentro dos containers)
UPLOADS_DIR=/app/data/uploads
HARS_DIR=/app/data/hars
EOF

echo "Arquivo .env criado. Conteúdo (sem valores sensíveis):"
grep -E "^[A-Z_]+=" .env | sed 's/=.*/=***/' 
```

**Edite o .env** para substituir os valores placeholder:
```bash
nano .env
```

Substitua:
- `SENHA_DO_RDS_AQUI` → a senha que você definiu ao criar o RDS
- `SEU_ENDPOINT_RDS` → o endpoint copiado do Console RDS (ex: `esocial-db.xxxx.us-east-1.rds.amazonaws.com`)
- `sk-ant-COLOQUE_SUA_CHAVE_AQUI` → sua chave da API da Anthropic (https://console.anthropic.com)

**Proteja o arquivo .env:**
```bash
chmod 600 .env
```

---

## PARTE 5 — Subir a Aplicação

### 5.1 Primeiro build

```bash
cd ~/ferramenta-esocial

# Build de todas as imagens (pode levar 5-10 minutos na primeira vez)
docker compose -f docker-compose.prod.yml build

# Subir todos os serviços
docker compose -f docker-compose.prod.yml up -d

# Acompanhar os logs para ver se tudo subiu sem erro
docker compose -f docker-compose.prod.yml logs -f --tail=50
```

Pressione `Ctrl+C` para parar de acompanhar os logs quando ver `Application startup complete.`

### 5.2 Verificar que os serviços estão rodando

```bash
docker compose -f docker-compose.prod.yml ps
```

Esperado — todos com status `Up` ou `healthy`:
```
NAME                STATUS
esocial_backend     Up (healthy) 
esocial_worker      Up
esocial_frontend    Up
esocial_nginx       Up
esocial_redis       Up (healthy)
```

Se algum serviço estiver com `Exit` ou `Restarting`:
```bash
# Atencao: docker compose logs usa o NOME DO SERVICO (backend, nginx, ...),
# nao o container_name (esocial_backend, esocial_nginx, ...).
docker compose -f docker-compose.prod.yml logs backend --tail=50
docker compose -f docker-compose.prod.yml logs nginx --tail=50
```

**Container parou e nao aparece mais em `ps`?** Use `ps -a` para ver containers em estado `Exited`. Veja a seção de Solução de Problemas no fim do guia para o caso "Web server is down" / Cloudflare 521.

### 5.3 Rodar as migrações do banco de dados

```bash
docker compose -f docker-compose.prod.yml exec backend alembic upgrade head
```

Esperado:
```
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, ...
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, ...
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, ...
INFO  [alembic.runtime.migration] Running upgrade 0003_apenas_baixar_xmls -> 0004, ...
```

Se houver erro de conexão com o banco, verifique:
1. O endpoint no `.env` está correto?
2. O security group do RDS permite conexão do IP do Lightsail?
3. A senha está correta?

### 5.4 Criar o usuário superadmin

```bash
docker compose -f docker-compose.prod.yml exec backend \
  python -m scripts.criar_usuario \
  --nome-tenant "Sistema" \
  --cnpj-tenant 00000000000191 \
  --email admin@vefagos.com.br \
  --senha DEFINA_UMA_SENHA_FORTE_AQUI \
  --nome "Administrador" \
  --superadmin
```

**Anote a senha do admin** em local seguro. Essa é a conta que vai criar escritórios, prefeituras e usuários no sistema.

### 5.5 Verificar o sistema no navegador

Abra `https://vefagos.com.br` no seu navegador.

Você deve ver a tela de login do sistema. Faça login com `admin@vefagos.com.br` e a senha criada no passo anterior.

**Se o navegador mostrar aviso de SSL:**
- Aguarde alguns minutos — o Cloudflare pode levar alguns minutos para propagar
- Verifique se o modo SSL no Cloudflare está em "Full (strict)" (não "Flexible")
- Verifique se o nginx está usando os arquivos corretos: `docker compose -f docker-compose.prod.yml exec nginx nginx -t`

---

## PARTE 6 — Após o Deploy

### 6.1 Atualizar o sistema após mudanças no código

Sempre que você fizer `git push` de novas versões, atualize o servidor assim:

```bash
cd ~/ferramenta-esocial

# 1. Baixar as mudanças do GitHub
git pull origin main

# 2. Confirme que nada local divergiu (nginx.conf e compose devem estar limpos)
git status

# 3. Rebuild e restart
docker compose -f docker-compose.prod.yml up -d --build

# 4. Confirmar que tudo subiu (use -a para ver containers Exited tambem)
docker compose -f docker-compose.prod.yml ps -a

# 5. Rodar migrações (só faz algo se houver migração nova)
docker compose -f docker-compose.prod.yml exec backend alembic upgrade head
```

**Avisar usuários:** o frontend é build-time (estáticos servidos pelo nginx do container `frontend`). Quem está com a aba aberta continua executando o JS antigo até dar reload — peça para o escritório fazer **Ctrl+Shift+R** após cada deploy.

**Se algum container ficar em `Exited` ou `Restarting` depois do `up`:**
```bash
docker compose -f docker-compose.prod.yml logs <servico> --tail=80
docker compose -f docker-compose.prod.yml up -d --force-recreate --build <servico>
```

**Se quiser zero risco de container preso em estado antigo (sacrifica ~30s de downtime):**
```bash
docker compose -f docker-compose.prod.yml down
docker compose -f docker-compose.prod.yml up -d --build
```

### 6.2 Ver logs em tempo real

```bash
# Todos os serviços
docker compose -f docker-compose.prod.yml logs -f

# Só o backend
docker compose -f docker-compose.prod.yml logs -f backend

# Só o worker Celery
docker compose -f docker-compose.prod.yml logs -f worker
```

### 6.3 Reiniciar um serviço específico

```bash
# Reiniciar só o backend (sem parar os outros)
docker compose -f docker-compose.prod.yml restart backend

# Reiniciar tudo
docker compose -f docker-compose.prod.yml restart
```

### 6.4 Backup do banco de dados (RDS)

O RDS já faz backups automáticos diários (configuramos 7 dias de retenção). Para fazer um backup manual:

1. Acesse o Console RDS em https://console.aws.amazon.com/rds
2. Clique na instância `esocial-db`
3. Clique em **"Actions"** → **"Take snapshot"**
4. Nomeie o snapshot (ex: `esocial-antes-atualizacao-20260505`)
5. Clique em **"Take snapshot"**

Para restaurar um backup: Clique no snapshot → **"Restore snapshot"** → cria uma nova instância com os dados daquele momento.

### 6.5 Monitorar o uso de recursos no Lightsail

1. Acesse https://lightsail.aws.amazon.com
2. Clique na instância `esocial-app`
3. Clique na aba **"Metrics"**
4. Você pode ver uso de CPU, memória, rede e disco

Se a CPU ficar consistentemente acima de 80%, considere fazer upgrade do plano Lightsail em **"Change plan"**.

---

## PARTE 7 — Segurança e Manutenção

### 7.1 Atualizar o sistema operacional do Lightsail

Execute mensalmente:
```bash
sudo apt update && sudo apt upgrade -y
sudo reboot
```

Após o reboot (aguarde 2 minutos):
```bash
cd ~/ferramenta-esocial
docker compose -f docker-compose.prod.yml up -d
```

### 7.2 Configurar alertas de billing na AWS

Para evitar surpresas na fatura:
1. Acesse https://console.aws.amazon.com/billing
2. Clique em **"Budgets"** → **"Create budget"**
3. Crie um alerta para quando os gastos passarem de R$ 200/mês (ou o valor que fizer sentido para você)

### 7.3 Verificar se o certificado Cloudflare está válido

O certificado Origin do Cloudflare é válido por 15 anos. Não precisa de renovação automática. Mas verifique anualmente em:

Cloudflare Dashboard → SSL/TLS → Origin Server → sua instância

### 7.4 Verificar .gitignore

Antes de cada `git push`, confirme que arquivos sensíveis não foram adicionados:
```bash
git status
```

Nunca deve aparecer `.env`, `*.pfx`, `fluxo.har` na lista de arquivos não rastreados que foram adicionados ao stage. O `.gitignore` do projeto já bloqueia esses arquivos.

### 7.5 Manter o repositório como fonte de verdade de produção

A regra de ouro: **o conteúdo de `nginx/nginx.conf` e `docker-compose.prod.yml` no repositório deve ser idêntico ao que roda na VM.** Edições manuais na VM se perdem em rebuilds e em git pulls — e quando se perdem, o sistema cai com 521 (caso real que travou produção em 2026-05-08).

Para auditar periodicamente:

```bash
# Na VM
cd ~/ferramenta-esocial
git status                                 # nao deve listar nginx.conf nem compose como modificados
git diff nginx/nginx.conf                  # deve estar vazio
git diff docker-compose.prod.yml           # deve estar vazio
```

Se aparecer alguma diferença, escolha um caminho:
1. **A diferença é certa** — commit e push:
   ```bash
   git add nginx/nginx.conf docker-compose.prod.yml
   git commit -m "infra: alinhar arquivos com estado de producao"
   git push
   ```
2. **A diferença é errada** — restaurar do repositório:
   ```bash
   git checkout HEAD -- nginx/nginx.conf docker-compose.prod.yml
   docker compose -f docker-compose.prod.yml up -d --force-recreate --build
   ```

Em qualquer caso, **nunca deixe a VM divergir silenciosamente do repositório**.

---

## Resumo de Valores Importantes

Anote esses valores em local seguro (ex: gerenciador de senhas):

| Item | Valor |
|------|-------|
| IP estático do Lightsail | `__________` |
| Endpoint RDS | `esocial-db._____.rds.amazonaws.com` |
| Senha master RDS | `__________` |
| E-mail superadmin | `admin@vefagos.com.br` |
| Senha superadmin | `__________` |
| Chave SSH Lightsail | `~/Downloads/LightsailDefaultKey-*.pem` |

---

## Solução de Problemas Comuns

### "Web server is down" / Cloudflare error 521

Cloudflare mostra a página "Web server is down" com host marcado em vermelho. Significa que o Cloudflare conseguiu fazer DNS mas **não conseguiu abrir TCP** no nginx da VM. Quase sempre é o container nginx em loop de crash.

```bash
# 1. Ver containers parados (sem -a, ps esconde os Exited)
docker compose -f docker-compose.prod.yml ps -a

# 2. Logs do nginx
docker compose -f docker-compose.prod.yml logs nginx --tail=80

# 3. Forçar recriacao
docker compose -f docker-compose.prod.yml up -d --force-recreate --build nginx

# 4. Ainda fala "cannot load certificate"? Confirme o volume:
sudo ls -la /etc/cloudflare-ssl/                   # cert.pem e key.pem devem existir
docker inspect esocial_nginx --format '{{ json .Mounts }}' | python3 -m json.tool
```

**Causa raiz frequente:** o `nginx/nginx.conf` ou o `docker-compose.prod.yml` na VM diverge do que está no repositório. Por exemplo, alguém edita o nginx.conf manualmente apontando pra `/etc/cloudflare-ssl/cert.pem` mas esquece de adicionar o volume no compose. Resultado: o nginx rebuilda, tenta ler o cert, não acha, morre. Solução estrutural: garantir que os arquivos versionados (4.4 e 4.5 deste guia) refletem exatamente o estado da VM.

### "Site não abre / ERR_CONNECTION_REFUSED"
- Verifique se os serviços Docker estão rodando: `docker compose -f docker-compose.prod.yml ps`
- Verifique se o firewall do Lightsail tem as portas 80 e 443 abertas
- Verifique se o DNS do Cloudflare aponta para o IP correto
- Confirme que o Cloudflare está em modo **proxied** (nuvem laranja), não DNS only

### "Bad Gateway" (502)
- O nginx está rodando mas o backend não. Veja: `docker compose -f docker-compose.prod.yml logs backend`
- Geralmente causado por erro na variável `DATABASE_URL` no `.env` (endpoint RDS errado, senha errada, security group bloqueando)

### "SSL_ERROR_RX_RECORD_TOO_LONG" ou aviso de certificado
- Certifique-se que o modo SSL no Cloudflare está em **Full (strict)** (não "Flexible" e não "Full")
- Confirme `docker compose -f docker-compose.prod.yml exec nginx nginx -t`

### "Connection refused" ao banco de dados
- Verifique o endpoint RDS no `.env`
- Verifique se o security group do RDS permite conexão do IP do Lightsail na porta 5432
- Na VM: `nc -vz SEU_ENDPOINT_RDS 5432` — se não conectar, é problema de security group

### Container `esocial_postgres` aparece sem estar declarado no compose

Sintoma: `docker compose -f docker-compose.prod.yml ps` lista `esocial_postgres` mesmo o `.prod.yml` não declarando esse serviço. Causa: alguém rodou em algum momento `docker compose -f docker-compose.yml up` (o de dev, que tem postgres) na mesma pasta. O Compose project name vem do nome da pasta, então o container fica "preso" ao projeto.

```bash
# Confirmar se ele esta sendo usado pela aplicacao (deve ser nao — DATABASE_URL aponta pro RDS)
docker compose -f docker-compose.prod.yml exec backend env | grep DATABASE_URL

# Se nao esta em uso, remover de vez
docker stop esocial_postgres && docker rm esocial_postgres
```

Isso libera ~100-200 MB de RAM e a porta 5432 (que estava sendo publicada na 0.0.0.0:5432, o que é potencialmente um vetor de ataque mesmo com o firewall do Lightsail bloqueando).

### `docker compose up -d --build` não pega minhas mudanças

- Confirme que você fez `git pull` no diretório do projeto. O `--build` rebuilda a imagem com o que está **no diretório local** — se o código novo está só no GitHub e você não pulou, o build vai usar o código antigo.
- Confirme que o `git pull` não criou conflito silencioso. Edições manuais não commitadas no `nginx.conf` ou no `docker-compose.prod.yml` impedem o pull de aplicar mudanças nesses arquivos.
- Use `docker compose -f docker-compose.prod.yml up -d --force-recreate --build` para forçar reconstrução.

"""Schemas Pydantic para request/response da API."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    senha: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    email: EmailStr
    nome: str
    papel: str
    ativo: bool
    criado_em: datetime
    superadmin: bool = False
    prefeitura_id: uuid.UUID | None = None


class CertificadoOut(BaseModel):
    """Detalhes publicos do certificado. Nunca inclui a senha."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome_prefeitura: str
    cnpj_prefeitura: str
    valido_ate: date
    criado_em: datetime


class HarOut(BaseModel):
    """Metadados do HAR cadastrado para o scraper web."""

    model_config = ConfigDict(from_attributes=True)

    template_index: int
    template_cpf: str
    template_competencia: str
    atualizado_em: datetime


class UploadOut(BaseModel):
    """Detalhes do upload de ficha financeira."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome_arquivo: str
    tamanho_bytes: int | None
    parser_detectado: str | None
    status: str
    criado_em: datetime


class ExecucaoCreate(BaseModel):
    """Payload de criacao de execucao.

    Competencias no formato YYYY-MM. Periodo maximo: 12 meses.
    `cookie` e o valor do cabecalho Cookie copiado do Chrome autenticado;
    e obrigatorio porque a sessao do eSocial expira em horas.

    Quando `apenas_baixar_xmls=True`, o sistema baixa os XMLs e finaliza —
    `upload_id` e ignorado. Quando `False` (default), `upload_id` e
    obrigatorio porque a Fase C precisa da ficha para confrontar.
    """

    competencia_inicio: str
    competencia_fim: str
    servidores_ids: list[uuid.UUID]
    cookie: str
    upload_id: uuid.UUID | None = None
    apenas_baixar_xmls: bool = False


class ExecucaoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    periodo_inicio: date
    periodo_fim: date
    cnpj_prefeitura: str
    upload_id: uuid.UUID | None
    status: str
    progresso: dict
    iniciado_em: datetime | None
    concluido_em: datetime | None
    criado_em: datetime


class ProgressoOut(BaseModel):
    """Resposta do endpoint de polling /api/execucoes/{id}/progresso."""

    id: uuid.UUID
    status: str
    progresso: dict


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


# --- Servidores -----------------------------------------------------------


class ServidorCreate(BaseModel):
    cpf: str
    nome: str | None = None
    matricula: str | None = None
    ativo: bool = True


class ServidorUpdate(BaseModel):
    nome: str | None = None
    matricula: str | None = None
    ativo: bool | None = None


class ServidorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cpf: str
    nome: str | None
    matricula: str | None
    ativo: bool
    criado_em: datetime


class ServidorListagem(BaseModel):
    total: int
    pagina: int
    por_pagina: int
    itens: list[ServidorOut]


class ImportacaoCsvResultado(BaseModel):
    criados: int
    ignorados_duplicados: int
    ignorados_invalidos: int


class DependenteCreate(BaseModel):
    cpf_dep: str | None = None
    nome: str | None = None
    dep_irrf: bool = False


class DependenteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cpf_dep: str | None
    nome: str | None
    dep_irrf: bool
    criado_em: datetime


# --- Deducao por dependente -----------------------------------------------


class DeducaoVigencia(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    valor: float
    vigencia_inicio: date
    vigencia_fim: date | None


class DeducaoResponse(BaseModel):
    valor_vigente: float | None
    historico: list[DeducaoVigencia]


class DeducaoCreate(BaseModel):
    valor: float
    vigencia_inicio: date


# --- Relatorios -----------------------------------------------------------


class ResumoRelatorio(BaseModel):
    execucao_id: uuid.UUID
    status: str
    total_resultados: int
    ok: int
    divergentes: int
    ausente_xml: int
    ausente_ficha: int
    erros: int
    competencias: list[str]


class LinhaDivergencia(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    servidor_id: uuid.UUID
    cpf: str
    nome_servidor: str | None
    competencia: str
    secao: str
    campo: str
    campo_label: str
    val_esocial: float | None
    val_ficha: float | None
    delta: float | None


class LinhaResultado(BaseModel):
    """Uma linha por (servidor, competencia) na tabela final do relatorio.

    `mensal` e `decimo_terceiro` ja vem no formato ResultadoConfronto: dict
    de `{campo: {esocial, ficha, delta, status}}`. O frontend pinta a linha
    de verde (status=ok) ou vermelho (status=divergente) e usa `tem_xml`
    para habilitar/desabilitar o botao de download.
    """

    servidor_id: uuid.UUID
    cpf: str
    nome_servidor: str | None
    competencia: str
    status: str
    mensal: dict[str, dict] | None
    decimo_terceiro: dict[str, dict] | None
    tem_xml: bool

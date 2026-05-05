"""Modelos SQLAlchemy 2.x — todas as 11 tabelas da secao 4 do SPEC."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    cnpj: Mapped[str] = mapped_column(String(14), unique=True, nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    usuarios: Mapped[list["Usuario"]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
    prefeituras: Mapped[list["Prefeitura"]] = relationship(back_populates="tenant", cascade="all, delete-orphan")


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


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    senha_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    papel: Mapped[str] = mapped_column(String(20), nullable=False, default="contador")
    superadmin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tenant: Mapped[Tenant] = relationship(back_populates="usuarios")


class Certificado(Base):
    __tablename__ = "certificados"
    __table_args__ = (UniqueConstraint("tenant_id", "cnpj_prefeitura", name="uq_cert_tenant_cnpj"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    cnpj_prefeitura: Mapped[str] = mapped_column(String(14), nullable=False)
    nome_prefeitura: Mapped[str] = mapped_column(String(200), nullable=False)
    pfx_criptografado: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    senha_criptografada: Mapped[str] = mapped_column(String(500), nullable=False)
    valido_ate: Mapped[date] = mapped_column(Date, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # HAR template do scraper web (cookie-run). Cadastrado junto do certificado
    # mas opcional — pode ser preenchido em chamada separada.
    har_storage_path: Mapped[Optional[str]] = mapped_column(String(500))
    har_template_index: Mapped[Optional[int]] = mapped_column(Integer)
    har_template_cpf: Mapped[Optional[str]] = mapped_column(String(20))
    har_template_competencia: Mapped[Optional[str]] = mapped_column(String(10))
    har_atualizado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)


class Configuracao(Base):
    __tablename__ = "configuracoes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    chave: Mapped[str] = mapped_column(String(100), nullable=False)
    valor: Mapped[str] = mapped_column(String(500), nullable=False)
    vigencia_inicio: Mapped[date] = mapped_column(Date, nullable=False)
    vigencia_fim: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Servidor(Base):
    __tablename__ = "servidores"
    __table_args__ = (UniqueConstraint("tenant_id", "cpf", name="uq_servidor_tenant_cpf"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    cpf: Mapped[str] = mapped_column(String(11), nullable=False)
    nome: Mapped[Optional[str]] = mapped_column(String(200))
    matricula: Mapped[Optional[str]] = mapped_column(String(50))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    dependentes: Mapped[list["Dependente"]] = relationship(back_populates="servidor", cascade="all, delete-orphan")


class Dependente(Base):
    __tablename__ = "dependentes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    servidor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("servidores.id", ondelete="CASCADE"), nullable=False
    )
    cpf_dep: Mapped[Optional[str]] = mapped_column(String(11))
    nome: Mapped[Optional[str]] = mapped_column(String(200))
    dep_irrf: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    servidor: Mapped[Servidor] = relationship(back_populates="dependentes")


class Upload(Base):
    __tablename__ = "uploads"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    nome_arquivo: Mapped[str] = mapped_column(String(300), nullable=False)
    tamanho_bytes: Mapped[Optional[int]] = mapped_column(Integer)
    parser_detectado: Mapped[Optional[str]] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="pendente")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Execucao(Base):
    __tablename__ = "execucoes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    cnpj_prefeitura: Mapped[str] = mapped_column(String(14), nullable=False)
    periodo_inicio: Mapped[date] = mapped_column(Date, nullable=False)
    periodo_fim: Mapped[date] = mapped_column(Date, nullable=False)
    upload_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("uploads.id"))
    status: Mapped[str] = mapped_column(String(20), default="pendente")
    progresso: Mapped[dict] = mapped_column(JSONB, default=dict)
    iniciado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    concluido_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Cookie de sessao do eSocial WEB criptografado com Fernet. Limpo apos a
    # execucao para reduzir janela de exposicao. Obrigatorio em tempo de criacao.
    cookie_criptografado: Mapped[Optional[str]] = mapped_column(Text)

    # Quando True, a execucao pula Fase A (parser da ficha) e Fase C
    # (confronto) — so baixa os XMLs e popula o cache_xml. Util para o
    # operador que quer adiantar os downloads antes de ter o PDF da folha.
    apenas_baixar_xmls: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class CacheXml(Base):
    __tablename__ = "cache_xml"
    __table_args__ = (
        UniqueConstraint("tenant_id", "servidor_id", "competencia", name="uq_cache_xml_tsc"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    servidor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("servidores.id"), nullable=False)
    competencia: Mapped[str] = mapped_column(String(7), nullable=False)
    xml_conteudo: Mapped[str] = mapped_column(Text, nullable=False)
    id_evento: Mapped[Optional[str]] = mapped_column(String(100))
    baixado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RegistroFicha(Base):
    __tablename__ = "registros_ficha"
    __table_args__ = (
        UniqueConstraint("tenant_id", "servidor_id", "competencia", "upload_id", name="uq_registro_ficha"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    upload_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("uploads.id"), nullable=False)
    servidor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("servidores.id"), nullable=False)
    competencia: Mapped[str] = mapped_column(String(7), nullable=False)
    dados: Mapped[dict] = mapped_column(JSONB, nullable=False)
    parser_usado: Mapped[Optional[str]] = mapped_column(String(50))
    ia_usado: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Resultado(Base):
    __tablename__ = "resultados"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    execucao_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("execucoes.id"), nullable=False)
    servidor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("servidores.id"), nullable=False)
    competencia: Mapped[str] = mapped_column(String(7), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    dados: Mapped[dict] = mapped_column(JSONB, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Divergencia(Base):
    __tablename__ = "divergencias"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False)
    prefeitura_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("prefeituras.id"), nullable=True)
    execucao_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("execucoes.id"), nullable=False)
    servidor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("servidores.id"), nullable=False)
    competencia: Mapped[str] = mapped_column(String(7), nullable=False)
    secao: Mapped[str] = mapped_column(String(20), nullable=False)
    campo: Mapped[str] = mapped_column(String(50), nullable=False)
    campo_label: Mapped[str] = mapped_column(String(100), nullable=False)
    val_esocial: Mapped[Optional[float]] = mapped_column(Numeric(12, 2))
    val_ficha: Mapped[Optional[float]] = mapped_column(Numeric(12, 2))
    delta: Mapped[Optional[float]] = mapped_column(Numeric(12, 2))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

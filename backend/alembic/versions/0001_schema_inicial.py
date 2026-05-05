"""schema inicial

Revision ID: 0001_schema_inicial
Revises:
Create Date: 2026-04-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0001_schema_inicial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    op.create_table(
        "tenants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("cnpj", sa.String(14), nullable=False, unique=True),
        sa.Column("ativo", sa.Boolean, server_default=sa.text("true")),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "usuarios",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
        ),
        sa.Column("email", sa.String(200), nullable=False, unique=True),
        sa.Column("senha_hash", sa.String(200), nullable=False),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("papel", sa.String(20), nullable=False, server_default="contador"),
        sa.Column("ativo", sa.Boolean, server_default=sa.text("true")),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "certificados",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("cnpj_prefeitura", sa.String(14), nullable=False),
        sa.Column("nome_prefeitura", sa.String(200), nullable=False),
        sa.Column("pfx_criptografado", sa.LargeBinary, nullable=False),
        sa.Column("senha_criptografada", sa.String(500), nullable=False),
        sa.Column("valido_ate", sa.Date, nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "cnpj_prefeitura", name="uq_cert_tenant_cnpj"),
    )

    op.create_table(
        "configuracoes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("chave", sa.String(100), nullable=False),
        sa.Column("valor", sa.String(500), nullable=False),
        sa.Column("vigencia_inicio", sa.Date, nullable=False),
        sa.Column("vigencia_fim", sa.Date),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "servidores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("cpf", sa.String(11), nullable=False),
        sa.Column("nome", sa.String(200)),
        sa.Column("matricula", sa.String(50)),
        sa.Column("ativo", sa.Boolean, server_default=sa.text("true")),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "cpf", name="uq_servidor_tenant_cpf"),
    )

    op.create_table(
        "dependentes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "servidor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("servidores.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cpf_dep", sa.String(11)),
        sa.Column("nome", sa.String(200)),
        sa.Column("dep_irrf", sa.Boolean, server_default=sa.text("false")),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "uploads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("nome_arquivo", sa.String(300), nullable=False),
        sa.Column("tamanho_bytes", sa.Integer),
        sa.Column("parser_detectado", sa.String(50)),
        sa.Column("status", sa.String(20), server_default="pendente"),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "execucoes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("cnpj_prefeitura", sa.String(14), nullable=False),
        sa.Column("periodo_inicio", sa.Date, nullable=False),
        sa.Column("periodo_fim", sa.Date, nullable=False),
        sa.Column("upload_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("uploads.id")),
        sa.Column("status", sa.String(20), server_default="pendente"),
        sa.Column("progresso", postgresql.JSONB, server_default=sa.text("'{}'::jsonb")),
        sa.Column("iniciado_em", sa.DateTime(timezone=True)),
        sa.Column("concluido_em", sa.DateTime(timezone=True)),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "cache_xml",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("servidor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("servidores.id"), nullable=False),
        sa.Column("competencia", sa.String(7), nullable=False),
        sa.Column("xml_conteudo", sa.Text, nullable=False),
        sa.Column("id_evento", sa.String(100)),
        sa.Column("baixado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "servidor_id", "competencia", name="uq_cache_xml_tsc"),
    )

    op.create_table(
        "registros_ficha",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("upload_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("uploads.id"), nullable=False),
        sa.Column("servidor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("servidores.id"), nullable=False),
        sa.Column("competencia", sa.String(7), nullable=False),
        sa.Column("dados", postgresql.JSONB, nullable=False),
        sa.Column("parser_usado", sa.String(50)),
        sa.Column("ia_usado", sa.Boolean, server_default=sa.text("false")),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "servidor_id", "competencia", "upload_id", name="uq_registro_ficha"),
    )

    op.create_table(
        "resultados",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("execucao_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("execucoes.id"), nullable=False),
        sa.Column("servidor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("servidores.id"), nullable=False),
        sa.Column("competencia", sa.String(7), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("dados", postgresql.JSONB, nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "divergencias",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("execucao_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("execucoes.id"), nullable=False),
        sa.Column("servidor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("servidores.id"), nullable=False),
        sa.Column("competencia", sa.String(7), nullable=False),
        sa.Column("secao", sa.String(20), nullable=False),
        sa.Column("campo", sa.String(50), nullable=False),
        sa.Column("campo_label", sa.String(100), nullable=False),
        sa.Column("val_esocial", sa.Numeric(12, 2)),
        sa.Column("val_ficha", sa.Numeric(12, 2)),
        sa.Column("delta", sa.Numeric(12, 2)),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("divergencias")
    op.drop_table("resultados")
    op.drop_table("registros_ficha")
    op.drop_table("cache_xml")
    op.drop_table("execucoes")
    op.drop_table("uploads")
    op.drop_table("dependentes")
    op.drop_table("servidores")
    op.drop_table("configuracoes")
    op.drop_table("certificados")
    op.drop_table("usuarios")
    op.drop_table("tenants")

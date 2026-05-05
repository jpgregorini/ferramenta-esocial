"""Adiciona tabela prefeituras e colunas prefeitura_id.

Revision ID: 0004
Revises: 0003_apenas_baixar_xmls
Create Date: 2026-05-04
"""
from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID


revision: str = "0004"
down_revision: str = "0003_apenas_baixar_xmls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Criar tabela prefeituras
    op.create_table(
        "prefeituras",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("cnpj", sa.String(14), nullable=False),
        sa.Column("ativo", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "cnpj", name="uq_prefeitura_tenant_cnpj"),
    )

    # 2. Adicionar colunas prefeitura_id nullable em todas as tabelas de dados
    tabelas_dados = [
        "servidores",
        "execucoes",
        "cache_xml",
        "registros_ficha",
        "resultados",
        "divergencias",
        "configuracoes",
        "uploads",
    ]
    for tabela in tabelas_dados:
        op.add_column(
            tabela,
            sa.Column(
                "prefeitura_id",
                UUID(as_uuid=True),
                sa.ForeignKey("prefeituras.id"),
                nullable=True,
            ),
        )
    op.add_column(
        "certificados",
        sa.Column(
            "prefeitura_id",
            UUID(as_uuid=True),
            sa.ForeignKey("prefeituras.id"),
            nullable=True,
        ),
    )
    op.add_column(
        "usuarios",
        sa.Column("superadmin", sa.Boolean, nullable=False, server_default="false"),
    )
    op.add_column(
        "usuarios",
        sa.Column(
            "prefeitura_id",
            UUID(as_uuid=True),
            sa.ForeignKey("prefeituras.id"),
            nullable=True,
        ),
    )

    # 3. Popular: criar uma Prefeitura por tenant existente e preencher FKs
    conn = op.get_bind()
    tenants = conn.execute(sa.text("SELECT id, nome, cnpj FROM tenants")).fetchall()
    for tenant in tenants:
        cert = conn.execute(
            sa.text(
                "SELECT cnpj_prefeitura, nome_prefeitura "
                "FROM certificados WHERE tenant_id = :tid LIMIT 1"
            ),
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

    # 4. Tornar NOT NULL nas tabelas de dados (agora que todas as linhas foram preenchidas)
    for tabela in tabelas_dados:
        op.alter_column(tabela, "prefeitura_id", nullable=False)


def downgrade() -> None:
    tabelas_dados = [
        "servidores",
        "execucoes",
        "cache_xml",
        "registros_ficha",
        "resultados",
        "divergencias",
        "configuracoes",
        "uploads",
    ]
    for tabela in tabelas_dados:
        op.drop_column(tabela, "prefeitura_id")
    op.drop_column("certificados", "prefeitura_id")
    op.drop_column("usuarios", "superadmin")
    op.drop_column("usuarios", "prefeitura_id")
    op.drop_table("prefeituras")

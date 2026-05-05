"""adiciona campos de HAR no certificado e cookie criptografado na execucao

Revision ID: 0002_har_e_cookie
Revises: 0001_schema_inicial
Create Date: 2026-05-01

Contexto:
- Migracao do scraper SOAP (api_soap.py) para o scraper web baseado em
  HAR + cookie (script Codex).
- HAR e cadastrado uma vez por tenant junto do certificado e fica em
  arquivo no disco (storage). O DB so guarda metadados/caminho.
- Cookie e enviado a cada nova execucao porque expira em horas. Guardamos
  criptografado com Fernet em execucoes.cookie_criptografado e limpamos
  ao concluir.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002_har_e_cookie"
down_revision: Union[str, None] = "0001_schema_inicial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("certificados", sa.Column("har_storage_path", sa.String(500), nullable=True))
    op.add_column("certificados", sa.Column("har_template_index", sa.Integer, nullable=True))
    op.add_column("certificados", sa.Column("har_template_cpf", sa.String(20), nullable=True))
    op.add_column("certificados", sa.Column("har_template_competencia", sa.String(10), nullable=True))
    op.add_column(
        "certificados",
        sa.Column("har_atualizado_em", sa.DateTime(timezone=True), nullable=True),
    )

    op.add_column("execucoes", sa.Column("cookie_criptografado", sa.Text, nullable=True))


def downgrade() -> None:
    op.drop_column("execucoes", "cookie_criptografado")
    op.drop_column("certificados", "har_atualizado_em")
    op.drop_column("certificados", "har_template_competencia")
    op.drop_column("certificados", "har_template_cpf")
    op.drop_column("certificados", "har_template_index")
    op.drop_column("certificados", "har_storage_path")

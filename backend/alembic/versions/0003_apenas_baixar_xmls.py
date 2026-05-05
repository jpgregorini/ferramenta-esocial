"""adiciona flag apenas_baixar_xmls em execucoes

Revision ID: 0003_apenas_baixar_xmls
Revises: 0002_har_e_cookie
Create Date: 2026-05-01

Permite que o operador crie uma execucao em modo "so download": baixa os
XMLs S-5002 do eSocial e popula o cache, mas pula o parser da ficha e o
confronto. Util para adiantar os downloads (que dependem do cookie do dia)
antes de ter o PDF da folha em maos.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_apenas_baixar_xmls"
down_revision: Union[str, None] = "0002_har_e_cookie"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "execucoes",
        sa.Column(
            "apenas_baixar_xmls",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("execucoes", "apenas_baixar_xmls")

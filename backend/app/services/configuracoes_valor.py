"""Resolucao de configuracoes versionadas por vigencia.

Exemplo de uso:
    valor = get_configuracao(db, tenant_id, "vlr_deducao_dependente", "2025-07")
    # -> "189.59"

Regra: retorna o valor cuja vigencia_inicio <= competencia-01 e
(vigencia_fim IS NULL OR vigencia_fim >= competencia-01). Se varios forem validos,
retorna o de vigencia_inicio mais recente.
"""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models import Configuracao


def competencia_para_data(competencia: str) -> date:
    """Converte 'YYYY-MM' em date(YYYY, MM, 1)."""
    ano, mes = competencia.split("-", 1)
    return date(int(ano), int(mes), 1)


def get_configuracao(
    db: Session,
    tenant_id: uuid.UUID,
    chave: str,
    competencia: str,
) -> str | None:
    """Retorna o valor vigente da configuracao para a competencia (YYYY-MM)."""
    ref = competencia_para_data(competencia)
    cfg = (
        db.query(Configuracao)
        .filter(
            Configuracao.tenant_id == tenant_id,
            Configuracao.chave == chave,
            Configuracao.vigencia_inicio <= ref,
            or_(
                Configuracao.vigencia_fim.is_(None),
                Configuracao.vigencia_fim >= ref,
            ),
        )
        .order_by(Configuracao.vigencia_inicio.desc())
        .first()
    )
    return cfg.valor if cfg else None


def get_vlr_deducao_dependente(
    db: Session, tenant_id: uuid.UUID, competencia: str
) -> float:
    """Retorna o valor da deducao por dependente IRRF vigente. 0.0 se nao configurado."""
    bruto = get_configuracao(db, tenant_id, "vlr_deducao_dependente", competencia)
    if bruto is None:
        return 0.0
    try:
        return float(bruto)
    except ValueError:
        return 0.0

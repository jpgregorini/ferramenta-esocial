"""Rotas de relatorio — resumo, listagem de divergencias e exportacao XLSX."""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.deps import get_db, get_prefeitura_atual
from app.models import CacheXml, Divergencia, Execucao, Prefeitura, Resultado, Servidor
from app.schemas import LinhaDivergencia, LinhaResultado, ResumoRelatorio
from app.services.confronto import CAMPO_LABELS
from app.services.relatorio_xlsx import gerar_xlsx


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api/relatorios", tags=["relatorios"])


ORDEM_CAMPOS = list(CAMPO_LABELS.keys())


def _garantir_execucao(
    db: Session, prefeitura_id: uuid.UUID, execucao_id: uuid.UUID
) -> Execucao:
    execucao = (
        db.query(Execucao)
        .filter(Execucao.id == execucao_id, Execucao.prefeitura_id == prefeitura_id)
        .first()
    )
    if execucao is None:
        raise HTTPException(status_code=404, detail="Execucao nao encontrada")
    return execucao


@router.get("/{execucao_id}", response_model=ResumoRelatorio)
def resumo(
    execucao_id: uuid.UUID,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> ResumoRelatorio:
    execucao = _garantir_execucao(db, prefeitura.id, execucao_id)
    resultados = (
        db.query(Resultado)
        .filter(
            Resultado.prefeitura_id == prefeitura.id,
            Resultado.execucao_id == execucao_id,
        )
        .all()
    )
    contagem = {
        "ok": 0, "divergente": 0, "ausente_xml": 0,
        "ausente_ficha": 0, "erro_scraping": 0, "erro_parser": 0,
    }
    competencias: set[str] = set()
    for r in resultados:
        competencias.add(r.competencia)
        if r.status in contagem:
            contagem[r.status] += 1

    erros = contagem["erro_scraping"] + contagem["erro_parser"]
    return ResumoRelatorio(
        execucao_id=execucao.id,
        status=execucao.status,
        total_resultados=len(resultados),
        ok=contagem["ok"],
        divergentes=contagem["divergente"],
        ausente_xml=contagem["ausente_xml"],
        ausente_ficha=contagem["ausente_ficha"],
        erros=erros,
        competencias=sorted(competencias),
    )


def _listar_divergencias(
    db: Session,
    prefeitura_id: uuid.UUID,
    execucao_id: uuid.UUID,
    competencia: str | None,
    campo: str | None,
    busca: str | None,
) -> list[LinhaDivergencia]:
    _garantir_execucao(db, prefeitura_id, execucao_id)

    q = (
        db.query(Divergencia, Servidor)
        .join(Servidor, Servidor.id == Divergencia.servidor_id)
        .filter(
            Divergencia.prefeitura_id == prefeitura_id,
            Divergencia.execucao_id == execucao_id,
        )
    )
    if competencia:
        q = q.filter(Divergencia.competencia == competencia)
    if campo:
        q = q.filter(Divergencia.campo == campo)
    if busca:
        termo = busca.strip()
        from app.services.cpf import normalizar_cpf

        cpf_busca = normalizar_cpf(termo)
        if cpf_busca:
            q = q.filter(Servidor.cpf == cpf_busca)
        else:
            q = q.filter(Servidor.nome.ilike(f"%{termo}%"))

    linhas: list[LinhaDivergencia] = []
    for div, serv in q.all():
        linhas.append(
            LinhaDivergencia(
                id=div.id,
                servidor_id=serv.id,
                cpf=serv.cpf,
                nome_servidor=serv.nome,
                competencia=div.competencia,
                secao=div.secao,
                campo=div.campo,
                campo_label=div.campo_label,
                val_esocial=float(div.val_esocial) if div.val_esocial is not None else None,
                val_ficha=float(div.val_ficha) if div.val_ficha is not None else None,
                delta=float(div.delta) if div.delta is not None else None,
            )
        )
    # Ordenacao: competencia ASC, cpf ASC, ordem de CAMPO_LABELS, secao
    ordem_campo = {c: i for i, c in enumerate(ORDEM_CAMPOS)}
    linhas.sort(
        key=lambda x: (
            x.competencia,
            x.cpf,
            ordem_campo.get(x.campo, len(ORDEM_CAMPOS)),
            x.secao,
        )
    )
    return linhas


@router.get(
    "/{execucao_id}/divergencias",
    response_model=list[LinhaDivergencia],
)
def listar_divergencias(
    execucao_id: uuid.UUID,
    competencia: str | None = Query(None, description="Filtrar por YYYY-MM"),
    campo: str | None = Query(None, description="Filtrar por chave do campo"),
    busca: str | None = Query(None, description="CPF ou nome do servidor"),
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> list[LinhaDivergencia]:
    return _listar_divergencias(
        db, prefeitura.id, execucao_id, competencia, campo, busca
    )


@router.get(
    "/{execucao_id}/resultados",
    response_model=list[LinhaResultado],
)
def listar_resultados(
    execucao_id: uuid.UUID,
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> list[LinhaResultado]:
    """Devolve um Resultado por linha — uma linha por (servidor, competencia).

    Diferente de `/divergencias`, que explode em uma linha por campo
    divergente, este endpoint preserva a granularidade por mes para a UI
    pintar a tabela inteira (verde quando ok, vermelho quando divergente).
    """
    _garantir_execucao(db, prefeitura.id, execucao_id)

    resultados = (
        db.query(Resultado, Servidor)
        .join(Servidor, Servidor.id == Resultado.servidor_id)
        .filter(
            Resultado.prefeitura_id == prefeitura.id,
            Resultado.execucao_id == execucao_id,
        )
        .all()
    )

    # Sondagem em batch: quais (servidor, competencia) tem cache_xml?
    # Evita N+1 queries quando o relatorio tem centenas de linhas.
    pares = {(serv.id, r.competencia) for r, serv in resultados}
    cache_keys = set()
    if pares:
        servidor_ids = {s for s, _ in pares}
        competencias = {c for _, c in pares}
        for sid, comp in (
            db.query(CacheXml.servidor_id, CacheXml.competencia)
            .filter(
                CacheXml.prefeitura_id == prefeitura.id,
                CacheXml.servidor_id.in_(servidor_ids),
                CacheXml.competencia.in_(competencias),
            )
            .all()
        ):
            cache_keys.add((sid, comp))

    saida: list[LinhaResultado] = []
    for r, serv in resultados:
        dados = r.dados or {}
        saida.append(
            LinhaResultado(
                servidor_id=serv.id,
                cpf=serv.cpf,
                nome_servidor=serv.nome,
                competencia=r.competencia,
                status=r.status,
                mensal=dados.get("mensal"),
                decimo_terceiro=dados.get("decimo_terceiro"),
                tem_xml=(serv.id, r.competencia) in cache_keys,
            )
        )
    saida.sort(key=lambda x: (x.cpf, x.competencia))
    return saida


@router.get("/{execucao_id}/xml")
def baixar_xml_servidor(
    execucao_id: uuid.UUID,
    servidor_id: uuid.UUID = Query(..., description="ID do servidor"),
    competencia: str = Query(..., description="YYYY-MM"),
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Response:
    """Baixa o XML S-5002 (lote, podendo conter mensal/13o/retificacoes)
    para um par (servidor, competencia) que tenha sido baixado nesta execucao
    ou em alguma anterior da mesma prefeitura."""
    _garantir_execucao(db, prefeitura.id, execucao_id)
    cache = (
        db.query(CacheXml)
        .filter(
            CacheXml.prefeitura_id == prefeitura.id,
            CacheXml.servidor_id == servidor_id,
            CacheXml.competencia == competencia,
        )
        .first()
    )
    if cache is None:
        raise HTTPException(status_code=404, detail="XML nao encontrado no cache")
    nome = f"s5002_{competencia}_{str(servidor_id)[:8]}.xml"
    return Response(
        content=cache.xml_conteudo,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@router.get("/{execucao_id}/exportar-xlsx")
def exportar_xlsx(
    execucao_id: uuid.UUID,
    competencia: str | None = Query(None),
    campo: str | None = Query(None),
    busca: str | None = Query(None),
    prefeitura: Prefeitura = Depends(get_prefeitura_atual),
    db: Session = Depends(get_db),
) -> Response:
    linhas = _listar_divergencias(
        db, prefeitura.id, execucao_id, competencia, campo, busca
    )
    dados = [linha.model_dump() for linha in linhas]
    xlsx_bytes = gerar_xlsx(dados)
    nome = f"relatorio_{execucao_id}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )

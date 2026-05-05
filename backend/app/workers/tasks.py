"""Tasks Celery para a execucao da conferencia — SPEC secao 11.

Estrutura:
- Funcoes `_helper_*` contem a logica pura, testavel sem broker.
- Tasks Celery sao wrappers finos que delegam para os helpers e cuidam de
  abertura/fechamento de Session e de retry.

Regras de zona (CLAUDE.md):
- Download falha -> retry 3x (30s, 2min, 5min) -> `erro_scraping`, seguir lote.
- Parser falha -> aciona ia_fallback -> se falhar, `erro_parser`, seguir lote.
- Nunca abortar o lote por falha de um unico servidor.
"""
from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from celery import Task
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    CacheXml,
    Certificado,
    Dependente,
    Divergencia,
    Execucao,
    RegistroFicha,
    Resultado,
    Servidor,
    Upload,
)
from app.services import har_storage, uploads_storage
from app.services.certificado import descriptografar_str
from app.services.confronto import (
    CAMPO_LABELS,
    CAMPOS_DECIMO_TERCEIRO,
    CAMPOS_MENSAL,
    confrontar,
)
from app.services.configuracoes_valor import get_vlr_deducao_dependente
from app.services.esocial.api_soap import extrair_xmls_de_lote, formatar_lote_xml
from app.services.esocial.parser_xml import parse_s5002, parse_s5002_anual
from app.services.esocial.scraper_web import (
    HarTemplateChanged,
    SessionExpired,
    baixar_xmls_s5002_web,
    criar_sessao_com_cookie,
    criar_template_de_har,
    keep_alive_sessao,
)
from app.services.parsers.detector import detectar_parser
from app.services.parsers.ia_fallback import ParserIaFallback
from app.workers.celery_app import celery_app


logger = logging.getLogger(__name__)


# Frequencia do keep-alive: a cada N pares (servidor, competencia), bate em
# /portal/Login/ManterSessaoAtiva para nao deixar a sessao expirar no meio
# do lote. Reduzido de 10 para 5 pares apos relato de sessoes caindo em
# lotes longos — o overhead e baixo (~200ms por keep-alive) e a robustez
# vale a pena.
KEEPALIVE_A_CADA_N_PARES = 5

# Quantidade maxima de eventos mantidos no array progresso.eventos[]. O
# frontend faz polling de 3s e mostra esta lista em tempo real. Manter
# apenas as ultimas N para nao inflar o JSONB do banco em lotes longos.
MAX_EVENTOS_LOG = 60


# ---------------------------------------------------------------------------
# Helpers de iteracao/enriquecimento


def iterar_competencias(inicio: str, fim: str) -> list[str]:
    """Lista inclusiva de competencias YYYY-MM entre inicio e fim."""
    ano_i, mes_i = (int(x) for x in inicio.split("-", 1))
    ano_f, mes_f = (int(x) for x in fim.split("-", 1))
    saida: list[str] = []
    ano, mes = ano_i, mes_i
    while (ano, mes) <= (ano_f, mes_f):
        saida.append(f"{ano:04d}-{mes:02d}")
        mes += 1
        if mes > 12:
            mes = 1
            ano += 1
    return saida


def _enriquecer_registro_ficha(
    registro: dict[str, Any], qtd_dep: int, vlr_ded: float
) -> dict[str, Any]:
    total_ded = round(qtd_dep * vlr_ded, 2)
    mensal = dict(registro.get("mensal") or {})
    mensal["qtdDependentes"] = float(qtd_dep)
    mensal["vlrDedDependentes"] = total_ded
    registro["mensal"] = mensal
    if registro.get("decimo_terceiro"):
        d13 = dict(registro["decimo_terceiro"])
        d13["qtdDependentes"] = float(qtd_dep)
        d13["vlrDedDependentes"] = total_ded
        registro["decimo_terceiro"] = d13
    return registro


def _contar_dependentes_irrf(db: Session, servidor_id: uuid.UUID) -> int:
    return (
        db.query(Dependente)
        .filter(
            Dependente.servidor_id == servidor_id,
            Dependente.dep_irrf.is_(True),
        )
        .count()
    )


def _atualizar_progresso(db: Session, execucao: Execucao, **patch: Any) -> None:
    prog = dict(execucao.progresso or {})
    prog.update(patch)
    execucao.progresso = prog
    db.add(execucao)
    db.commit()


def _logar_evento(db: Session, execucao: Execucao, texto: str) -> None:
    """Adiciona um evento ao log do progresso e atualiza a `mensagem` atual.

    O frontend faz polling do `/progresso` e mostra `progresso.eventos[]` em
    ordem. Mantemos apenas as ultimas MAX_EVENTOS_LOG entradas para nao
    inflar o JSONB. O timestamp e ISO-8601 UTC com segundos.
    """
    prog = dict(execucao.progresso or {})
    eventos = list(prog.get("eventos") or [])
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    eventos.append({"ts": ts, "texto": texto})
    if len(eventos) > MAX_EVENTOS_LOG:
        eventos = eventos[-MAX_EVENTOS_LOG:]
    prog["eventos"] = eventos
    prog["mensagem"] = texto
    execucao.progresso = prog
    db.add(execucao)
    db.commit()
    logger.info("[exec %s] %s", execucao.id, texto)


# ---------------------------------------------------------------------------
# Helpers principais


def _carregar_sessao_e_template(
    db: Session, execucao: Execucao
) -> tuple[Any, dict[str, Any]]:
    """Monta a sessao (cookie) e o template (HAR) para o scraper web.

    Roda uma vez no inicio de cada execucao. Erros aqui sao terminais — sem
    cookie nem HAR nao tem como baixar nada.
    """
    cert = (
        db.query(Certificado).filter(Certificado.tenant_id == execucao.tenant_id).first()
    )
    if cert is None:
        raise RuntimeError("Certificado/HAR nao cadastrados para este tenant")
    if not cert.har_storage_path or cert.har_template_index is None:
        raise RuntimeError(
            "HAR do scraper nao cadastrado. Suba o arquivo HAR em "
            "Configuracoes antes de iniciar a execucao."
        )
    if not execucao.cookie_criptografado:
        raise RuntimeError(
            "Cookie do eSocial nao informado nesta execucao. "
            "Recapture o cookie e crie uma nova execucao."
        )

    cookie = descriptografar_str(execucao.cookie_criptografado)
    sessao = criar_sessao_com_cookie(cookie)

    har_bytes = har_storage.ler_har(cert.har_storage_path)
    template = criar_template_de_har(
        har_bytes=har_bytes,
        template_index=cert.har_template_index,
        template_cpf=cert.har_template_cpf or "",
        template_competencia=cert.har_template_competencia or "",
    )
    return sessao, template


def _pares_sem_cache(
    db: Session,
    tenant_id: uuid.UUID,
    servidores_ids: list[uuid.UUID],
    competencias: list[str],
) -> list[tuple[uuid.UUID, str]]:
    """Devolve os pares (servidor, competencia) que ainda nao tem cache_xml.

    Util como sonda antes da Fase B: se a lista voltar vazia, podemos
    pular o setup de sessao+template (nada a baixar).
    """
    if not servidores_ids or not competencias:
        return []
    cached = {
        (row.servidor_id, row.competencia)
        for row in db.query(CacheXml.servidor_id, CacheXml.competencia)
        .filter(
            CacheXml.tenant_id == tenant_id,
            CacheXml.servidor_id.in_(servidores_ids),
            CacheXml.competencia.in_(competencias),
        )
        .all()
    }
    faltam: list[tuple[uuid.UUID, str]] = []
    for s in servidores_ids:
        for c in competencias:
            if (s, c) not in cached:
                faltam.append((s, c))
    return faltam


def helper_baixar_xml(
    db: Session,
    tenant_id: uuid.UUID,
    servidor_id: uuid.UUID,
    competencia: str,
    *,
    sessao: Any,
    template: dict[str, Any] | None,
) -> tuple[str | None, str]:
    """Baixa (ou reaproveita cache) o XML S-5002 de um (servidor, competencia).

    Retorna (xml_conteudo | None, resultado) onde resultado e um de:
    - "cache":        XML encontrado no cache, nao baixou.
    - "baixado":      download bem sucedido.
    - "nao_existe":   portal retornou sem evento S-5002 no periodo.

    `sessao` e `template` sao montados uma unica vez por execucao em
    `_carregar_sessao_e_template` e propagados aqui.
    """
    cache = (
        db.query(CacheXml)
        .filter(
            CacheXml.tenant_id == tenant_id,
            CacheXml.servidor_id == servidor_id,
            CacheXml.competencia == competencia,
        )
        .first()
    )
    if cache:
        return cache.xml_conteudo, "cache"

    servidor = db.query(Servidor).filter(Servidor.id == servidor_id).first()
    if servidor is None:
        raise RuntimeError(f"Servidor {servidor_id} nao encontrado")

    if sessao is None or template is None:
        # Cenario raro: cache_xml foi sondado e estava completo, mas algum
        # outro processo deletou entre a sonda e este ponto. Ou bug de
        # programacao. Falha clara em vez de NPE.
        raise RuntimeError(
            f"Cache miss inesperado para servidor={servidor_id} "
            f"competencia={competencia} sem sessao/template ativos."
        )

    xmls = baixar_xmls_s5002_web(
        sessao=sessao,
        template=template,
        cpf=servidor.cpf,
        competencia=competencia,
    )
    if not xmls:
        return None, "nao_existe"

    # Empacota varios eventos S-5002 num lote unico para o CacheXml
    lote = formatar_lote_xml(xmls, servidor.cpf, competencia)
    novo = CacheXml(
        tenant_id=tenant_id,
        prefeitura_id=servidor.prefeitura_id,
        servidor_id=servidor_id,
        competencia=competencia,
        xml_conteudo=lote,
    )
    db.add(novo)
    db.commit()
    return lote, "baixado"


def helper_processar_ficha(
    db: Session,
    tenant_id: uuid.UUID,
    upload_id: uuid.UUID,
) -> int:
    """Extrai RegistroServidor do PDF e persiste em registros_ficha.

    Aciona ia_fallback se nenhum parser estrutural reconhecer o PDF. Retorna a
    quantidade de registros persistidos.
    """
    upload = db.query(Upload).filter(Upload.id == upload_id).first()
    if upload is None:
        raise RuntimeError(f"Upload {upload_id} nao encontrado")

    if not uploads_storage.existe_pdf(upload_id):
        raise RuntimeError(f"PDF de upload {upload_id} nao encontrado no storage")

    pdf_bytes = uploads_storage.ler_pdf(upload_id)

    parser = detectar_parser(pdf_bytes)
    ia_usado = False
    if parser is None:
        parser = ParserIaFallback()
        ia_usado = True
        logger.info("Parser estrutural nao reconheceu o PDF — acionando ia_fallback")

    try:
        registros = parser.extrair(pdf_bytes)
    except Exception as exc:  # pragma: no cover — protegido pelo worker
        logger.error("Parser %s falhou: %s", parser.nome, exc)
        if not ia_usado:
            logger.info("Tentando ia_fallback apos falha do parser estrutural")
            parser = ParserIaFallback()
            ia_usado = True
            registros = parser.extrair(pdf_bytes)
        else:
            raise

    persistidos = 0
    for registro in registros:
        servidor = (
            db.query(Servidor)
            .filter(Servidor.tenant_id == tenant_id, Servidor.cpf == registro["cpf"])
            .first()
        )
        if servidor is None:
            logger.info(
                "CPF %s da ficha nao esta cadastrado no tenant — ignorando",
                registro["cpf"],
            )
            continue

        ja_existe = (
            db.query(RegistroFicha)
            .filter(
                RegistroFicha.tenant_id == tenant_id,
                RegistroFicha.upload_id == upload_id,
                RegistroFicha.servidor_id == servidor.id,
                RegistroFicha.competencia == registro["competencia"],
            )
            .first()
        )
        if ja_existe:
            ja_existe.dados = registro
            ja_existe.parser_usado = parser.nome
            ja_existe.ia_usado = ia_usado
        else:
            db.add(
                RegistroFicha(
                    tenant_id=tenant_id,
                    prefeitura_id=servidor.prefeitura_id,
                    upload_id=upload_id,
                    servidor_id=servidor.id,
                    competencia=registro["competencia"],
                    dados=registro,
                    parser_usado=parser.nome,
                    ia_usado=ia_usado,
                )
            )
        persistidos += 1

    upload.status = "processado"
    db.add(upload)
    db.commit()
    return persistidos


def _secao_e_label(secao: str, campo: str) -> tuple[str, str]:
    label = CAMPO_LABELS.get(campo, campo)
    return secao, label


def _persistir_divergencias(
    db: Session,
    tenant_id: uuid.UUID,
    execucao_id: uuid.UUID,
    servidor_id: uuid.UUID,
    competencia: str,
    resultado: dict[str, Any],
    prefeitura_id: uuid.UUID | None = None,
) -> None:
    blocos: list[tuple[str, dict[str, Any] | None]] = [
        ("mensal", resultado.get("mensal")),
        ("decimo_terceiro", resultado.get("decimo_terceiro")),
    ]
    for secao, bloco in blocos:
        if not bloco:
            continue
        for campo, info in bloco.items():
            if info.get("status") != "divergente":
                continue
            _, label = _secao_e_label(secao, campo)
            db.add(
                Divergencia(
                    tenant_id=tenant_id,
                    prefeitura_id=prefeitura_id,
                    execucao_id=execucao_id,
                    servidor_id=servidor_id,
                    competencia=competencia,
                    secao=secao,
                    campo=campo,
                    campo_label=label,
                    val_esocial=info.get("esocial"),
                    val_ficha=info.get("ficha"),
                    delta=info.get("delta"),
                )
            )


def parsear_anual_do_servidor(
    db: Session,
    tenant_id: uuid.UUID,
    servidor_id: uuid.UUID,
    competencias: list[str],
) -> dict[str, Any] | None:
    """Junta todos os caches XML do servidor no periodo e parseia em modo anual.

    Devolve o dict anual (12 meses + 13o) ou None se nao houver nenhum cache
    no periodo. Roda **uma vez por servidor por execucao** — o resultado e
    reaproveitado em todos os meses do confronto.
    """
    caches = (
        db.query(CacheXml)
        .filter(
            CacheXml.tenant_id == tenant_id,
            CacheXml.servidor_id == servidor_id,
            CacheXml.competencia.in_(competencias),
        )
        .order_by(CacheXml.competencia.asc())
        .all()
    )
    if not caches:
        return None

    xmls: list[str] = []
    for c in caches:
        try:
            xmls.extend(extrair_xmls_de_lote(c.xml_conteudo))
        except Exception as exc:
            logger.warning(
                "Falha desempacotando lote XML servidor=%s competencia=%s: %s",
                servidor_id, c.competencia, exc,
            )
    if not xmls:
        return None
    return parse_s5002_anual(xmls)


def _registro_mensal_de_anual(
    registro_anual: dict[str, Any] | None, competencia: str
) -> dict[str, Any] | None:
    """Recorta o registro anual (eSocial) para um mes especifico.

    Devolve None se nao houver dado para o mes (mes vazio no anual). O 13o
    so e anexado quando competencia e dezembro (YYYY-12).
    """
    if registro_anual is None:
        return None
    bloco_mes = (registro_anual.get("meses") or {}).get(competencia)
    decimo = registro_anual.get("decimo_terceiro")
    if bloco_mes is None and not (competencia.endswith("-12") and decimo):
        return None
    return {
        "cpf": registro_anual.get("cpf", ""),
        "competencia": competencia,
        "fonte": "esocial",
        "parser": registro_anual.get("parser", "scraper_web"),
        "mensal": bloco_mes or {
            "vlrRendTrib": 0.0,
            "vlrPrevOficial": 0.0,
            "vlrCRMen": 0.0,
            "qtdDependentes": 0.0,
            "vlrDedDependentes": 0.0,
        },
        "decimo_terceiro": decimo if competencia.endswith("-12") else None,
    }


def helper_confrontar(
    db: Session,
    tenant_id: uuid.UUID,
    execucao_id: uuid.UUID,
    upload_id: uuid.UUID | None,
    servidor_id: uuid.UUID,
    competencia: str,
    *,
    registro_esocial_anual: dict[str, Any] | None = None,
    prefeitura_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Faz o confronto (servidor, competencia) e persiste resultado/divergencias.

    Se `registro_esocial_anual` for fornecido (caminho normal usado pelo
    worker), usa o mes correspondente ja parseado. Caso contrario, faz
    fallback parseando o cache do mes via `parse_s5002` legado — util para
    testes unitarios e para a task standalone `confrontar_servidor`.

    `prefeitura_id` e opcional: quando fornecido, e gravado em Resultado e
    Divergencia para permitir filtragem por prefeitura nos relatorios.
    """
    if registro_esocial_anual is not None:
        registro_esocial = _registro_mensal_de_anual(
            registro_esocial_anual, competencia
        )
    else:
        cache = (
            db.query(CacheXml)
            .filter(
                CacheXml.tenant_id == tenant_id,
                CacheXml.servidor_id == servidor_id,
                CacheXml.competencia == competencia,
            )
            .first()
        )
        registro_esocial = None
        if cache:
            try:
                registro_esocial = parse_s5002(cache.xml_conteudo)
            except Exception as exc:
                logger.error(
                    "Falha ao parsear XML servidor=%s competencia=%s: %s",
                    servidor_id, competencia, exc,
                )

    registro_ficha: dict[str, Any] | None = None
    if upload_id:
        rf = (
            db.query(RegistroFicha)
            .filter(
                RegistroFicha.tenant_id == tenant_id,
                RegistroFicha.upload_id == upload_id,
                RegistroFicha.servidor_id == servidor_id,
                RegistroFicha.competencia == competencia,
            )
            .first()
        )
        if rf:
            qtd_dep = _contar_dependentes_irrf(db, servidor_id)
            vlr_ded = get_vlr_deducao_dependente(db, tenant_id, competencia)
            registro_ficha = _enriquecer_registro_ficha(dict(rf.dados), qtd_dep, vlr_ded)

    resultado = confrontar(registro_esocial, registro_ficha)

    db.add(
        Resultado(
            tenant_id=tenant_id,
            prefeitura_id=prefeitura_id,
            execucao_id=execucao_id,
            servidor_id=servidor_id,
            competencia=competencia,
            status=resultado["status"],
            dados=resultado,
        )
    )
    if resultado["status"] == "divergente":
        _persistir_divergencias(
            db, tenant_id, execucao_id, servidor_id, competencia, resultado,
            prefeitura_id=prefeitura_id,
        )
    db.commit()
    return resultado


def helper_executar(db: Session, execucao_id: uuid.UUID) -> None:
    """Orquestra as fases da execucao. Nunca aborta por falha de um servidor."""
    execucao = db.query(Execucao).filter(Execucao.id == execucao_id).first()
    if execucao is None:
        raise RuntimeError(f"Execucao {execucao_id} nao encontrada")

    execucao.status = "em_andamento"
    execucao.iniciado_em = datetime.now(timezone.utc)
    _atualizar_progresso(db, execucao, fase="iniciando")
    _logar_evento(db, execucao, "Preparando execucao...")

    competencias = iterar_competencias(
        execucao.periodo_inicio.strftime("%Y-%m"),
        execucao.periodo_fim.strftime("%Y-%m"),
    )
    servidores_ids_raw = (execucao.progresso or {}).get("servidores_ids") or []
    servidores_ids = [uuid.UUID(s) for s in servidores_ids_raw]
    total_pares = len(servidores_ids) * len(competencias)

    apenas_download = bool(execucao.apenas_baixar_xmls)

    _atualizar_progresso(
        db, execucao,
        fase="iniciando" if apenas_download else "processando_ficha",
        total_servidores=len(servidores_ids),
        total_competencias=len(competencias),
        total_pares=total_pares,
        processados=0,
        apenas_baixar_xmls=apenas_download,
    )
    _logar_evento(
        db, execucao,
        f"Execucao planejada: {len(servidores_ids)} servidor(es) "
        f"x {len(competencias)} competencia(s) = {total_pares} pares",
    )

    # --- Fase A: ficha financeira -----------------------------------------
    tem_erro_ficha = False
    if not apenas_download and execucao.upload_id:
        _logar_evento(db, execucao, "Processando ficha financeira (PDF)...")
        try:
            qtd = helper_processar_ficha(db, execucao.tenant_id, execucao.upload_id)
            _logar_evento(
                db, execucao,
                f"Ficha financeira processada: {qtd} registro(s) extraido(s)",
            )
        except Exception as exc:
            tem_erro_ficha = True
            _logar_evento(
                db, execucao,
                f"Falha no processamento da ficha: {exc}",
            )
    elif apenas_download:
        _logar_evento(db, execucao, "Modo so-download: pulando Fase A (ficha).")

    # --- Fase B: downloads -------------------------------------------------
    baixados, do_cache, sem_evento, erros_download = 0, 0, 0, 0
    _logar_evento(db, execucao, "Iniciando download de XMLs do eSocial...")
    _atualizar_progresso(db, execucao, fase="baixando_xmls")

    # Pre-carrega o CPF de cada servidor para usar nas mensagens de log.
    # Uma query so, em vez de uma por par.
    cpf_por_id: dict[uuid.UUID, str] = dict(
        db.query(Servidor.id, Servidor.cpf)
        .filter(
            Servidor.tenant_id == execucao.tenant_id,
            Servidor.id.in_(servidores_ids),
        )
        .all()
    )

    # Otimizacao: se todos os pares (servidor, competencia) ja estao em
    # cache, nao precisa nem montar sessao+template — todo o loop sera
    # cache hit. Util em re-execucoes e no teste E2E.
    pares_sem_cache = _pares_sem_cache(
        db, execucao.tenant_id, servidores_ids, competencias
    )
    if pares_sem_cache:
        # Falha aqui aborta a execucao inteira porque sem cookie/HAR nao tem
        # como baixar o que falta.
        _logar_evento(
            db, execucao,
            f"Carregando sessao+HAR ({len(pares_sem_cache)} pares para baixar, "
            f"{total_pares - len(pares_sem_cache)} ja em cache)",
        )
        sessao, template = _carregar_sessao_e_template(db, execucao)
        _logar_evento(db, execucao, "Sessao e HAR carregados com sucesso")
    else:
        _logar_evento(
            db, execucao,
            f"Todos os {total_pares} pares ja em cache — pulando download.",
        )
        sessao, template = None, None

    par_index = 0
    for servidor_id in servidores_ids:
        cpf_legivel = cpf_por_id.get(servidor_id, str(servidor_id))
        for competencia in competencias:
            par_index += 1
            # Keep-alive antes do primeiro par e depois a cada N — evita o
            # cookie expirar no meio de um lote longo. So vale se temos
            # sessao (vs cache 100% pronto, em que sessao=None).
            if sessao is not None and (
                par_index == 1 or par_index % KEEPALIVE_A_CADA_N_PARES == 0
            ):
                try:
                    duracao_ka = keep_alive_sessao(sessao, template["page_url"])
                    _logar_evento(
                        db, execucao,
                        f"Keep-alive ok ({duracao_ka:.1f}s) — par {par_index}/{total_pares}",
                    )
                except SessionExpired:
                    raise
                except Exception as exc:
                    _logar_evento(db, execucao, f"Keep-alive falhou (ignorado): {exc}")

            try:
                t0 = time.monotonic()
                _, origem = helper_baixar_xml(
                    db, execucao.tenant_id, servidor_id, competencia,
                    sessao=sessao, template=template,
                )
                duracao = time.monotonic() - t0
                if origem == "cache":
                    do_cache += 1
                    _logar_evento(
                        db, execucao,
                        f"[{par_index}/{total_pares}] CPF {cpf_legivel} {competencia} "
                        f"-> cache aproveitado",
                    )
                elif origem == "baixado":
                    baixados += 1
                    _logar_evento(
                        db, execucao,
                        f"[{par_index}/{total_pares}] CPF {cpf_legivel} {competencia} "
                        f"-> baixado em {duracao:.1f}s",
                    )
                elif origem == "nao_existe":
                    sem_evento += 1
                    _logar_evento(
                        db, execucao,
                        f"[{par_index}/{total_pares}] CPF {cpf_legivel} {competencia} "
                        f"-> sem evento no portal",
                    )
            except (SessionExpired, HarTemplateChanged):
                # Erros terminais: cookie expirou ou HAR ficou velho. Nao
                # adianta tentar os proximos servidores — bubble up.
                raise
            except Exception as exc:
                erros_download += 1
                _logar_evento(
                    db, execucao,
                    f"[{par_index}/{total_pares}] CPF {cpf_legivel} {competencia} "
                    f"-> ERRO: {exc}",
                )

            processados = baixados + do_cache + sem_evento + erros_download
            _atualizar_progresso(
                db, execucao,
                xmls_baixados=baixados,
                xmls_cache=do_cache,
                xmls_sem_evento=sem_evento,
                xmls_erros=erros_download,
                processados=processados,
            )

    # --- Fase C: confronto -------------------------------------------------
    if apenas_download:
        _logar_evento(db, execucao, "Modo so-download: pulando Fase C (confronto).")
    else:
        confrontos_feitos = 0
        divergentes = 0

        # Pre-parsing anual: roda uma vez por servidor, juntando os caches do
        # periodo. Resultado fica em memoria — `helper_confrontar` extrai o
        # mes do dict anual em vez de buscar/parsear o cache toda hora.
        _atualizar_progresso(db, execucao, fase="parseando_xmls")
        _logar_evento(db, execucao, "Consolidando XMLs em modo anual...")
        registros_anuais: dict[uuid.UUID, dict[str, Any]] = {}
        for servidor_id in servidores_ids:
            try:
                registro = parsear_anual_do_servidor(
                    db, execucao.tenant_id, servidor_id, competencias
                )
                if registro is not None:
                    registros_anuais[servidor_id] = registro
            except Exception as exc:
                _logar_evento(
                    db, execucao,
                    f"Falha no parse anual servidor={cpf_por_id.get(servidor_id, servidor_id)}: {exc}",
                )

        _atualizar_progresso(db, execucao, fase="confrontando")
        _logar_evento(
            db, execucao,
            f"Iniciando confronto de {len(servidores_ids)} servidor(es) "
            f"x {len(competencias)} competencia(s)...",
        )
        for servidor_id in servidores_ids:
            cpf_legivel = cpf_por_id.get(servidor_id, str(servidor_id))
            registro_anual = registros_anuais.get(servidor_id)
            divergentes_servidor = 0
            for competencia in competencias:
                try:
                    resultado = helper_confrontar(
                        db, execucao.tenant_id, execucao.id,
                        execucao.upload_id, servidor_id, competencia,
                        registro_esocial_anual=registro_anual,
                        prefeitura_id=execucao.prefeitura_id,
                    )
                    if resultado["status"] == "divergente":
                        divergentes += 1
                        divergentes_servidor += 1
                except Exception as exc:
                    _logar_evento(
                        db, execucao,
                        f"Falha no confronto CPF {cpf_legivel} {competencia}: {exc}",
                    )
                confrontos_feitos += 1
                _atualizar_progresso(
                    db, execucao,
                    confrontos_feitos=confrontos_feitos,
                    divergencias=divergentes,
                )
            # Um evento por servidor (em vez de por competencia) para nao
            # afogar o log em lotes longos.
            _logar_evento(
                db, execucao,
                f"CPF {cpf_legivel} confrontado: {divergentes_servidor} "
                f"competencia(s) com divergencia",
            )

    # --- Finalizacao -------------------------------------------------------
    status_final = "concluido"
    if erros_download > 0 or tem_erro_ficha:
        status_final = "erro_parcial"
    execucao.status = status_final
    execucao.concluido_em = datetime.now(timezone.utc)

    if apenas_download:
        msg_base = "Download de XMLs concluido (modo so-download)"
    else:
        msg_base = "Execucao concluida"
    if status_final == "erro_parcial":
        msg_base += " com erros parciais"
    _atualizar_progresso(db, execucao, fase="concluido")
    _logar_evento(
        db, execucao,
        f"{msg_base}. Baixados={baixados} cache={do_cache} "
        f"sem_evento={sem_evento} erros={erros_download}",
    )
    # Limpa o cookie do banco — ja nao precisa mais e reduz janela de exposicao.
    execucao.cookie_criptografado = None
    db.add(execucao)
    db.commit()


# ---------------------------------------------------------------------------
# Celery tasks (wrappers finos)


@celery_app.task(bind=True, name="app.workers.tasks.baixar_xml_servidor", max_retries=3)
def baixar_xml_servidor(
    self: Task,
    tenant_id: str,
    servidor_id: str,
    competencia: str,
) -> str:
    """Task individual de download. Desativada apos a migracao para o scraper
    web — o download depende de cookie/sessao especifico de uma execucao,
    entao nao faz sentido baixar XML fora do contexto de uma execucao."""
    raise NotImplementedError(
        "Download avulso nao e mais suportado. Use executar_conferencia."
    )


@celery_app.task(name="app.workers.tasks.processar_ficha_pdf")
def processar_ficha_pdf(upload_id: str, tenant_id: str) -> int:
    db = SessionLocal()
    try:
        return helper_processar_ficha(db, uuid.UUID(tenant_id), uuid.UUID(upload_id))
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.confrontar_servidor")
def confrontar_servidor(
    tenant_id: str,
    execucao_id: str,
    servidor_id: str,
    competencia: str,
    upload_id: str | None,
) -> str:
    db = SessionLocal()
    try:
        execucao = db.query(Execucao).filter(Execucao.id == uuid.UUID(execucao_id)).first()
        prefeitura_id = execucao.prefeitura_id if execucao else None
        resultado = helper_confrontar(
            db,
            tenant_id=uuid.UUID(tenant_id),
            execucao_id=uuid.UUID(execucao_id),
            upload_id=uuid.UUID(upload_id) if upload_id else None,
            servidor_id=uuid.UUID(servidor_id),
            competencia=competencia,
            prefeitura_id=prefeitura_id,
        )
        return resultado["status"]
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.executar_conferencia")
def executar_conferencia(execucao_id: str) -> None:
    """Task principal da execucao — roda fases A, B e C em sequencia."""
    db = SessionLocal()
    try:
        try:
            helper_executar(db, uuid.UUID(execucao_id))
        except (SessionExpired, HarTemplateChanged) as exc:
            # Erros terminais especificos do scraper web. Mensagem clara para
            # o usuario saber qual acao tomar (recapturar cookie ou HAR).
            status_final = (
                "erro_sessao" if isinstance(exc, SessionExpired) else "erro_har"
            )
            mensagem = str(exc)
            if isinstance(exc, SessionExpired):
                mensagem = (
                    f"{mensagem} Refaca login no eSocial pelo Chrome, "
                    "selecione o mesmo perfil/outorgante e crie nova execucao "
                    "com o cookie atualizado."
                )
            else:
                mensagem = (
                    f"{mensagem} Capture um HAR novo de uma consulta manual "
                    "que funcione e atualize em Configuracoes."
                )
            logger.error("Execucao %s terminou com %s: %s", execucao_id, status_final, exc)
            execucao = (
                db.query(Execucao).filter(Execucao.id == uuid.UUID(execucao_id)).first()
            )
            if execucao:
                execucao.status = status_final
                execucao.concluido_em = datetime.now(timezone.utc)
                prog = dict(execucao.progresso or {})
                prog.update({"fase": status_final, "mensagem": mensagem})
                execucao.progresso = prog
                execucao.cookie_criptografado = None
                db.add(execucao)
                db.commit()
        except Exception as exc:
            logger.exception("Falha geral na execucao %s: %s", execucao_id, exc)
            execucao = (
                db.query(Execucao).filter(Execucao.id == uuid.UUID(execucao_id)).first()
            )
            if execucao:
                execucao.status = "erro"
                prog = dict(execucao.progresso or {})
                prog.update({"fase": "erro", "mensagem": str(exc)})
                execucao.progresso = prog
                execucao.cookie_criptografado = None
                db.add(execucao)
                db.commit()
            raise
    finally:
        db.close()


# Silenciar aviso de unused import em producao
_ = CAMPOS_MENSAL, CAMPOS_DECIMO_TERCEIRO

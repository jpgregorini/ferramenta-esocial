"""Parser do XML S-5002 (evtIrrfBenef) — SPEC secao 7.

Duas funcoes principais:

- `parse_s5002(xml_str)`: API legada, recebe um unico XML S-5002 e devolve
  um RegistroServidor mensal. Mantida por compatibilidade.

- `parse_s5002_anual(xmls)`: API atual, recebe uma lista de XMLs S-5002
  (todos do mesmo servidor) e devolve um dict anual com 12 meses
  (vazios onde nao houve evento) + bloco decimo_terceiro + dependentes
  consolidados. Esta e a funcao usada pelo worker.

Observacoes importantes:
- O XML vem com namespace oficial (http://www.esocial.gov.br/schema/evt/evtIrrfBenef/...).
  O parser e namespace-agnostico: compara sempre pelo local-name via `_local()`.
- O scraper web baixa XMLs aninhados em `<retornoEventoCompleto>` — o iterador
  recursivo `_iter_local` atravessa esse wrapper sem problema.
- Cada `evtIrrfBenef` pode ter dois `<dmDev>`: mensal (`perRef="YYYY-MM"`) e
  13º (`perRef="YYYY"`). O `<consolidApurMen>` e informativo; nao usar.
- Dependentes ficam no nivel anual (sao os mesmos para o ano todo).
- Retificacoes: se houver multiplos eventos para o mesmo perRef, o ultimo
  prevalece (assumindo que o lote esta em ordem cronologica).
"""
from __future__ import annotations

import logging
from typing import Any, Iterable

from lxml import etree

from app.services.parsers.base import RegistroServidor


logger = logging.getLogger(__name__)


def parse_s5002(xml_str: str | bytes) -> RegistroServidor:
    """Converte um XML S-5002 em RegistroServidor."""
    if isinstance(xml_str, str):
        xml_bytes = xml_str.encode("utf-8")
    else:
        xml_bytes = xml_str
    raiz = etree.fromstring(xml_bytes)

    cpf = _texto(_achar_primeiro(raiz, "cpfBenef"))
    per_apur = _texto(_achar_primeiro(raiz, "perApur"))
    ano = per_apur.split("-", 1)[0] if per_apur else ""

    dmdev_mensal = _achar_dmdev_por_perref(raiz, per_apur)
    dmdev_13 = _achar_dmdev_por_perref(raiz, ano) if ano else None

    vlr_rend_trib = _numero_em(dmdev_mensal, "vlrRendTrib")
    vlr_prev = _numero_em(dmdev_mensal, "vlrPrevOficial")
    vlr_cr_men = _numero_em(dmdev_mensal, "vlrCRMen")

    vlr_rend_trib_13 = _numero_em(dmdev_13, "vlrRendTrib13")
    vlr_prev_13 = _numero_em(dmdev_13, "vlrPrevOficial13")
    vlr_cr_13 = _numero_em(dmdev_13, "vlrCR13Men")

    dependentes, ded_mensal, ded_13 = _extrair_dependentes(raiz)
    qtd_dep = len(dependentes)

    mensal: dict[str, float] = {
        "vlrRendTrib": vlr_rend_trib,
        "vlrPrevOficial": vlr_prev,
        "vlrCRMen": vlr_cr_men,
        "qtdDependentes": float(qtd_dep),
        "vlrDedDependentes": ded_mensal,
    }

    decimo_terceiro: dict[str, float] | None = None
    if vlr_rend_trib_13 > 0:
        decimo_terceiro = {
            "vlrRendTrib13": vlr_rend_trib_13,
            "vlrPrevOficial13": vlr_prev_13,
            "vlrCR13Men": vlr_cr_13,
            "qtdDependentes": float(qtd_dep),
            "vlrDedDependentes": ded_13,
        }

    registro: RegistroServidor = {
        "cpf": cpf,
        "competencia": per_apur,
        "fonte": "esocial",
        "parser": "api_soap",
        "mensal": mensal,
        "decimo_terceiro": decimo_terceiro,
    }
    # Campo extra (nao tipado no TypedDict) — util para auditoria/relatorios.
    registro["dependentes"] = [  # type: ignore[typeddict-unknown-key]
        {"cpf": d["cpf"], "nome": d["nome"], "dep_irrf": d["dep_irrf"]}
        for d in dependentes
    ]
    return registro


# ---------------------------------------------------------------------------
# Helpers namespace-agnosticos


def _local(elem: etree._Element) -> str:
    """Nome local do elemento, ignorando namespace."""
    tag = elem.tag
    if isinstance(tag, str) and "}" in tag:
        return tag.rsplit("}", 1)[1]
    return str(tag)


def _iter_local(raiz: etree._Element | None, nome: str) -> Iterable[etree._Element]:
    if raiz is None:
        return
    for elem in raiz.iter():
        if _local(elem) == nome:
            yield elem


def _achar_primeiro(raiz: etree._Element | None, nome: str) -> etree._Element | None:
    for elem in _iter_local(raiz, nome):
        return elem
    return None


def _texto(elem: etree._Element | None) -> str:
    if elem is None or elem.text is None:
        return ""
    return elem.text.strip()


def _numero(elem: etree._Element | None) -> float:
    texto = _texto(elem)
    if not texto:
        return 0.0
    try:
        return float(texto)
    except ValueError:
        return 0.0


def _numero_em(raiz: etree._Element | None, nome: str) -> float:
    return _numero(_achar_primeiro(raiz, nome))


def _achar_dmdev_por_perref(
    raiz: etree._Element, valor: str
) -> etree._Element | None:
    """Retorna o dmDev cujo <perRef> exatamente bate com `valor`.

    Para mensal, valor = "YYYY-MM"; para 13º, valor = "YYYY".
    """
    for dm in _iter_local(raiz, "dmDev"):
        if _texto(_achar_primeiro(dm, "perRef")) == valor:
            return dm
    return None


# ---------------------------------------------------------------------------
# Parser anual (API atual)


def parse_s5002_anual(xmls: list[str | bytes]) -> dict[str, Any]:
    """Recebe N eventos S-5002 do MESMO servidor e devolve um registro anual.

    Estrutura do retorno:

        {
            "cpf": "00852624123",
            "ano": 2025,
            "fonte": "esocial",
            "parser": "scraper_web",
            "meses": {
                "2025-01": None,           # sem evento neste mes
                ...
                "2025-12": {
                    "vlrRendTrib": 9901.91,
                    "vlrPrevOficial": 951.62,
                    "vlrCRMen": 1344.05,
                    "qtdDependentes": 4.0,
                    "vlrDedDependentes": 758.36,
                },
            },
            "decimo_terceiro": {           # None se o ano nao tiver 13o
                "vlrRendTrib13": 9901.91,
                "vlrPrevOficial13": 951.62,
                "vlrCR13Men": 1344.05,
                "qtdDependentes": 4.0,
                "vlrDedDependentes": 0.0,
            },
            "dependentes": [
                {"cpf": "...", "nome": "...", "dep_irrf": True}, ...
            ],
        }

    O ano e deduzido do perApur do primeiro evento. Se houver eventos com anos
    diferentes na mesma lista, levanta ValueError — o caller (worker) deve
    sempre passar XMLs do mesmo (servidor, ano).

    Retificacoes: se dois eventos compartilham o mesmo perRef, o ultimo da
    lista prevalece. Assume-se que o caller passou os XMLs em ordem
    cronologica (o que e o caso natural quando se lista os caches da
    execucao por competencia ASC).
    """
    if not xmls:
        raise ValueError("Lista de XMLs vazia.")

    cpfs: set[str] = set()
    ano: int | None = None
    meses: dict[str, dict[str, float] | None] = {}
    decimo_terceiro: dict[str, float] | None = None
    dependentes_por_cpf: dict[str, dict[str, Any]] = {}
    deducoes_por_mes: dict[str, float] = {}
    deducao_13: float = 0.0

    for xml in xmls:
        if isinstance(xml, str):
            xml_bytes = xml.encode("utf-8")
        else:
            xml_bytes = xml
        raiz = etree.fromstring(xml_bytes)

        cpf = _texto(_achar_primeiro(raiz, "cpfBenef"))
        per_apur = _texto(_achar_primeiro(raiz, "perApur"))
        if not cpf or not per_apur:
            logger.warning("XML sem cpfBenef ou perApur — ignorando.")
            continue

        cpfs.add(cpf)
        ano_evento = int(per_apur.split("-", 1)[0])
        if ano is None:
            ano = ano_evento
        elif ano != ano_evento:
            raise ValueError(
                f"XMLs com anos diferentes na mesma lista: {ano} vs {ano_evento}. "
                "Passe apenas eventos do mesmo servidor e ano."
            )

        # Dependentes (anuais — consolidam por CPF, ultimo prevalece)
        deps_evento, ded_mensal_evento, ded_13_evento = _extrair_dependentes(raiz)
        for d in deps_evento:
            if d["cpf"]:
                dependentes_por_cpf[d["cpf"]] = d
        if ded_mensal_evento:
            deducoes_por_mes[per_apur] = ded_mensal_evento
        if ded_13_evento:
            deducao_13 = ded_13_evento

        # Itera dmDev distinguindo mensal (perRef YYYY-MM) de 13o (perRef YYYY).
        for dm in _iter_local(raiz, "dmDev"):
            per_ref = _texto(_achar_primeiro(dm, "perRef"))
            if not per_ref:
                continue
            if "-" in per_ref:  # mensal
                meses[per_ref] = _extrair_dmdev_mensal(dm)
            else:  # 13o
                novo_d13 = _extrair_dmdev_13(dm)
                if decimo_terceiro and novo_d13 != decimo_terceiro:
                    logger.info(
                        "Multiplos eventos de 13o para o mesmo ano — usando o ultimo."
                    )
                decimo_terceiro = novo_d13

    if len(cpfs) > 1:
        raise ValueError(
            f"XMLs de CPFs diferentes na mesma lista: {sorted(cpfs)}. "
            "Passe apenas eventos do mesmo servidor."
        )
    if ano is None:
        raise ValueError("Nenhum perApur valido encontrado nos XMLs.")

    qtd_dep = len(dependentes_por_cpf)

    # Monta o dict anual completo: 12 meses com None onde nao houve evento.
    meses_anuais: dict[str, dict[str, float] | None] = {}
    for mes in range(1, 13):
        chave = f"{ano:04d}-{mes:02d}"
        bloco = meses.get(chave)
        if bloco is None:
            meses_anuais[chave] = None
        else:
            bloco["qtdDependentes"] = float(qtd_dep)
            bloco["vlrDedDependentes"] = round(deducoes_por_mes.get(chave, 0.0), 2)
            meses_anuais[chave] = bloco

    if decimo_terceiro is not None:
        decimo_terceiro["qtdDependentes"] = float(qtd_dep)
        decimo_terceiro["vlrDedDependentes"] = round(deducao_13, 2)

    return {
        "cpf": next(iter(cpfs)),
        "ano": ano,
        "fonte": "esocial",
        "parser": "scraper_web",
        "meses": meses_anuais,
        "decimo_terceiro": decimo_terceiro,
        "dependentes": list(dependentes_por_cpf.values()),
    }


def _extrair_dmdev_mensal(dm: etree._Element) -> dict[str, float]:
    """Extrai os campos mensais de um <dmDev> com perRef YYYY-MM."""
    return {
        "vlrRendTrib": _numero_em(dm, "vlrRendTrib"),
        "vlrPrevOficial": _numero_em(dm, "vlrPrevOficial"),
        "vlrCRMen": _numero_em(dm, "vlrCRMen"),
    }


def _extrair_dmdev_13(dm: etree._Element) -> dict[str, float]:
    """Extrai os campos de 13o de um <dmDev> com perRef YYYY."""
    return {
        "vlrRendTrib13": _numero_em(dm, "vlrRendTrib13"),
        "vlrPrevOficial13": _numero_em(dm, "vlrPrevOficial13"),
        "vlrCR13Men": _numero_em(dm, "vlrCR13Men"),
    }


# ---------------------------------------------------------------------------
# Helpers de extracao de dependentes


def _extrair_dependentes(
    raiz: etree._Element,
) -> tuple[list[dict[str, Any]], float, float]:
    """Extrai dependentes IRRF e soma as deducoes por tipo de rendimento.

    Retorna: (lista de {cpf, nome, dep_irrf}, ded_mensal, ded_13).
    - ded_mensal: soma de vlrDedDep em dedDepen com tpRend == "11".
    - ded_13:     soma de vlrDedDep em dedDepen com tpRend == "13".
    Apenas dependentes com depIRRF == "S" sao contados.
    """
    dependentes: list[dict[str, Any]] = []
    for ide_dep in _iter_local(raiz, "ideDep"):
        dep_irrf = _texto(_achar_primeiro(ide_dep, "depIRRF")).upper() == "S"
        if not dep_irrf:
            continue
        dependentes.append(
            {
                "cpf": _texto(_achar_primeiro(ide_dep, "cpfDep")),
                "nome": _texto(_achar_primeiro(ide_dep, "nome")),
                "dep_irrf": True,
            }
        )

    ded_mensal = 0.0
    ded_13 = 0.0
    for ded in _iter_local(raiz, "dedDepen"):
        tp_rend = _texto(_achar_primeiro(ded, "tpRend"))
        vlr = _numero(_achar_primeiro(ded, "vlrDedDep"))
        if tp_rend == "11":
            ded_mensal += vlr
        elif tp_rend == "13":
            ded_13 += vlr

    return dependentes, round(ded_mensal, 2), round(ded_13, 2)

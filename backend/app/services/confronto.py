"""Logica de confronto — SPEC secao 10.

Funcao pura `confrontar(esocial, ficha)` que recebe dois RegistroServidor ja
enriquecidos (qtdDependentes e vlrDedDependentes preenchidos) e devolve o
ResultadoConfronto canonico.

Regra inviolavel: tolerancia zero. Qualquer delta != 0.00 e divergencia.
"""
from __future__ import annotations

from typing import Any


CAMPOS_MENSAL: list[str] = [
    "vlrRendTrib",
    "vlrPrevOficial",
    "vlrCRMen",
    "qtdDependentes",
    "vlrDedDependentes",
]

CAMPOS_DECIMO_TERCEIRO: list[str] = [
    "vlrRendTrib13",
    "vlrPrevOficial13",
    "vlrCR13Men",
]

CAMPO_LABELS: dict[str, str] = {
    "vlrRendTrib": "Rendimento tributavel mensal",
    "vlrRendTrib13": "Rendimento tributavel 13o",
    "vlrPrevOficial": "INSS mensal",
    "vlrPrevOficial13": "INSS 13o",
    "vlrCRMen": "IRRF mensal",
    "vlrCR13Men": "IRRF sobre 13o",
    "qtdDependentes": "Numero de dependentes",
    "vlrDedDependentes": "Deducao por dependentes",
}


def confrontar(
    esocial: dict[str, Any] | None,
    ficha: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compara dois RegistroServidor e devolve o ResultadoConfronto.

    Se `esocial` e None → status = "ausente_xml".
    Se `ficha` e None   → status = "ausente_ficha".
    Caso contrario, compara campo a campo. O bloco decimo_terceiro so e
    confrontado se `esocial.decimo_terceiro is not None`.
    """
    cpf = _cpf_de(esocial, ficha)
    competencia = _competencia_de(esocial, ficha)
    base: dict[str, Any] = {
        "cpf": cpf,
        "competencia": competencia,
        "mensal": None,
        "decimo_terceiro": None,
    }

    if esocial is None:
        return {**base, "status": "ausente_xml"}
    if ficha is None:
        return {**base, "status": "ausente_ficha"}

    resultado_mensal, tem_divergencia_mensal = _confrontar_bloco(
        esocial.get("mensal") or {}, ficha.get("mensal") or {}, CAMPOS_MENSAL
    )

    resultado_13: dict[str, Any] | None = None
    tem_divergencia_13 = False
    if esocial.get("decimo_terceiro") is not None:
        resultado_13, tem_divergencia_13 = _confrontar_bloco(
            esocial["decimo_terceiro"],
            ficha.get("decimo_terceiro") or {},
            CAMPOS_DECIMO_TERCEIRO,
        )

    status = (
        "divergente"
        if tem_divergencia_mensal or tem_divergencia_13
        else "ok"
    )
    return {
        **base,
        "status": status,
        "mensal": resultado_mensal,
        "decimo_terceiro": resultado_13,
    }


def _confrontar_bloco(
    origem_esocial: dict[str, Any],
    origem_ficha: dict[str, Any],
    campos: list[str],
) -> tuple[dict[str, dict[str, Any]], bool]:
    resultado: dict[str, dict[str, Any]] = {}
    tem_divergencia = False
    for campo in campos:
        val_e = _coagir(origem_esocial.get(campo))
        val_f = _coagir(origem_ficha.get(campo))
        delta = round(val_e - val_f, 2)
        status_campo = "ok" if delta == 0.0 else "divergente"
        if status_campo == "divergente":
            tem_divergencia = True
        resultado[campo] = {
            "esocial": val_e,
            "ficha": val_f,
            "delta": delta,
            "status": status_campo,
        }
    return resultado, tem_divergencia


def _coagir(valor: Any) -> float:
    if valor is None:
        return 0.0
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def _cpf_de(*registros: dict[str, Any] | None) -> str:
    for r in registros:
        if r and r.get("cpf"):
            return str(r["cpf"])
    return ""


def _competencia_de(*registros: dict[str, Any] | None) -> str:
    for r in registros:
        if r and r.get("competencia"):
            return str(r["competencia"])
    return ""

"""Testes dos parsers anuais — parse_s5002_anual e ParserBethaV2.

Usam os arquivos reais em `exemplo/` (XML baixado pelo scraper Codex e PDF
da prefeitura de Sao Jose do Rio Claro). Ambos pertencem ao mesmo servidor
(CPF 008.526.241-23, EDMAR FIDELIS MAXIMIANO, ano 2025) — a expectativa e
que os valores batam exatamente nos campos do confronto.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.services.confronto import confrontar
from app.services.esocial.parser_xml import parse_s5002_anual
from app.services.parsers.betha_v2 import ParserBethaV2


EXEMPLO = Path(__file__).resolve().parents[2] / "exemplo"
XML_DEZ_2025 = EXEMPLO / "00852624123_2025-12.xml"
PDF_INDIVIDUAL = EXEMPLO / "ficha_financeira_anual_individual.pdf"

CPF = "00852624123"


# ---------------------------------------------------------------------------
# parse_s5002_anual


def test_xml_anual_estrutura_basica() -> None:
    xml = XML_DEZ_2025.read_text()
    r = parse_s5002_anual([xml])

    assert r["cpf"] == CPF
    assert r["ano"] == 2025
    assert r["fonte"] == "esocial"
    assert r["parser"] == "scraper_web"
    # 12 chaves YYYY-MM, todas presentes
    assert set(r["meses"].keys()) == {f"2025-{m:02d}" for m in range(1, 13)}


def test_xml_anual_dezembro_preenchido() -> None:
    r = parse_s5002_anual([XML_DEZ_2025.read_text()])
    dez = r["meses"]["2025-12"]
    assert dez is not None
    assert dez["vlrRendTrib"] == 9901.91
    assert dez["vlrPrevOficial"] == 951.62
    assert dez["vlrCRMen"] == 1344.05
    assert dez["qtdDependentes"] == 4.0
    assert dez["vlrDedDependentes"] == 758.36


def test_xml_anual_outros_meses_vazios() -> None:
    r = parse_s5002_anual([XML_DEZ_2025.read_text()])
    for mes in range(1, 12):
        chave = f"2025-{mes:02d}"
        assert r["meses"][chave] is None, f"esperava {chave} vazio"


def test_xml_anual_decimo_terceiro() -> None:
    r = parse_s5002_anual([XML_DEZ_2025.read_text()])
    d13 = r["decimo_terceiro"]
    assert d13 is not None
    assert d13["vlrRendTrib13"] == 9901.91
    assert d13["vlrPrevOficial13"] == 951.62
    assert d13["vlrCR13Men"] == 1344.05
    assert d13["qtdDependentes"] == 4.0
    # XML so trouxe dedDepen com tpRend=11 — 13o fica zero
    assert d13["vlrDedDependentes"] == 0.0


def test_xml_anual_dependentes_consolidados() -> None:
    r = parse_s5002_anual([XML_DEZ_2025.read_text()])
    deps = r["dependentes"]
    assert len(deps) == 4
    cpfs = {d["cpf"] for d in deps}
    assert cpfs == {
        "04119542106",
        "07560738125",
        "09914473105",
        "11038321158",
    }
    assert all(d["dep_irrf"] for d in deps)


def test_xml_anual_lista_vazia() -> None:
    with pytest.raises(ValueError, match="vazia"):
        parse_s5002_anual([])


def test_xml_anual_cpfs_diferentes() -> None:
    """Dois XMLs com CPFs diferentes devem levantar ValueError."""
    xml = XML_DEZ_2025.read_text()
    xml_outro = xml.replace("00852624123", "11122233344")
    with pytest.raises(ValueError, match="CPFs diferentes"):
        parse_s5002_anual([xml, xml_outro])


def test_xml_anual_anos_diferentes() -> None:
    xml = XML_DEZ_2025.read_text()
    xml_outro = xml.replace("2025-12", "2024-12").replace(
        "<perRef>2025</perRef>", "<perRef>2024</perRef>"
    )
    with pytest.raises(ValueError, match="anos diferentes"):
        parse_s5002_anual([xml, xml_outro])


# ---------------------------------------------------------------------------
# ParserBethaV2


def test_betha_v2_identifica_pdf_anual() -> None:
    parser = ParserBethaV2()
    pdf_bytes = PDF_INDIVIDUAL.read_bytes()
    # Texto extraido das primeiras paginas (simulado — basta conter os marcadores)
    texto_simulado = (
        "FICHA FINANCEIRA ANUAL\nPRIMEIRO SEMESTRE\nARFicha_Financeira"
    )
    assert parser.identificar(texto_simulado, {})
    assert not parser.identificar("PDF qualquer sem marcadores", {})


def test_betha_v2_extrai_12_meses() -> None:
    parser = ParserBethaV2()
    registros = parser.extrair(PDF_INDIVIDUAL.read_bytes())
    assert len(registros) == 12
    competencias = sorted(r["competencia"] for r in registros)
    assert competencias == [f"2025-{m:02d}" for m in range(1, 13)]
    assert all(r["cpf"] == CPF for r in registros)
    assert all(r["fonte"] == "ficha" for r in registros)
    assert all(r["parser"] == "betha_v2" for r in registros)


def test_betha_v2_valores_dezembro() -> None:
    parser = ParserBethaV2()
    registros = parser.extrair(PDF_INDIVIDUAL.read_bytes())
    dez = next(r for r in registros if r["competencia"] == "2025-12")
    assert dez["mensal"]["vlrRendTrib"] == 9901.91
    assert dez["mensal"]["vlrPrevOficial"] == 951.62
    assert dez["mensal"]["vlrCRMen"] == 1344.05


def test_betha_v2_decimo_terceiro_so_em_dezembro() -> None:
    parser = ParserBethaV2()
    registros = parser.extrair(PDF_INDIVIDUAL.read_bytes())
    for r in registros:
        if r["competencia"] == "2025-12":
            assert r["decimo_terceiro"] is not None
            assert r["decimo_terceiro"]["vlrRendTrib13"] == 9901.91
            assert r["decimo_terceiro"]["vlrPrevOficial13"] == 951.62
            assert r["decimo_terceiro"]["vlrCR13Men"] == 1344.05
        else:
            assert r["decimo_terceiro"] is None


def test_betha_v2_mapeamento_corrigido_nao_e_base_irrf() -> None:
    """Garante que o bug do v1 nao volta: vlrRendTrib != BASE IRRF.

    No PDF, BASE IRRF e 8.191,93 (liquida de INSS+dependentes). O parser
    deve reportar o rendimento bruto tributavel = 9.901,91 (BASE PREVIDENCIA).
    """
    parser = ParserBethaV2()
    registros = parser.extrair(PDF_INDIVIDUAL.read_bytes())
    for r in registros:
        if r["mensal"]["vlrRendTrib"] > 0:
            assert r["mensal"]["vlrRendTrib"] == 9901.91, (
                f"{r['competencia']}: {r['mensal']['vlrRendTrib']} "
                "(esperava 9901.91 — usar BASE PREVIDENCIA, nao BASE IRRF)"
            )


# ---------------------------------------------------------------------------
# Confronto end-to-end (XML + PDF do mesmo servidor, mesmo mes)


def _enriquecer_ficha(registro: dict, qtd: int, vlr: float) -> dict:
    total = round(qtd * vlr, 2)
    mensal = dict(registro.get("mensal") or {})
    mensal["qtdDependentes"] = float(qtd)
    mensal["vlrDedDependentes"] = total
    registro["mensal"] = mensal
    if registro.get("decimo_terceiro"):
        d = dict(registro["decimo_terceiro"])
        d["qtdDependentes"] = float(qtd)
        d["vlrDedDependentes"] = total
        registro["decimo_terceiro"] = d
    return registro


def _registro_mensal_de_anual(anual: dict, comp: str) -> dict | None:
    bloco = (anual.get("meses") or {}).get(comp)
    decimo = anual.get("decimo_terceiro")
    if bloco is None and not (comp.endswith("-12") and decimo):
        return None
    return {
        "cpf": anual["cpf"],
        "competencia": comp,
        "fonte": "esocial",
        "parser": anual.get("parser", "scraper_web"),
        "mensal": bloco
        or {
            "vlrRendTrib": 0.0,
            "vlrPrevOficial": 0.0,
            "vlrCRMen": 0.0,
            "qtdDependentes": 0.0,
            "vlrDedDependentes": 0.0,
        },
        "decimo_terceiro": decimo if comp.endswith("-12") else None,
    }


def test_confronto_dezembro_2025_zero_divergencias() -> None:
    """O XML real do scraper bate com a ficha real da prefeitura — confronto OK."""
    anual_esocial = parse_s5002_anual([XML_DEZ_2025.read_text()])
    registros_ficha = ParserBethaV2().extrair(PDF_INDIVIDUAL.read_bytes())

    reg_esocial = _registro_mensal_de_anual(anual_esocial, "2025-12")
    reg_ficha = next(r for r in registros_ficha if r["competencia"] == "2025-12")
    # 4 dependentes IRRF, deducao 189.59 vigente em 2025
    reg_ficha = _enriquecer_ficha(dict(reg_ficha), 4, 189.59)

    resultado = confrontar(reg_esocial, reg_ficha)
    assert resultado["status"] == "ok", (
        f"Esperava OK, recebi {resultado['status']}. Detalhes: {resultado}"
    )

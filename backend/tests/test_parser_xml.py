"""Testes do parser S-5002 (app.services.esocial.parser_xml).

Usa fixtures XML sinteticos construidos a partir da estrutura documentada na
secao 7 do SPEC. Nao depende do XML de exemplo/xml_exemplo.xml (que e um
S-1200, nao um S-5002).
"""
from __future__ import annotations

import textwrap

import pytest

from app.services.esocial.parser_xml import parse_s5002


NAMESPACE_S5002 = "http://www.esocial.gov.br/schema/evt/evtIrrfBenef/v_S_01_03_00"


def _envelopar(conteudo_ideTrabalhador: str, per_apur: str = "2025-12") -> str:
    """Monta um XML evtIrrfBenef completo com namespace real."""
    return textwrap.dedent(
        f"""\
        <eSocial xmlns="{NAMESPACE_S5002}">
          <evtIrrfBenef Id="ID2012345678901234567890">
            <ideEvento>
              <perApur>{per_apur}</perApur>
            </ideEvento>
            <ideEmpregador>
              <tpInsc>1</tpInsc>
              <nrInsc>12345678</nrInsc>
            </ideEmpregador>
            <ideTrabalhador>
              {conteudo_ideTrabalhador}
            </ideTrabalhador>
          </evtIrrfBenef>
        </eSocial>
        """
    )


def _dmdev_mensal(
    per_ref: str = "2025-12",
    rend: float = 9901.91,
    prev: float = 951.62,
    cr_men: float = 1500.46,
) -> str:
    return f"""
    <dmDev>
      <perRef>{per_ref}</perRef>
      <totApurMen>
        <vlrRendTrib>{rend}</vlrRendTrib>
        <vlrRendTrib13>0</vlrRendTrib13>
        <vlrPrevOficial>{prev}</vlrPrevOficial>
        <vlrCRMen>{cr_men}</vlrCRMen>
        <vlrCR13Men>0</vlrCR13Men>
      </totApurMen>
    </dmDev>
    """


def _dmdev_13(
    per_ref: str = "2025",
    rend13: float = 9901.91,
    prev13: float = 951.62,
    cr13: float = 1500.46,
) -> str:
    return f"""
    <dmDev>
      <perRef>{per_ref}</perRef>
      <totApurMen>
        <vlrRendTrib>0</vlrRendTrib>
        <vlrRendTrib13>{rend13}</vlrRendTrib13>
        <vlrPrevOficial>0</vlrPrevOficial>
        <vlrPrevOficial13>{prev13}</vlrPrevOficial13>
        <vlrCRMen>0</vlrCRMen>
        <vlrCR13Men>{cr13}</vlrCR13Men>
      </totApurMen>
    </dmDev>
    """


def _info_complementar_com_dependente(
    cpf_dep: str = "07562261121",
    nome: str = "LORENA GAROFALO DE ASSIS",
    dep_irrf: str = "S",
    ded_mensal: float = 189.59,
    ded_13: float = 189.59,
) -> str:
    dedDepen_13 = (
        f"<dedDepen><tpRend>13</tpRend><vlrDedDep>{ded_13}</vlrDedDep></dedDepen>"
        if ded_13 > 0
        else ""
    )
    return f"""
    <infoIRComplem>
      <ideDep>
        <cpfDep>{cpf_dep}</cpfDep>
        <depIRRF>{dep_irrf}</depIRRF>
        <nome>{nome}</nome>
      </ideDep>
      <infoIRCR>
        <dedDepen>
          <tpRend>11</tpRend>
          <vlrDedDep>{ded_mensal}</vlrDedDep>
        </dedDepen>
        {dedDepen_13}
      </infoIRCR>
    </infoIRComplem>
    """


# --- testes ----------------------------------------------------------------


def test_extrai_cpf_e_competencia() -> None:
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        """,
        per_apur="2025-07",
    )
    r = parse_s5002(xml)
    assert r["cpf"] == "92470610168"
    assert r["competencia"] == "2025-07"
    assert r["fonte"] == "esocial"
    assert r["parser"] == "api_soap"


def test_valores_mensais() -> None:
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal(rend=9901.91, prev=951.62, cr_men=1500.46)}
        """,
        per_apur="2025-12",
    )
    r = parse_s5002(xml)
    assert r["mensal"]["vlrRendTrib"] == pytest.approx(9901.91)
    assert r["mensal"]["vlrPrevOficial"] == pytest.approx(951.62)
    assert r["mensal"]["vlrCRMen"] == pytest.approx(1500.46)


def test_decimo_terceiro_presente_quando_rend_positivo() -> None:
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        {_dmdev_13(rend13=9901.91, prev13=951.62, cr13=1500.46)}
        """,
    )
    r = parse_s5002(xml)
    assert r["decimo_terceiro"] is not None
    d13 = r["decimo_terceiro"]
    assert d13["vlrRendTrib13"] == pytest.approx(9901.91)
    assert d13["vlrPrevOficial13"] == pytest.approx(951.62)
    assert d13["vlrCR13Men"] == pytest.approx(1500.46)


def test_decimo_terceiro_ausente_quando_rend_zero() -> None:
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        {_dmdev_13(rend13=0, prev13=0, cr13=0)}
        """,
    )
    r = parse_s5002(xml)
    assert r["decimo_terceiro"] is None


def test_sem_dmdev_13_no_xml() -> None:
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        """,
        per_apur="2025-07",
    )
    r = parse_s5002(xml)
    assert r["decimo_terceiro"] is None


def test_dependentes_contados_e_deducoes_somadas() -> None:
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        {_dmdev_13()}
        {_info_complementar_com_dependente(ded_mensal=189.59, ded_13=189.59)}
        """,
    )
    r = parse_s5002(xml)
    assert r["mensal"]["qtdDependentes"] == 1
    assert r["mensal"]["vlrDedDependentes"] == pytest.approx(189.59)
    d13 = r["decimo_terceiro"]
    assert d13 is not None
    assert d13["qtdDependentes"] == 1
    assert d13["vlrDedDependentes"] == pytest.approx(189.59)
    assert len(r["dependentes"]) == 1
    assert r["dependentes"][0]["cpf"] == "07562261121"


def test_sem_dependentes() -> None:
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        """,
    )
    r = parse_s5002(xml)
    assert r["mensal"]["qtdDependentes"] == 0
    assert r["mensal"]["vlrDedDependentes"] == 0.0
    assert r["dependentes"] == []


def test_dependente_nao_irrf_ignorado() -> None:
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        {_info_complementar_com_dependente(dep_irrf="N", ded_mensal=0, ded_13=0)}
        """,
    )
    r = parse_s5002(xml)
    assert r["mensal"]["qtdDependentes"] == 0
    assert r["dependentes"] == []


def test_varios_dependentes_soma_deducao() -> None:
    extra = """
    <infoIRComplem>
      <ideDep>
        <cpfDep>11111111111</cpfDep>
        <depIRRF>S</depIRRF>
        <nome>SEGUNDO DEPENDENTE</nome>
      </ideDep>
      <infoIRCR>
        <dedDepen><tpRend>11</tpRend><vlrDedDep>189.59</vlrDedDep></dedDepen>
        <dedDepen><tpRend>13</tpRend><vlrDedDep>189.59</vlrDedDep></dedDepen>
      </infoIRCR>
    </infoIRComplem>
    """
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        {_dmdev_13()}
        {_info_complementar_com_dependente(ded_mensal=189.59, ded_13=189.59)}
        {extra}
        """,
    )
    r = parse_s5002(xml)
    assert r["mensal"]["qtdDependentes"] == 2
    assert r["mensal"]["vlrDedDependentes"] == pytest.approx(379.18)
    assert r["decimo_terceiro"]["vlrDedDependentes"] == pytest.approx(379.18)


def test_namespace_nao_atrapalha() -> None:
    """O XML real vem com default xmlns — garantimos que a busca e por local-name."""
    xml = _envelopar(
        f"""
        <cpfBenef>92470610168</cpfBenef>
        {_dmdev_mensal()}
        """,
    )
    # Sanity check: existe namespace explicito.
    assert NAMESPACE_S5002 in xml
    r = parse_s5002(xml)
    assert r["cpf"] == "92470610168"
    assert r["mensal"]["vlrRendTrib"] > 0

"""Teste de integracao real contra a API SOAP de Consulta do eSocial.

NAO mockar — segue a regra dos testes de integracao (SPEC secao 15).

Estrategia cache-first (preserva cota de 10 downloads/dia/cert):
- Se `backend/storage/xmls_esocial/s5002_resp_<cpf>_<comp>.xml` existe,
  o teste roda offline e nao consome cota.
- Senao, requer `TEST_CERT_PATH` + `TEST_CERT_SENHA` para baixar e
  popular o cache.
- Se nao tiver nem cache nem certificado, o teste e SKIPPED.

Defaults (CNPJ/CPF/competencia) vem do scraper_web/scraper_esocial.py:
    CNPJ:        37.500.949/0001-60
    CPF:         924.706.101-68
    Competencia: 2025-12

Uso:
    # Primeira vez (gasta 1 cota, popula cache):
    TEST_CERT_PATH=./scraper_web/minerva.pfx TEST_CERT_SENHA=123456 \\
        pytest backend/tests/test_api_soap.py -v

    # Proximas vezes (offline, sem cota):
    pytest backend/tests/test_api_soap.py -v
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pytest

from app.services.esocial.api_soap import (
    baixar_xmls_s5002,
    caminho_cache_padrao,
    extrair_xmls_de_lote,
    formatar_lote_xml,
)


CPF_TESTE = os.environ.get("TEST_CPF", "92470610168")
COMPETENCIA_TESTE = os.environ.get("TEST_COMPETENCIA", "2025-12")
CNPJ_TESTE = os.environ.get("TEST_CNPJ_RAIZ", "37500949000160")


def _arquivo_cache_teste() -> Path:
    return caminho_cache_padrao() / f"s5002_resp_{CPF_TESTE}_{COMPETENCIA_TESTE}.xml"


def _cert_disponivel() -> bool:
    caminho = os.getenv("TEST_CERT_PATH")
    return bool(caminho and Path(caminho).exists() and os.getenv("TEST_CERT_SENHA"))


def _pode_rodar() -> bool:
    return _arquivo_cache_teste().exists() or _cert_disponivel()


@pytest.mark.skipif(
    not _pode_rodar(),
    reason="Sem cache e sem TEST_CERT_PATH/SENHA configurados",
)
@pytest.mark.skipif(
    1 <= date.today().day <= 7 and not _arquivo_cache_teste().exists(),
    reason="API eSocial indisponivel entre os dias 1 e 7 (e nao ha cache)",
)
def test_baixar_xmls_s5002_real() -> None:
    pfx_bytes = (
        Path(os.environ["TEST_CERT_PATH"]).read_bytes()
        if _cert_disponivel() else None
    )
    senha = os.environ.get("TEST_CERT_SENHA")

    xmls = baixar_xmls_s5002(
        pfx_bytes=pfx_bytes,
        senha_pfx=senha,
        cnpj_raiz=CNPJ_TESTE,
        cpf_servidor=CPF_TESTE,
        competencia=COMPETENCIA_TESTE,
    )

    assert isinstance(xmls, list), "Esperado List[str]"
    assert len(xmls) >= 1, "Esperado ao menos 1 evento S-5002"
    for xml in xmls:
        assert "evtIrrfBenef" in xml, "XML deveria conter evtIrrfBenef"
        assert CPF_TESTE in xml, "XML deveria conter o CPF do servidor"

    # Em dezembro a competencia tem mensal + 13o (e possiveis complementares)
    if COMPETENCIA_TESTE.endswith("-12"):
        assert len(xmls) >= 2, "Em dezembro espera-se mensal + 13o no minimo"

    # Cache em disco precisa ter sido criado e ser legivel de volta
    assert _arquivo_cache_teste().exists(), "Cache em disco nao foi gravado"
    relido = extrair_xmls_de_lote(_arquivo_cache_teste().read_bytes())
    assert len(relido) == len(xmls)


def test_formatar_e_extrair_lote_roundtrip() -> None:
    """Garante que formatar_lote_xml + extrair_xmls_de_lote sao inversos."""
    xmls_originais = [
        '<eSocial xmlns="x"><evtIrrfBenef Id="A"/></eSocial>',
        '<eSocial xmlns="x"><evtIrrfBenef Id="B"/></eSocial>',
    ]
    lote = formatar_lote_xml(xmls_originais, "12345678900", "2025-12")
    assert "lote_s5002" in lote
    assert 'cpf="12345678900"' in lote
    assert 'competencia="2025-12"' in lote
    assert 'qtdEventos="2"' in lote

    relidos = extrair_xmls_de_lote(lote)
    assert len(relidos) == 2
    assert all("evtIrrfBenef" in x for x in relidos)


def test_extrair_xmls_de_lote_aceita_xml_unico() -> None:
    """Backward compat: blob legado sem wrapper deve voltar como lista de 1."""
    xml_unico = '<eSocial xmlns="x"><evtIrrfBenef Id="A"/></eSocial>'
    result = extrair_xmls_de_lote(xml_unico)
    assert len(result) == 1
    assert "evtIrrfBenef" in result[0]

"""Cliente da API SOAP de Consulta/Download do eSocial - eventos S-5002.

Este modulo segue o contrato confirmado em producao por um script Python
funcional (`scraper_web/api_soap_antiga.py`):

  - Operacao da consulta: `ConsultarIdentificadoresEventosTrabalhador`
    (filtra por cpfTrab + dtIni + dtFim, NAO por tpEvt + perApur).
  - Operacao do download: `SolicitarDownloadEventosPorNrRecibo` no namespace
    `download/solicitacao/v1_0_0` (schema `nrRecibo/v1_0_0`). A op por Id
    NAO funciona para eventos ID2* (gerados pelo governo).
  - Assinatura: XML-DSig enveloped, **RSA-SHA1** + **SHA1**, C14N exclusiva.
  - SOAP 1.1 (envelope `schemas.xmlsoap.org/soap/envelope/`,
    Content-Type `text/xml`, SOAPAction em header).
  - mTLS com PFX (cert + chain + chave em arquivos PEM tmp, chmod 600).
  - Trust store: certifi + raiz ICP-Brasil v10.

Regras (CLAUDE.md):
  - dia 1-7 do mes: aborta com mensagem clara.
  - nao loggar PFX, senha ou chave.
  - filtra IDs por prefixo "ID2" (eventos gerados pelo governo) e por
    `tpEvt="S-5002"` no agrupamento da resposta.
  - throttle 6s entre chamadas SOAP (governo limita por CNPJ).
"""
from __future__ import annotations

import calendar
import logging
import os
import re
import tempfile
import time
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

import certifi
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12
from lxml import etree
from signxml import XMLSigner, methods


logger = logging.getLogger(__name__)


# ---- cache em disco ------------------------------------------------------

# Diretorio padrao do cache de XMLs S-5002 (um arquivo por (cpf, competencia)).
# Pode ser sobrescrito via env ESOCIAL_CACHE_DIR.
DIRETORIO_CACHE_PADRAO = (
    Path(__file__).resolve().parents[3] / "storage" / "xmls_esocial"
)

NS_LOTE = "http://esocial-conferencia.local/lote-s5002/v1"


def caminho_cache_padrao() -> Path:
    env = os.getenv("ESOCIAL_CACHE_DIR")
    return Path(env) if env else DIRETORIO_CACHE_PADRAO


def _nome_arquivo_cache(cpf: str, competencia: str) -> str:
    return f"s5002_resp_{cpf}_{competencia}.xml"


def formatar_lote_xml(xmls: List[str], cpf: str, competencia: str) -> str:
    """Empacota varios <eSocial> de S-5002 num wrapper unico.

    Em dezembro o eSocial costuma retornar varios eventos para o mesmo
    (cpf, competencia) — mensal, 13o, complementares e/ou retificacoes.
    O wrapper preserva todos sem perder a estrutura individual.
    """
    raiz = etree.Element(f"{{{NS_LOTE}}}lote_s5002", nsmap={None: NS_LOTE})
    raiz.set("cpf", cpf)
    raiz.set("competencia", competencia)
    raiz.set("baixadoEm", datetime.now(timezone.utc).isoformat())
    raiz.set("qtdEventos", str(len(xmls)))
    for xml_str in xmls:
        b = xml_str.encode("utf-8") if isinstance(xml_str, str) else xml_str
        raiz.append(etree.fromstring(b))
    return etree.tostring(
        raiz, xml_declaration=True, encoding="UTF-8", pretty_print=True
    ).decode("utf-8")


def extrair_xmls_de_lote(blob: str | bytes) -> List[str]:
    """Inverso de `formatar_lote_xml`. Aceita lote OU XML S-5002 cru."""
    if isinstance(blob, str):
        blob = blob.encode("utf-8")
    raiz = etree.fromstring(blob)
    if etree.QName(raiz).localname != "lote_s5002":
        # blob legado / XML unico
        return [etree.tostring(raiz, encoding="unicode")]
    return [etree.tostring(c, encoding="unicode") for c in raiz]




# ---- endpoints ------------------------------------------------------------

URL_CONSULTA = (
    "https://webservices.download.esocial.gov.br/servicos/empregador/"
    "dwlcirurgico/WsConsultarIdentificadoresEventos.svc"
)
URL_DOWNLOAD = (
    "https://webservices.download.esocial.gov.br/servicos/empregador/"
    "dwlcirurgico/WsSolicitarDownloadEventos.svc"
)


# ---- namespaces -----------------------------------------------------------

NS_SOAP11 = "http://schemas.xmlsoap.org/soap/envelope/"

# Consulta — operacao Trabalhador (validada em producao)
NS_SVC_CONSULTA = (
    "http://www.esocial.gov.br/servicos/empregador/consulta/"
    "identificadores-eventos/v1_0_0"
)
NS_SCH_CONSULTA = (
    "http://www.esocial.gov.br/schema/consulta/"
    "identificadores-eventos/trabalhador/v1_0_0"
)
ACTION_CONSULTA = (
    f"{NS_SVC_CONSULTA}/ServicoConsultarIdentificadoresEventos/"
    "ConsultarIdentificadoresEventosTrabalhador"
)

# Download — namespace confirmado pela WSDL `WsSolicitarDownloadEventos.svc?wsdl`.
# Usamos a operacao `PorNrRecibo` (nao `PorId`) porque eventos ID2* (gerados
# pelo governo, como S-5002) so sao baixaveis pelo nrRec. A op PorId rejeita
# IDs ID2 com erro interno 401 "Numero de ID do evento invalido".
NS_SVC_DOWNLOAD = (
    "http://www.esocial.gov.br/servicos/empregador/download/"
    "solicitacao/v1_0_0"
)
NS_SCH_DOWNLOAD = (
    "http://www.esocial.gov.br/schema/download/solicitacao/nrRecibo/v1_0_0"
)
ACTION_DOWNLOAD = (
    f"{NS_SVC_DOWNLOAD}/ServicoSolicitarDownloadEventos/"
    "SolicitarDownloadEventosPorNrRecibo"
)


# ---- parametros -----------------------------------------------------------

TPEVT_S5002 = "S-5002"
TPINSC_CNPJ = "1"

THROTTLE_SEG_PADRAO = 6.0
TIMEOUT_SEG = 60
USER_AGENT = "esocial-conferencia/1.0"
MAX_IDS_POR_DOWNLOAD = 50

PREFIXO_ID_GOVERNO = "ID2"
TAG_S5002 = "evtIrrfBenef"  # tag raiz do evento S-5002 dentro do <eSocial>

# CA bundle: certifi + raiz ICP-Brasil v10 (servidor entrega o intermediario
# do SERPRO no handshake, so precisamos da raiz aqui).
RAIZ_ICP_BRASIL = Path(__file__).parent / "certs" / "icp-brasil-raiz-v10.pem"


def _ca_bundle() -> str:
    cache = Path(tempfile.gettempdir()) / "esocial-ca-bundle.pem"
    if cache.exists():
        return str(cache)
    if not RAIZ_ICP_BRASIL.exists():
        raise RuntimeError(
            f"Cadeia ICP-Brasil ausente em {RAIZ_ICP_BRASIL}. "
            "Baixe de https://acraiz.icpbrasil.gov.br/credenciadas/RAIZ/ICP-Brasilv10.crt"
        )
    cache.write_text(
        Path(certifi.where()).read_text() + "\n" + RAIZ_ICP_BRASIL.read_text()
    )
    return str(cache)


# ---- helpers de formatacao ------------------------------------------------

def _verificar_dias_indisponiveis() -> None:
    if 1 <= date.today().day <= 7:
        raise RuntimeError(
            "API eSocial indisponivel entre os dias 1 e 7 do mes — "
            "tente novamente a partir do dia 8."
        )


def _normalizar_cnpj_raiz(cnpj: str) -> str:
    n = re.sub(r"\D", "", cnpj or "")
    if len(n) == 14:
        n = n[:8]
    if len(n) != 8:
        raise ValueError(f"CNPJ invalido (esperado 8 ou 14 digitos): {cnpj}")
    return n


def _normalizar_cpf(cpf: str) -> str:
    n = re.sub(r"\D", "", cpf or "")
    if len(n) != 11:
        raise ValueError(f"CPF invalido (esperado 11 digitos): {cpf}")
    return n


def _normalizar_competencia(competencia: str) -> str:
    s = (competencia or "").strip()
    if re.match(r"^\d{4}-\d{2}$", s):
        return s
    n = re.sub(r"\D", "", s)
    if len(n) == 6:
        return f"{n[:4]}-{n[4:]}"
    raise ValueError(f"Competencia invalida (esperado YYYY-MM): {competencia}")


def _datas_da_competencia(competencia: str) -> Tuple[str, str]:
    """dtIni/dtFim sao xs:dateTime — exigem `YYYY-MM-DDTHH:MM:SS`."""
    ano, mes = (int(x) for x in competencia.split("-"))
    ultimo = calendar.monthrange(ano, mes)[1]
    return (
        f"{ano:04d}-{mes:02d}-01T00:00:00",
        f"{ano:04d}-{mes:02d}-{ultimo:02d}T23:59:59",
    )


# ---- PFX -> arquivos PEM + materiais para assinatura ---------------------

class _MaterialCertificado:
    """Mantem PEMs do PFX em arquivos temporarios + bytes PEM para assinatura."""

    def __init__(self, pfx_bytes: bytes, senha: str) -> None:
        senha_bytes = senha.encode("utf-8") if senha else None
        chave, cert, ca_certs = pkcs12.load_key_and_certificates(
            pfx_bytes, senha_bytes
        )
        if cert is None or chave is None:
            raise RuntimeError("PFX nao contem certificado ou chave privada")

        # Bytes PEM (signxml aceita bytes diretamente — formato comprovado
        # no script funcional)
        self.cert_pem: bytes = cert.public_bytes(serialization.Encoding.PEM)
        self.chave_pem: bytes = chave.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

        # Arquivos PEM tmp pra mTLS via requests
        cert_chain_pem = self.cert_pem
        if ca_certs:
            for ca in ca_certs:
                cert_chain_pem += ca.public_bytes(serialization.Encoding.PEM)
        chave_trad_pem = chave.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
        fd_c, self.path_cert = tempfile.mkstemp(suffix=".cert.pem")
        fd_k, self.path_chave = tempfile.mkstemp(suffix=".key.pem")
        os.write(fd_c, cert_chain_pem)
        os.close(fd_c)
        os.write(fd_k, chave_trad_pem)
        os.close(fd_k)
        os.chmod(self.path_cert, 0o600)
        os.chmod(self.path_chave, 0o600)

    def descartar(self) -> None:
        for p in (self.path_cert, self.path_chave):
            try:
                os.unlink(p)
            except OSError:
                pass


# ---- assinatura XML-DSig --------------------------------------------------

def _assinar_esocial(
    elemento: etree._Element, material: _MaterialCertificado
) -> etree._Element:
    """Assina <eSocial> com XML-DSig enveloped, RSA-SHA256, C14N exclusiva.

    O eSocial valida com RSA-SHA256 + SHA256 (rejeita explicitamente SHA-1
    com erro 142 "SignatureMethod invalido").
    """
    signer = XMLSigner(
        method=methods.enveloped,
        signature_algorithm="rsa-sha256",
        digest_algorithm="sha256",
        c14n_algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315",
    )
    return signer.sign(
        elemento,
        key=material.chave_pem,
        cert=material.cert_pem,
    )


# ---- montagem dos payloads <eSocial> -------------------------------------

def _esocial_consulta_trabalhador(
    cnpj_raiz: str, cpf: str, dt_ini: str, dt_fim: str
) -> etree._Element:
    """<eSocial> de consulta por trabalhador (cpf + faixa de datas).

    IMPORTANTE: todos os elementos filhos sao criados com namespace explicito
    pra herdar o default `xmlns=NS_SCH_CONSULTA`. Sem isso, lxml emite
    `xmlns=""` em cada filho, o que viola o schema (erro 417).
    """
    n = f"{{{NS_SCH_CONSULTA}}}"
    nsmap = {None: NS_SCH_CONSULTA}
    es = etree.Element(f"{n}eSocial", nsmap=nsmap)
    cons = etree.SubElement(es, f"{n}consultaIdentificadoresEvts")
    ide = etree.SubElement(cons, f"{n}ideEmpregador")
    etree.SubElement(ide, f"{n}tpInsc").text = TPINSC_CNPJ
    etree.SubElement(ide, f"{n}nrInsc").text = cnpj_raiz
    cevt = etree.SubElement(cons, f"{n}consultaEvtsTrabalhador")
    etree.SubElement(cevt, f"{n}cpfTrab").text = cpf
    etree.SubElement(cevt, f"{n}dtIni").text = dt_ini
    etree.SubElement(cevt, f"{n}dtFim").text = dt_fim
    return es


def _esocial_download(cnpj_raiz: str, nr_recs: List[str]) -> etree._Element:
    """<eSocial> de download por lista de nrRec (recibos).

    Estrutura: eSocial > download > (ideEmpregador, solicDownloadEventosPorNrRecibo).
    OBS: o nome `solicDownloadEventosPorNrRecibo` usa "Eventos" completo,
    diferente da operacao `PorId` (que usa "Evts" abreviado) — inconsistencia
    do governo, confirmada pelo schema do servidor.
    """
    n = f"{{{NS_SCH_DOWNLOAD}}}"
    nsmap = {None: NS_SCH_DOWNLOAD}
    es = etree.Element(f"{n}eSocial", nsmap=nsmap)
    dl = etree.SubElement(es, f"{n}download")
    ide = etree.SubElement(dl, f"{n}ideEmpregador")
    etree.SubElement(ide, f"{n}tpInsc").text = TPINSC_CNPJ
    etree.SubElement(ide, f"{n}nrInsc").text = cnpj_raiz
    sol = etree.SubElement(dl, f"{n}solicDownloadEventosPorNrRecibo")
    for nr in nr_recs:
        etree.SubElement(sol, f"{n}nrRec").text = nr
    return es


# ---- envelope SOAP --------------------------------------------------------

def _embrulhar_em_envelope(
    op_namespace: str,
    op_local: str,
    parametro_local: str,
    payload_assinado: etree._Element,
) -> bytes:
    """Monta envelope SOAP 1.1 com a operacao + payload."""
    nsmap = {"soapenv": NS_SOAP11}
    env = etree.Element(f"{{{NS_SOAP11}}}Envelope", nsmap=nsmap)
    etree.SubElement(env, f"{{{NS_SOAP11}}}Header")
    body = etree.SubElement(env, f"{{{NS_SOAP11}}}Body")
    op = etree.SubElement(body, f"{{{op_namespace}}}{op_local}")
    par = etree.SubElement(op, f"{{{op_namespace}}}{parametro_local}")
    par.append(payload_assinado)
    return etree.tostring(
        env, xml_declaration=True, encoding="UTF-8", standalone=False
    )


# ---- parsers de resposta -------------------------------------------------

def _ler_status_resposta(arvore: etree._Element) -> Tuple[str, str]:
    cd = arvore.xpath(
        ".//*[local-name()='status']/*[local-name()='cdResposta']/text()"
    )
    desc = arvore.xpath(
        ".//*[local-name()='status']/*[local-name()='descResposta']/text()"
    )
    return (cd[0] if cd else ""), (desc[0] if desc else "")


def _checar_soap_fault(arvore: etree._Element) -> None:
    fault = arvore.xpath(
        ".//*[local-name()='Fault']/*[local-name()='faultstring']/text()"
    )
    if fault:
        raise RuntimeError(f"SOAP Fault: {fault[0]}")


def _extrair_pares_candidatos(corpo: bytes) -> List[Tuple[str, str]]:
    """Extrai pares (id, nrRec) candidatos a S-5002 da resposta Trabalhador.

    Estrutura real:
        <retornoIdentificadoresEvts>
          <identificadoresEvts>
            <identificadorEvt>
              <id>ID2...</id>
              <nrRec>1.1.0...</nrRec>
            </identificadorEvt>
          </identificadoresEvts>
        </retornoIdentificadoresEvts>

    A operacao Trabalhador NAO agrupa por tpEvt — retorna eventos mistos.
    Filtramos por prefixo "ID2" (eventos gerados pelo governo: S-5001/5002/5003)
    e a discriminacao final entre S-5001/5002/5003 e feita ao baixar e
    inspecionar o conteudo (`_eh_s5002`).

    Retornamos `nrRec` (nao apenas o `id`) porque o download de eventos ID2*
    so funciona via `SolicitarDownloadEventosPorNrRecibo` — a operacao por
    Id rejeita ID2 com erro interno 401.
    """
    arv = etree.fromstring(corpo)
    _checar_soap_fault(arv)
    cd, desc = _ler_status_resposta(arv)
    if cd and not cd.startswith("2"):
        raise RuntimeError(f"Consulta retornou {cd}: {desc}")

    pares: List[Tuple[str, str]] = []
    for ev in arv.xpath(".//*[local-name()='identificadorEvt']"):
        id_txt = ev.xpath("./*[local-name()='id']/text()")
        nr_txt = ev.xpath("./*[local-name()='nrRec']/text()")
        if not (id_txt and nr_txt):
            continue
        id_v, nr_v = id_txt[0].strip(), nr_txt[0].strip()
        if id_v.startswith(PREFIXO_ID_GOVERNO):
            pares.append((id_v, nr_v))
    return pares


def _extrair_xmls_download(corpo: bytes) -> List[etree._Element]:
    """Extrai os <eSocial> internos (um por evento) do response de download.

    Estrutura real do response:
        <retornoSolicDownloadEvts>
          [<status>...</status>]                  # status global (so em erro)
          <arquivos>
            <arquivo>
              <status><cdResposta>...</cdResposta>...</status>   # por arquivo
              <evt Id="..."><eSocial>...</eSocial></evt>
              <rec nrRec="..."/>
            </arquivo>
            ...
          </arquivos>
        </retornoSolicDownloadEvts>

    Em caso de erro global (ex: 405 rate limit), `<arquivos>` nao vem e o
    `<status>` aparece direto no retorno — a gente usa `_ler_status_resposta`
    como fallback quando nao acha nenhum `<arquivo>`.
    """
    arv = etree.fromstring(corpo)
    _checar_soap_fault(arv)

    arquivos = arv.xpath(".//*[local-name()='arquivo']")
    if not arquivos:
        # Sem <arquivo> — provavelmente erro global. Olha status no retorno.
        cd, desc = _ler_status_resposta(arv)
        if cd and not cd.startswith("2"):
            raise RuntimeError(f"Download retornou {cd}: {desc}")
        return []

    extraidos: List[etree._Element] = []
    for arq in arquivos:
        cd_arq = arq.xpath("./*[local-name()='status']/*[local-name()='cdResposta']/text()")
        desc_arq = arq.xpath("./*[local-name()='status']/*[local-name()='descResposta']/text()")
        cd_v = (cd_arq[0] if cd_arq else "").strip()
        if cd_v and not cd_v.startswith("2"):
            logger.warning(
                "Arquivo no download retornou cd=%s desc=%s — pulando",
                cd_v, (desc_arq[0] if desc_arq else ""),
            )
            continue
        es = arq.xpath("./*[local-name()='evt']/*[local-name()='eSocial']")
        if es:
            extraidos.append(es[0])
    return extraidos


def _eh_s5002(es_element: etree._Element) -> bool:
    return bool(es_element.xpath(f"./*[local-name()='{TAG_S5002}']"))


def _cpf_do_evento_xml(es_element: etree._Element) -> Optional[str]:
    txt = es_element.xpath(".//*[local-name()='cpfBenef']/text()")
    if txt:
        return re.sub(r"\D", "", txt[0])
    return None


# ---- cliente -------------------------------------------------------------

class ClienteEsocialConsulta:
    """Sessao com a API SOAP de Consulta/Download do eSocial.

    Cacheia em memoria + disco a lista de XMLs S-5002 por (cpf, competencia).
    Chamadas repetidas pro mesmo servidor/periodo na mesma sessao nao
    re-fazem requisicao SOAP. Se `diretorio_cache` for fornecido, o resultado
    tambem persiste em `<dir>/s5002_resp_<cpf>_<comp>.xml` e e reutilizado
    em sessoes futuras (preserva a cota diaria de 10 downloads/cert).

    Uso:
        with ClienteEsocialConsulta(pfx_bytes, senha, cnpj_raiz,
                                    diretorio_cache=Path("/storage/xmls")) as c:
            xmls = c.baixar_xmls_s5002("92470610168", "2025-12")
            # xmls = [xml_str, xml_str, ...]  (mensal, 13o, complementares...)
    """

    def __init__(
        self,
        pfx_bytes: bytes,
        senha_pfx: str,
        cnpj_raiz: str,
        *,
        diretorio_cache: Optional[Path] = None,
        throttle_seg: float = THROTTLE_SEG_PADRAO,
        timeout_seg: float = TIMEOUT_SEG,
    ) -> None:
        _verificar_dias_indisponiveis()
        self._pfx_bytes = pfx_bytes
        self._senha = senha_pfx
        self._cnpj = _normalizar_cnpj_raiz(cnpj_raiz)
        self._throttle = throttle_seg
        self._timeout = timeout_seg
        self._diretorio_cache = diretorio_cache

        self._material: Optional[_MaterialCertificado] = None
        self._sessao: Optional[requests.Session] = None
        self._ultima_chamada = 0.0
        self._cache: Dict[Tuple[str, str], List[str]] = {}

    def __enter__(self) -> "ClienteEsocialConsulta":
        self._abrir()
        return self

    def __exit__(self, *exc) -> None:
        self.fechar()

    def _abrir(self) -> None:
        self._material = _MaterialCertificado(self._pfx_bytes, self._senha)
        self._sessao = requests.Session()
        self._sessao.cert = (self._material.path_cert, self._material.path_chave)
        self._sessao.verify = _ca_bundle()
        self._sessao.headers.update({"User-Agent": USER_AGENT})

    def fechar(self) -> None:
        try:
            if self._sessao is not None:
                self._sessao.close()
        finally:
            self._sessao = None
            if self._material is not None:
                self._material.descartar()
                self._material = None

    def _aplicar_throttle(self) -> None:
        agora = time.monotonic()
        delta = agora - self._ultima_chamada
        if delta < self._throttle:
            time.sleep(self._throttle - delta)
        self._ultima_chamada = time.monotonic()

    def _post_soap(self, url: str, action: str, envelope: bytes) -> bytes:
        assert self._sessao is not None
        self._aplicar_throttle()
        headers = {
            "Content-Type": "text/xml;charset=UTF-8",
            "SOAPAction": f'"{action}"',
            "Accept": "text/xml,application/soap+xml,*/*",
        }
        resp = self._sessao.post(
            url, data=envelope, headers=headers, timeout=self._timeout
        )
        if not resp.ok:
            raise RuntimeError(
                f"HTTP {resp.status_code} em {url} — corpo: {resp.text[:800]}"
            )
        return resp.content

    def baixar_xmls_s5002(self, cpf: str, competencia: str) -> List[str]:
        """Retorna TODOS os XMLs S-5002 do (cpf, competencia).

        Em dezembro um servidor costuma ter varios eventos: mensal, 13o,
        complementares e/ou retificacoes — todos com o mesmo perApur.
        Ordem de resolucao: cache em memoria > cache em disco > API SOAP.
        """
        cpf_norm = _normalizar_cpf(cpf)
        comp_norm = _normalizar_competencia(competencia)
        chave = (cpf_norm, comp_norm)
        if chave in self._cache:
            return self._cache[chave]

        # Cache em disco
        arquivo_cache: Optional[Path] = None
        if self._diretorio_cache is not None:
            arquivo_cache = self._diretorio_cache / _nome_arquivo_cache(
                cpf_norm, comp_norm
            )
            if arquivo_cache.exists():
                logger.info(
                    "Cache em disco encontrado: %s — pulando API SOAP",
                    arquivo_cache.name,
                )
                xmls = extrair_xmls_de_lote(arquivo_cache.read_bytes())
                self._cache[chave] = xmls
                return xmls

        assert self._material is not None, (
            "Cliente fechado ou cert nao fornecido — abrir contexto primeiro"
        )

        dt_ini, dt_fim = _datas_da_competencia(comp_norm)
        logger.info(
            "Consultando eventos trabalhador CNPJ=%s CPF=%s periodo=%s..%s",
            self._cnpj, cpf_norm, dt_ini, dt_fim,
        )
        es = _esocial_consulta_trabalhador(self._cnpj, cpf_norm, dt_ini, dt_fim)
        es_assinado = _assinar_esocial(es, self._material)
        envelope = _embrulhar_em_envelope(
            NS_SVC_CONSULTA,
            "ConsultarIdentificadoresEventosTrabalhador",
            "consultaEventosTrabalhador",
            es_assinado,
        )
        corpo = self._post_soap(URL_CONSULTA, ACTION_CONSULTA, envelope)
        pares = _extrair_pares_candidatos(corpo)
        logger.info(
            "Encontrados %d candidatos (ID2*) para CPF %s", len(pares), cpf_norm
        )

        xmls_resultado: List[str] = []
        for inicio in range(0, len(pares), MAX_IDS_POR_DOWNLOAD):
            lote = pares[inicio:inicio + MAX_IDS_POR_DOWNLOAD]
            nr_recs = [nr for (_id, nr) in lote]
            es_dl = _esocial_download(self._cnpj, nr_recs)
            es_dl_assinado = _assinar_esocial(es_dl, self._material)
            env_dl = _embrulhar_em_envelope(
                NS_SVC_DOWNLOAD,
                "SolicitarDownloadEventosPorNrRecibo",
                "solicitacao",
                es_dl_assinado,
            )
            corpo_dl = self._post_soap(URL_DOWNLOAD, ACTION_DOWNLOAD, env_dl)
            for es_el in _extrair_xmls_download(corpo_dl):
                if not _eh_s5002(es_el):
                    continue
                cpf_evt = _cpf_do_evento_xml(es_el)
                if cpf_evt and cpf_evt != cpf_norm:
                    continue
                xmls_resultado.append(etree.tostring(es_el, encoding="unicode"))

        logger.info(
            "Baixados %d eventos S-5002 para CPF %s comp %s",
            len(xmls_resultado), cpf_norm, comp_norm,
        )
        self._cache[chave] = xmls_resultado

        # Persiste em disco (mesmo lista vazia — sinaliza "ja consultado, sem eventos")
        if arquivo_cache is not None:
            arquivo_cache.parent.mkdir(parents=True, exist_ok=True)
            arquivo_cache.write_text(
                formatar_lote_xml(xmls_resultado, cpf_norm, comp_norm),
                encoding="utf-8",
            )
            logger.info("Cache em disco gravado: %s", arquivo_cache.name)

        return xmls_resultado


# ---- API publica (compat com workers/tasks.py) ---------------------------

def baixar_xmls_s5002(
    pfx_bytes: Optional[bytes],
    senha_pfx: Optional[str],
    cnpj_raiz: str,
    cpf_servidor: str,
    competencia: str,
    *,
    diretorio_cache: Optional[Path] = None,
) -> List[str]:
    """Baixa os XMLs S-5002 do servidor na competencia. Lista vazia se nenhum.

    Ordem de resolucao: cache em disco > API SOAP. Se houver cache, o
    certificado pode ser `None` (modo offline puro). Se nao houver cache
    e o certificado nao for fornecido, levanta RuntimeError.
    """
    cache_dir = diretorio_cache if diretorio_cache is not None else caminho_cache_padrao()
    cpf_norm = _normalizar_cpf(cpf_servidor)
    comp_norm = _normalizar_competencia(competencia)
    arquivo_cache = cache_dir / _nome_arquivo_cache(cpf_norm, comp_norm)

    if arquivo_cache.exists():
        logger.info("Cache em disco: %s", arquivo_cache.name)
        return extrair_xmls_de_lote(arquivo_cache.read_bytes())

    if not pfx_bytes or not senha_pfx:
        raise RuntimeError(
            f"Cache ausente para CPF {cpf_norm} comp {comp_norm} e certificado "
            "nao fornecido — passe pfx_bytes/senha_pfx para baixar do governo."
        )

    with ClienteEsocialConsulta(
        pfx_bytes, senha_pfx, cnpj_raiz, diretorio_cache=cache_dir,
    ) as c:
        return c.baixar_xmls_s5002(cpf_servidor, competencia)


@contextmanager
def abrir_sessao(
    pfx_bytes: bytes,
    senha_pfx: str,
    cnpj_raiz: str,
    *,
    diretorio_cache: Optional[Path] = None,
) -> Iterator[ClienteEsocialConsulta]:
    """Reaproveita a sessao + cache por servidor (multi-CPF, multi-competencia)."""
    cache_dir = diretorio_cache if diretorio_cache is not None else caminho_cache_padrao()
    with ClienteEsocialConsulta(
        pfx_bytes, senha_pfx, cnpj_raiz, diretorio_cache=cache_dir,
    ) as c:
        yield c

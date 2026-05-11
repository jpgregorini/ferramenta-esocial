"""Scraper web do eSocial (S-5002) baseado em HAR + cookie.

Portado do script `esocial_batch_downloader.py` (modo `cookie-run`) escrito
fora do projeto. A versao SOAP em `api_soap.py` ficou inviavel por causa de
limites de rate (10 downloads/dia/certificado) e mudancas no schema do
governo. Esta versao reproduz manualmente uma consulta web bem-sucedida.

Como funciona:
- HAR e um snapshot tecnico de uma consulta manual no portal: serve de molde
  para descobrir URL do POST, nome dos campos do form, tokens hidden, e qual
  campo representa CPF e competencia.
- Cookie e a sessao autenticada do usuario (login via gov.br + perfil de
  outorgante). Expira em horas.
- Para cada (CPF, competencia): GET na pagina do totalizador -> POST da
  consulta com CPF/competencia substituidos -> coleta links DownloadEvento
  -> GET em cada link e devolve o XML.

Excecoes especificas:
- SessionExpired: cookie expirou ou nao representa o perfil correto.
- HarTemplateChanged: portal mudou tela/campos; precisa recapturar HAR.

Nao escrever em disco. Nao logar HAR/cookie. Devolver XMLs como list[str].
"""
from __future__ import annotations

import base64
import json
import logging
import re
import time
from dataclasses import dataclass
from html import unescape
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlparse

import requests
from bs4 import BeautifulSoup


logger = logging.getLogger(__name__)


LOGIN_URL = "https://login.esocial.gov.br"
DEFAULT_TOTALIZADOR_URL = (
    "https://www.esocial.gov.br/portal/Totalizador/TotalizadorImpostoRenda"
)
KEEPALIVE_URL = "https://www.esocial.gov.br/portal/Login/ManterSessaoAtiva"
DOWNLOAD_PATTERN = re.compile(r"DownloadEvento", re.IGNORECASE)
EVENT_ID_PATTERN = re.compile(r"idEvento=(\d+)", re.IGNORECASE)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)


class SessionExpired(RuntimeError):
    """Cookie do eSocial expirou ou perfil de procurador esta errado."""


class HarTemplateChanged(RuntimeError):
    """O HAR cadastrado nao bate mais com a tela atual do portal."""


# ---------------------------------------------------------------------------
# HAR


@dataclass
class HarEntry:
    index: int
    method: str
    url: str
    post_text: str
    post_mime_type: str
    response_text: str


def _decode_har_content(content: dict[str, Any]) -> str:
    text = content.get("text")
    if not text:
        return ""
    if content.get("encoding") == "base64":
        return base64.b64decode(text).decode("utf-8", errors="replace")
    return text


def _carregar_har_entry(har_bytes: bytes, template_index: int) -> HarEntry:
    raw = json.loads(har_bytes.decode("utf-8"))
    entries = raw.get("log", {}).get("entries", [])
    if template_index < 0 or template_index >= len(entries):
        raise ValueError(f"Indice {template_index} nao existe no HAR.")

    entry = entries[template_index]
    request = entry.get("request", {})
    response = entry.get("response", {})
    post_data = request.get("postData") or {}
    return HarEntry(
        index=template_index,
        method=request.get("method", "GET").upper(),
        url=request.get("url", ""),
        post_text=post_data.get("text", ""),
        post_mime_type=post_data.get("mimeType", ""),
        response_text=_decode_har_content(response.get("content") or {}),
    )


# ---------------------------------------------------------------------------
# Normalizacoes de CPF e competencia


def _so_digitos(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _normalizar_competencia(value: str) -> str:
    digits = _so_digitos(value)
    if re.fullmatch(r"\d{4}-\d{2}", value or ""):
        return value.replace("-", "")
    if re.fullmatch(r"\d{2}/\d{4}", value or ""):
        month, year = value.split("/")
        return f"{year}{month}"
    if len(digits) == 6:
        if digits[:4].startswith("20"):
            return digits
        return f"{digits[2:]}{digits[:2]}"
    return digits


def _competencia_variantes(value: str) -> set[str]:
    normalized = _normalizar_competencia(value)
    if len(normalized) != 6:
        return {value}
    year = normalized[:4]
    month = normalized[4:]
    return {
        value,
        normalized,
        f"{year}-{month}",
        f"{month}/{year}",
        f"{month}{year}",
    }


def _formatar_competencia_como(value: str, template_value: str) -> str:
    normalized = _normalizar_competencia(value)
    if len(normalized) != 6:
        return value
    year = normalized[:4]
    month = normalized[4:]
    if re.fullmatch(r"\d{4}-\d{2}", template_value or ""):
        return f"{year}-{month}"
    if re.fullmatch(r"\d{2}/\d{4}", template_value or ""):
        return f"{month}/{year}"
    if re.fullmatch(r"\d{2}\d{4}", template_value or ""):
        return f"{month}{year}"
    return normalized


def _formatar_cpf_como(value: str, template_value: str) -> str:
    digits = _so_digitos(value)
    if len(digits) != 11:
        return value
    if re.fullmatch(r"\d{3}\.\d{3}\.\d{3}-\d{2}", template_value or ""):
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    return digits


# ---------------------------------------------------------------------------
# Parsing de HTML


def _parse_form_fields(post_text: str) -> dict[str, str]:
    return dict(parse_qsl(post_text, keep_blank_values=True))


def _encontrar_form_action(html: str, request_url: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    forms = soup.find_all("form")
    if not forms:
        return request_url
    parsed_request = urlparse(request_url)
    for form in forms:
        action = form.get("action") or request_url
        absolute = urljoin(request_url, action)
        if urlparse(absolute).path == parsed_request.path:
            return absolute
    return urljoin(request_url, forms[0].get("action") or request_url)


def _detectar_campo_por_valor(
    fields: dict[str, str], wanted_values: set[str], rotulo: str
) -> str:
    normalized_wanted = {_so_digitos(item) for item in wanted_values if _so_digitos(item)}
    exact_wanted = {item for item in wanted_values if item}

    matches: list[str] = []
    for name, value in fields.items():
        if value in exact_wanted or _so_digitos(value) in normalized_wanted:
            matches.append(name)

    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise ValueError(
            f"Nao consegui identificar o campo de {rotulo}. "
            "Confira o valor informado e o indice do HAR."
        )
    raise ValueError(
        f"Mais de um campo parece ser {rotulo}: {', '.join(matches)}. "
        "Use um HAR de consulta mais especifica."
    )


def _extrair_hidden_fields(html: str, action_url: str) -> dict[str, str]:
    soup = BeautifulSoup(html or "", "html.parser")
    parsed_action = urlparse(action_url)
    selected_form = None
    for form in soup.find_all("form"):
        absolute = urljoin(action_url, form.get("action") or action_url)
        if urlparse(absolute).path == parsed_action.path:
            selected_form = form
            break
    if selected_form is None:
        selected_form = soup.find("form")
    if selected_form is None:
        return {}

    hidden: dict[str, str] = {}
    for element in selected_form.find_all(["input", "select", "textarea"]):
        name = element.get("name")
        if not name:
            continue
        input_type = (element.get("type") or "").lower()
        if input_type == "hidden" or name.startswith("__"):
            hidden[name] = element.get("value") or ""
    return hidden


def _extrair_links_download(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html or "", "html.parser")
    links: list[str] = []
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = unescape(anchor["href"])
        if not DOWNLOAD_PATTERN.search(href):
            continue
        absolute = urljoin(base_url, href)
        if absolute in seen:
            continue
        seen.add(absolute)
        links.append(absolute)
    return links


def _id_evento_da_url(url: str) -> str:
    match = EVENT_ID_PATTERN.search(url)
    return match.group(1) if match else ""


def _motivo_resposta_de_login(url: str, text: str) -> str | None:
    """Devolve uma string descrevendo *por que* a resposta foi classificada
    como pagina de login, ou None se nao for.

    Usado por `_eh_resposta_de_login` (boolean) e pelo logger de diagnostico,
    que precisa saber qual check disparou — o de redirect (forte) ou o de
    substring no corpo (fraco, historicamente sujeito a falso positivo).
    """
    parsed = urlparse(url)
    # Redirecionou para dominio de autenticacao (caso normal de sessao expirada)
    if parsed.netloc.endswith("login.esocial.gov.br"):
        return f"redirect-para-login.esocial.gov.br url_final={url}"
    if parsed.netloc.endswith("acesso.gov.br"):
        return f"redirect-para-acesso.gov.br url_final={url}"
    # Servidor retornou 200 mas o conteudo e uma pagina de login
    # (portais que nao redirecionam mas servem a tela de login inline)
    # Nota: o check amplo "gov.br + entrar" foi removido — causa falso positivo
    # em paginas autenticadas que trazem "Entrar com gov.br" no cabecalho
    # padrao do design system gov.br. A heuristica abaixo ainda pode pegar
    # links de logout / referencias em JS — por isso o helper devolve o
    # snippet, que o logger usa pra distinguir falso positivo no campo.
    lowered = (text or "")[:5000].lower()
    idx = lowered.find("login.esocial.gov.br")
    if idx >= 0:
        bruto = text or ""
        contexto = bruto[max(0, idx - 80) : idx + 100]
        contexto_limpo = " ".join(contexto.split())
        return f"substring-no-corpo snippet={contexto_limpo!r}"
    return None


def _eh_resposta_de_login(url: str, text: str) -> bool:
    return _motivo_resposta_de_login(url, text) is not None


def _logar_resposta_suspeita_de_login(
    contexto: str,
    *,
    url_final: str,
    status: int,
    body: str,
    motivo: str,
) -> None:
    """Log de diagnostico antes de levantar SessionExpired.

    Nao loga cookie nem HAR — so url final, status, titulo e o motivo
    (que inclui um snippet curto quando o disparo veio do corpo). O alvo
    e descobrir se estamos caindo em falso positivo da heuristica de
    substring vs. redirect real para o dominio de login.
    """
    titulo = ""
    try:
        soup = BeautifulSoup(body or "", "html.parser")
        if soup.title and soup.title.string:
            titulo = soup.title.string.strip()[:200]
    except Exception:  # noqa: BLE001
        pass
    logger.warning(
        "[diag-session] %s | HTTP=%d url_final=%s titulo=%r motivo=%s",
        contexto, status, url_final, titulo, motivo,
    )


def _parece_sem_resultado(html: str) -> bool:
    lowered = (html or "").lower()
    marcadores = [
        "nenhum registro",
        "nenhum resultado",
        "não foram encontrados",
        "nao foram encontrados",
        "sem resultado",
        "não há dados",
        "nao ha dados",
    ]
    return any(m in lowered for m in marcadores)


def _parece_erro_servidor(html: str) -> bool:
    lowered = (html or "")[:10000].lower()
    marcadores = [
        "server error",
        "erro de servidor",
        "erro interno",
        "runtime error",
        "yellow screen of death",
        "exception details",
    ]
    return any(m in lowered for m in marcadores)


def _validar_template_contra_pagina_viva(template: dict[str, Any], live_html: str) -> None:
    hidden = _extrair_hidden_fields(live_html, template["post_url"])
    missing_hidden = [n for n in template.get("hidden_fields", {}) if n not in hidden]
    missing_required = [
        n
        for n in [template["cpf_field"], template["competencia_field"]]
        if n not in live_html
    ]
    if missing_required:
        raise HarTemplateChanged(
            "O HAR parece incompativel com a tela atual: "
            f"campo(s) da consulta ausente(s) no HTML vivo: {', '.join(missing_required)}. "
            "Capture um novo HAR de uma consulta manual que funcione."
        )
    if len(missing_hidden) >= 3:
        raise HarTemplateChanged(
            "O HAR parece incompativel com a tela atual: varios campos hidden do molde "
            f"nao aparecem mais ({', '.join(missing_hidden[:5])}). "
            "Capture um novo HAR de uma consulta manual que funcione."
        )


def _validar_resposta_da_consulta(response_url: str, status: int, html: str) -> None:
    motivo = _motivo_resposta_de_login(response_url, html)
    if motivo is not None:
        _logar_resposta_suspeita_de_login(
            "POST consulta totalizador",
            url_final=response_url,
            status=status,
            body=html,
            motivo=motivo,
        )
        raise SessionExpired("Cookie/sessao expirado ou perfil de procurador nao selecionado.")
    if status >= 500 or _parece_erro_servidor(html):
        raise HarTemplateChanged(
            f"A consulta retornou erro do portal (HTTP {status}). "
            "Geralmente indica HAR incompativel, campos enviados incorretos "
            "ou perfil/outorgante diferente do usado para capturar o HAR."
        )


# ---------------------------------------------------------------------------
# API publica


def inspecionar_har_para_indices(har_bytes: bytes) -> list[dict[str, Any]]:
    """Procura POSTs candidatos a serem o template da consulta S-5002.

    Como a captura do HAR e tecnica e o usuario nao sabe de antemao qual e
    o indice correto, esta funcao varre os entries e devolve uma lista
    ordenada por relevancia. Criterios de pontuacao:

    - URL contem TotalizadorImpostoRenda          (+100)
    - Resposta contem links DownloadEvento         (+50)
    - URL contem Totalizador (mas nao ImpostoRenda) (+30)
    - Resposta e HTML                              (+5)

    Retorna lista de dicts {index, url, score, motivos}.
    """
    try:
        raw = json.loads(har_bytes.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"HAR invalido: {exc}") from exc

    entries = raw.get("log", {}).get("entries", [])
    candidatos: list[dict[str, Any]] = []

    for i, entry in enumerate(entries):
        request = entry.get("request", {})
        if (request.get("method") or "").upper() != "POST":
            continue
        url = request.get("url", "")
        response = entry.get("response", {})
        content = response.get("content") or {}
        mime_type = content.get("mimeType", "")
        body = _decode_har_content(content)

        score = 0
        motivos: list[str] = []
        if "TotalizadorImpostoRenda" in url:
            score += 100
            motivos.append("URL aponta para TotalizadorImpostoRenda")
        elif "Totalizador" in url:
            score += 30
            motivos.append("URL aponta para Totalizador")
        if "DownloadEvento" in body:
            score += 50
            motivos.append("Resposta contem links DownloadEvento")
        if "text/html" in mime_type:
            score += 5

        if score > 0:
            candidatos.append(
                {
                    "index": i,
                    "url": url,
                    "score": score,
                    "motivos": motivos,
                }
            )

    candidatos.sort(key=lambda c: c["score"], reverse=True)
    return candidatos


def criar_template_de_har(
    har_bytes: bytes,
    template_index: int,
    template_cpf: str,
    template_competencia: str,
) -> dict[str, Any]:
    """Le o HAR, valida e devolve um molde reutilizavel para as consultas.

    O dict retornado contem URL da pagina, URL do POST, campos do form,
    nome do campo de CPF e nome do campo de competencia.
    """
    entry = _carregar_har_entry(har_bytes, template_index)
    if entry.method != "POST":
        raise ValueError(
            f"O indice {template_index} e {entry.method}; esperado POST da consulta."
        )

    fields = _parse_form_fields(entry.post_text)
    cpf_field = _detectar_campo_por_valor(fields, {template_cpf}, "CPF")
    competencia_field = _detectar_campo_por_valor(
        fields, _competencia_variantes(template_competencia), "competencia"
    )
    post_url = _encontrar_form_action(entry.response_text, entry.url)
    page_url = entry.url
    hidden_fields = _extrair_hidden_fields(entry.response_text, post_url)

    return {
        "version": 1,
        "template_index": template_index,
        "method": entry.method,
        "page_url": page_url,
        "post_url": post_url,
        "fields": fields,
        "hidden_fields": hidden_fields,
        "cpf_field": cpf_field,
        "cpf_template_value": fields.get(cpf_field, ""),
        "competencia_field": competencia_field,
        "competencia_template_value": fields.get(competencia_field, ""),
    }


def validar_cookie_esocial(cookie: str) -> str:
    """Sanitiza e valida o cookie do eSocial WEB Geral.

    O usuario costuma colar o valor inteiro do cabecalho Cookie copiado do
    DevTools. Aceitamos ou nao o prefixo `cookie:`. Validacao minima:
    - nao vazio depois de strip
    - contem `ASP.NET_SessionId` (cookie obrigatorio do portal; se nao tem,
      o usuario provavelmente copiou o cookie errado, o de outro dominio,
      ou um pedaco truncado)

    Devolve o cookie ja sanitizado (sem prefixo `cookie:` e sem espacos
    nas pontas). Levanta ValueError com mensagem amigavel em caso de
    problema — o caller transforma em HTTP 422.
    """
    cookie = (cookie or "").strip()
    if cookie.lower().startswith("cookie:"):
        cookie = cookie.split(":", 1)[1].strip()
    if not cookie:
        raise ValueError("Cookie vazio.")
    if "ASP.NET_SessionId" not in cookie:
        raise ValueError(
            "Cookie nao contem ASP.NET_SessionId. "
            "Copie o valor inteiro do cabecalho Cookie de uma requisicao "
            "autenticada do eSocial WEB Geral (DevTools > Network > qualquer "
            "request da pagina do totalizador > Headers > Cookie)."
        )
    return cookie


def criar_sessao_com_cookie(cookie: str) -> requests.Session:
    """Monta uma requests.Session com o cookie e User-Agent do Chrome."""
    cookie = validar_cookie_esocial(cookie)
    sessao = requests.Session()
    sessao.headers.update(
        {
            "Cookie": cookie,
            "User-Agent": USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        }
    )
    return sessao


def keep_alive_sessao(sessao: requests.Session, referer: str, timeout: int = 30) -> float:
    """Bate em /portal/Login/ManterSessaoAtiva. Levanta SessionExpired se o
    cookie ja venceu. Devolve a duracao em segundos (util para o log da
    execucao decidir se o keep-alive virou gargalo)."""
    t0 = time.monotonic()
    response = sessao.get(
        KEEPALIVE_URL,
        timeout=timeout,
        allow_redirects=False,
        headers={
            "Accept": "*/*",
            "Referer": referer,
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    duracao = time.monotonic() - t0
    location = response.headers.get("location", "")
    if response.status_code in {301, 302, 303, 307, 308} and "login.esocial.gov.br" in location:
        _logar_resposta_suspeita_de_login(
            "keep-alive",
            url_final=response.url,
            status=response.status_code,
            body="",
            motivo=f"redirect-via-Location header location={location}",
        )
        raise SessionExpired("Cookie expirado no keep-alive.")
    motivo_keepalive = _motivo_resposta_de_login(response.url, response.text)
    if motivo_keepalive is not None:
        _logar_resposta_suspeita_de_login(
            "keep-alive",
            url_final=response.url,
            status=response.status_code,
            body=response.text,
            motivo=motivo_keepalive,
        )
        raise SessionExpired("Cookie expirado no keep-alive.")
    logger.info("Keep-alive HTTP %d em %.2fs", response.status_code, duracao)
    return duracao


def _montar_fields(template: dict[str, Any], live_html: str, cpf: str, competencia: str) -> dict[str, str]:
    fields = dict(template["fields"])
    fields.update(_extrair_hidden_fields(live_html, template["post_url"]))
    fields[template["cpf_field"]] = _formatar_cpf_como(
        cpf, template.get("cpf_template_value", "")
    )
    fields[template["competencia_field"]] = _formatar_competencia_como(
        competencia, template.get("competencia_template_value", "")
    )
    return fields


_PAGINA_CACHE_ATTR = "_esocial_pagina_cache"


def _obter_pagina_totalizador(
    sessao: requests.Session,
    template: dict[str, Any],
    timeout: int,
    forcar_refresh: bool,
) -> str:
    """Devolve o HTML da pagina do totalizador, reutilizando entre pares.

    O HTML carrega tokens hidden (ViewState/__EVENTVALIDATION/RequestVerificationToken)
    que sao reaproveitaveis dentro da mesma sessao ASP.NET. Pegar a pagina de
    novo a cada par dobrava o RTT. Cacheamos como atributo da Session para
    nao precisar mudar a assinatura publica nem invadir o template.

    Se `forcar_refresh=True` ou se nao ha cache, faz GET. Logamos a duracao
    para o usuario perceber se essa parte virar gargalo.
    """
    if not forcar_refresh:
        cache = getattr(sessao, _PAGINA_CACHE_ATTR, None)
        if cache:
            return cache

    t0 = time.monotonic()
    page_response = sessao.get(
        template["page_url"],
        timeout=timeout,
        headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
    )
    duracao = time.monotonic() - t0
    motivo = _motivo_resposta_de_login(page_response.url, page_response.text)
    if motivo is not None:
        _logar_resposta_suspeita_de_login(
            "GET pagina totalizador",
            url_final=page_response.url,
            status=page_response.status_code,
            body=page_response.text,
            motivo=motivo,
        )
        raise SessionExpired("Cookie expirado ao abrir a pagina do totalizador.")
    page_response.raise_for_status()
    _validar_template_contra_pagina_viva(template, page_response.text)
    setattr(sessao, _PAGINA_CACHE_ATTR, page_response.text)
    logger.info("GET pagina totalizador HTTP %d em %.2fs", page_response.status_code, duracao)
    return page_response.text


def baixar_xmls_s5002_web(
    sessao: requests.Session,
    template: dict[str, Any],
    cpf: str,
    competencia: str,
    timeout: int = 90,
) -> list[str]:
    """Baixa todos os XMLs S-5002 do (cpf, competencia) via portal web.

    Retorna a lista de XMLs como strings UTF-8. Lista vazia indica que a
    consulta executou mas nao havia eventos no periodo.

    Otimizacao: o HTML da pagina do totalizador e cacheado por sessao (mesmo
    objeto entre pares). Se o POST falhar com erro de servidor — sintoma
    classico de ViewState velho — invalidamos o cache e refazemos uma vez.

    Levanta:
    - SessionExpired: cookie expirou.
    - HarTemplateChanged: portal mudou ou HAR esta velho.
    - requests.HTTPError / RequestException em outros erros de rede.
    """
    cpf = (cpf or "").strip()
    competencia = (competencia or "").strip()
    if not cpf or not competencia:
        raise ValueError("CPF ou competencia vazios.")

    post_response = None
    ultimo_erro: Exception | None = None
    for tentativa in (1, 2):
        page_html = _obter_pagina_totalizador(
            sessao, template, timeout, forcar_refresh=(tentativa == 2)
        )
        fields = _montar_fields(template, page_html, cpf, competencia)
        t0 = time.monotonic()
        post_response = sessao.post(
            template["post_url"],
            data=fields,
            timeout=timeout,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Referer": template["page_url"],
            },
        )
        duracao_post = time.monotonic() - t0
        logger.info(
            "POST consulta cpf=%s competencia=%s HTTP %d em %.2fs (tent=%d)",
            cpf, competencia, post_response.status_code, duracao_post, tentativa,
        )
        # 5xx ou redirect estranho na 1a tentativa = provavel ViewState velho.
        # Invalida cache e refaz na 2a tentativa.
        if post_response.status_code >= 500 and tentativa == 1:
            setattr(sessao, _PAGINA_CACHE_ATTR, None)
            ultimo_erro = RuntimeError(
                f"POST retornou HTTP {post_response.status_code} — invalidando cache da pagina."
            )
            continue
        try:
            _validar_resposta_da_consulta(
                post_response.url, post_response.status_code, post_response.text
            )
            post_response.raise_for_status()
            break
        except HarTemplateChanged as exc:
            if tentativa == 1:
                setattr(sessao, _PAGINA_CACHE_ATTR, None)
                ultimo_erro = exc
                continue
            raise

    assert post_response is not None  # garantido pelo loop acima

    links = _extrair_links_download(post_response.text, post_response.url)
    if not links:
        if _parece_sem_resultado(post_response.text):
            return []
        if ultimo_erro:
            raise HarTemplateChanged(
                f"Consulta nao retornou links nem mensagem clara apos retry. {ultimo_erro}"
            )
        raise HarTemplateChanged(
            "A consulta nao retornou link DownloadEvento nem mensagem clara de "
            "sem resultado. O HAR pode ter mudado ou os campos enviados nao batem."
        )

    xmls: list[str] = []
    for link in links:
        t0 = time.monotonic()
        download_response = sessao.get(
            link,
            timeout=timeout,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Referer": post_response.url,
            },
        )
        duracao_dl = time.monotonic() - t0
        preview = download_response.content[:2000].decode("utf-8", errors="replace")
        motivo_dl = _motivo_resposta_de_login(download_response.url, preview)
        if motivo_dl is not None:
            _logar_resposta_suspeita_de_login(
                "GET DownloadEvento",
                url_final=download_response.url,
                status=download_response.status_code,
                body=preview,
                motivo=motivo_dl,
            )
            raise SessionExpired("Cookie expirado ao baixar XML.")
        download_response.raise_for_status()

        content_type = download_response.headers.get("content-type", "")
        body = download_response.content
        if "xml" not in content_type.lower() and not body.lstrip().startswith(b"<"):
            raise RuntimeError(f"Resposta de download nao parece XML: {content_type}")

        evento_id = _id_evento_da_url(link)
        logger.info(
            "XML baixado cpf=%s competencia=%s id_evento=%s tamanho=%d em %.2fs",
            cpf, competencia, evento_id or "?", len(body), duracao_dl,
        )
        xmls.append(body.decode("utf-8", errors="replace"))

    return xmls

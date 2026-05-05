"""
scraper_esocial.py — Scraper web do portal eSocial (plano A, Playwright end-to-end).

Fluxo:
1. Abre Chromium com perfil persistente + certificado A1 injetado (client_certificates).
2. Na primeira execução, o usuário resolve o hCaptcha manualmente no gov.br.
   Sessão fica salva em ./esocial_profile/ — próximas execuções podem pular login.
3. Troca perfil para PROCURADOR_PJ com o CNPJ informado.
4. Abre o Totalizador de Imposto de Renda (S-5002), faz a consulta por CPF+competência.
5. Extrai os idEvento da tabela e baixa cada XML via DownloadEvento.
6. Salva em ./xmls/{cnpj}/{competencia}/{cpf}_{idEvento}.xml.

USO RÁPIDO (VS Code):
    1. Abrir este arquivo no VS Code.
    2. Editar o bloco CONFIG abaixo com seus valores.
    3. Selecionar o interpretador: Cmd+Shift+P → "Python: Select Interpreter"
       → escolher ./venv/bin/python (já criado nesta pasta).
    4. F5 (ou clicar no botão ▶ Run/Debug). Pronto.

USO POR CLI (opcional, sobrescreve o CONFIG):
    ./venv/bin/python scraper_esocial.py --cpf 924.706.101-68 --competencia 12/2025
"""

import argparse
import csv
import logging
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import (
    Page,
    BrowserContext,
    TimeoutError as PWTimeout,
    sync_playwright,
)


# ══════════════════════════════════════════════════════════════════════════════
# ► CONFIG — edite aqui e dê F5 no VS Code (não precisa de argumento de CLI)
# ══════════════════════════════════════════════════════════════════════════════
CONFIG = {
    # Certificado A1 — pode ser caminho relativo a esta pasta ou absoluto.
    "pfx": "minerva.pfx",
    "senha_pfx": "123456",

    # CNPJ do procurador PJ (com ou sem máscara).
    "cnpj": "37.500.949/0001-60",

    # Competência da folha (MM/AAAA). 13 = décimo terceiro.
    "competencia": "12/2025",

    # CPF único OU caminho de CSV com coluna "cpf". Use um e deixe o outro None.
    "cpf": "924.706.101-68",
    "cpfs_csv": None,

    # Pastas (relativas a esta pasta ou absolutas).
    "profile_dir": "./esocial_profile",  # cookies/sessão persistente
    "saida": "./xmls",                   # destino dos XMLs

    # False = abre janela do Chromium (necessário no 1º login p/ resolver hCaptcha).
    # True = sem interface (use só depois que o login já estiver salvo no profile_dir).
    "headless": False,

    # Minutos para o usuário concluir o login manual (hCaptcha + cert).
    "login_timeout_min": 5,
}
# ══════════════════════════════════════════════════════════════════════════════

# ──────────────────────────────────────────────────────────────────────────────
# Constantes do portal eSocial
# ──────────────────────────────────────────────────────────────────────────────
URL_PORTAL = "https://www.esocial.gov.br/portal/"
URL_HOME_INICIAL = "https://www.esocial.gov.br/portal/Home/Inicial"
URL_TROCAR_PERFIL = "https://www.esocial.gov.br/portal/Home/Index?trocarPerfil=true"
URL_RECUPERAR_PERFIL = "https://www.esocial.gov.br/portal/Home/RecuperarPerfilAcesso"
URL_INDEX_PROCURACAO = "https://www.esocial.gov.br/portal/Home/IndexProcuracao"
URL_TOTALIZADOR_BASE = "https://www.esocial.gov.br/portal/Totalizador/TotalizadorImpostoRenda"
URL_DOWNLOAD_EVENTO = "https://www.esocial.gov.br/portal/Totalizador/TotalizadorImpostoRenda/DownloadEvento"

# Origin que pede mTLS no fluxo de login do gov.br — é onde o cert A1 é apresentado.
ORIGIN_CERTIFICADO = "https://certificado.sso.acesso.gov.br" 

PERFIL_PROCURADOR_PJ = "PROCURADOR_PJ"
TIPO_EMPREGADOR_ORGAO_PUBLICO = "EMPREGADOR_ORGAO_PUBLICO"

THROTTLE_DOWNLOAD_SEG = 2.0  # regra do CLAUDE.md: 2s entre downloads

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("scraper_esocial")


# ──────────────────────────────────────────────────────────────────────────────
# Utilidades
# ──────────────────────────────────────────────────────────────────────────────
def somente_numeros(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def formatar_cnpj(cnpj: str) -> str:
    """Formata CNPJ em 99.999.999/9999-99."""
    n = somente_numeros(cnpj)
    if len(n) != 14:
        raise ValueError(f"CNPJ inválido: {cnpj}")
    return f"{n[0:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:14]}"


def formatar_cpf(cpf: str) -> str:
    """Formata CPF em 999.999.999-99."""
    n = somente_numeros(cpf)
    if len(n) != 11:
        raise ValueError(f"CPF inválido: {cpf}")
    return f"{n[0:3]}.{n[3:6]}.{n[6:9]}-{n[9:11]}"


def validar_competencia(competencia: str) -> str:
    """Aceita MM/YYYY e retorna normalizado."""
    m = re.match(r"^(\d{2})/(\d{4})$", competencia)
    if not m:
        raise ValueError(f"Competência inválida (esperado MM/AAAA): {competencia}")
    mes, ano = int(m.group(1)), int(m.group(2))
    if not (1 <= mes <= 13):  # 13 = décimo terceiro
        raise ValueError(f"Mês inválido: {mes}")
    return f"{mes:02d}/{ano}"


def competencia_para_pasta(competencia: str) -> str:
    mes, ano = competencia.split("/")
    return f"{ano}-{mes}"


# ──────────────────────────────────────────────────────────────────────────────
# Login / Sessão
# ──────────────────────────────────────────────────────────────────────────────
def abrir_contexto(
    p,
    pfx_path: Path,
    senha_pfx: str,
    user_data_dir: Path,
    headless: bool,
) -> BrowserContext:
    """Abre um contexto persistente usando o Google Chrome instalado no sistema.

    Diferenças em relação ao Chromium-for-Testing (que falhava no hCaptcha):
    - channel="chrome": usa o binário do Chrome estável instalado, com Widevine,
      fontes do sistema e fingerprint reconhecido pelo hCaptcha.
    - --disable-blink-features=AutomationControlled: remove a flag que o
      hCaptcha usa para detectar automação.
    - User-agent forçado para o de um Chrome real (sem o sufixo HeadlessChrome).
    - init_script apaga navigator.webdriver antes de qualquer JS da página rodar.
    """
    user_data_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Abrindo Chrome (channel=chrome, user_data_dir=%s, headless=%s)", user_data_dir, headless)

    contexto = p.chromium.launch_persistent_context(
        user_data_dir=str(user_data_dir),
        channel="chrome",
        headless=headless,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-features=IsolateOrigins,site-per-process",
        ],
        ignore_default_args=["--enable-automation"],
        client_certificates=[
            {
                "origin": ORIGIN_CERTIFICADO,
                "pfxPath": str(pfx_path),
                "passphrase": senha_pfx,
            }
        ],
        viewport={"width": 1400, "height": 900},
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        locale="pt-BR",
        timezone_id="America/Sao_Paulo",
        ignore_https_errors=True,
    )

    contexto.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    )
    return contexto


def esta_logado(page: Page) -> bool:
    """Heurística simples: se a URL cai em /portal/Home/ e não é tela de login."""
    url = page.url.lower()
    return "esocial.gov.br/portal/home" in url


def fazer_login_interativo(page: Page, timeout_min: int = 5) -> None:
    """Abre o portal e aguarda o usuário concluir o login manualmente (hCaptcha + cert)."""
    logger.info("Navegando para %s", URL_PORTAL)
    page.goto(URL_PORTAL, wait_until="domcontentloaded")

    if esta_logado(page):
        logger.info("Sessão já autenticada (cookies persistentes)")
        return

    print("\n" + "=" * 72)
    print("  LOGIN NECESSÁRIO")
    print("  Clique em 'Entrar com gov.br' → 'Seu certificado digital',")
    print(f"  resolva o hCaptcha. Você tem {timeout_min} min.")
    print("=" * 72 + "\n")

    # Aguarda navegação concluir na Home do portal logado.
    try:
        page.wait_for_url(
            re.compile(r"esocial\.gov\.br/portal/Home/", re.I),
            timeout=timeout_min * 60 * 1000,
        )
    except PWTimeout:
        raise RuntimeError("Timeout aguardando login manual.")
    logger.info("Login concluído")


# ──────────────────────────────────────────────────────────────────────────────
# Troca de perfil para PROCURADOR_PJ
# ──────────────────────────────────────────────────────────────────────────────
def trocar_perfil_procurador_pj(page: Page, cnpj_formatado: str) -> None:
    """Replica o fluxo de troca de perfil visto no HAR."""
    logger.info("Trocando perfil para PROCURADOR_PJ / %s", cnpj_formatado)

    # 1. Página de troca de perfil (garante estado intermediário).
    page.goto(URL_TROCAR_PERFIL, wait_until="domcontentloaded")

    # 2. "Recuperar" perfil (retorna JSON com dados da procuração).
    resp_recuperar = page.request.get(
        URL_RECUPERAR_PERFIL,
        params={"perfilAcesso": PERFIL_PROCURADOR_PJ, "inscricao": cnpj_formatado},
        headers={"Referer": URL_TROCAR_PERFIL, "Accept": "*/*"},
    )
    if not resp_recuperar.ok:
        raise RuntimeError(
            f"Falha RecuperarPerfilAcesso: HTTP {resp_recuperar.status} — {resp_recuperar.text()[:300]}"
        )

    # 3. POST IndexProcuracao — form encoding exatamente como no HAR.
    form = {
        "perfil": "5",
        "trocarPerfil": "true",
        "podeSerMicroPequenaEmpresa": "False",
        "tipoInscricao": "1",
        "EhOrgaoPublico": "False",
        "logadoComCertificadoDigital": "True",
        "permitirRepresentanteLegal": "False",
        "perfilAcesso": PERFIL_PROCURADOR_PJ,
        "procuradorCpf": "",
        "procuradorCnpj": cnpj_formatado,
        "representanteCnpj": "",
        "inscricao": "",
        "inscricaoJudiciario": "",
        "numeroProcessoJudiciario": "",
    }
    resp_index = page.request.post(
        URL_INDEX_PROCURACAO,
        params={
            "procuradorCnpj": cnpj_formatado,
            "procuradorCpf": "",
            "tipoEmpregador": "op",
        },
        form=form,
        headers={"Referer": URL_TROCAR_PERFIL},
    )
    if not resp_index.ok:
        raise RuntimeError(
            f"Falha IndexProcuracao: HTTP {resp_index.status} — {resp_index.text()[:300]}"
        )

    # 4. Força carregamento da Home como órgão público — gera o GUID do Totalizador.
    page.goto(
        f"{URL_HOME_INICIAL}?tipoEmpregador={TIPO_EMPREGADOR_ORGAO_PUBLICO}",
        wait_until="domcontentloaded",
    )
    logger.info("Perfil PROCURADOR_PJ ativo")


# ──────────────────────────────────────────────────────────────────────────────
# Totalizador IR (S-5002)
# ──────────────────────────────────────────────────────────────────────────────
RE_GUID = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I
)


def obter_url_totalizador(page: Page) -> str:
    """Pega o link do card 'Totalizador IR' da Home (contém o GUID de sessão)."""
    html = page.content()
    m = re.search(
        r'href="([^"]*TotalizadorImpostoRenda\?id=' + RE_GUID.pattern + r'[^"]*)"',
        html,
        re.I,
    )
    if m:
        return urljoin(URL_PORTAL, m.group(1))

    # Fallback: procura qualquer GUID na página ligado ao Totalizador.
    m = re.search(
        r"TotalizadorImpostoRenda\?id=(" + RE_GUID.pattern + r")", html, re.I
    )
    if m:
        return f"{URL_TOTALIZADOR_BASE}?id={m.group(1)}"

    raise RuntimeError(
        "Não encontrei o link do Totalizador IR na Home. "
        "Verifique se o perfil PROCURADOR_PJ tem acesso ao S-5002."
    )


def consultar_cpf(page: Page, url_totalizador: str, cpf_formatado: str, competencia: str) -> str:
    """Submete o form de consulta e retorna o HTML da página de resultados."""
    logger.info("Consultando CPF %s competência %s", cpf_formatado, competencia)

    page.goto(url_totalizador, wait_until="domcontentloaded")

    # Preenche os campos do form com os name-attrs vistos no POST do HAR.
    page.locator('input[name="PeriodoApuracaoPesquisa"]').first.fill(competencia)
    page.locator('input[name="CpfPesquisa"]').first.fill(cpf_formatado)

    # Dispara submit — botão pode variar, tentamos algumas formas.
    with page.expect_navigation(wait_until="domcontentloaded", timeout=60_000):
        submetido = False
        for seletor in [
            'button[type="submit"]',
            'input[type="submit"]',
            'button:has-text("Pesquisar")',
            'button:has-text("Consultar")',
        ]:
            btn = page.locator(seletor).first
            if btn.count() > 0:
                btn.click()
                submetido = True
                break
        if not submetido:
            # Último recurso: submete o primeiro form via JS.
            page.evaluate("document.querySelector('form').submit()")

    return page.content()


def extrair_eventos(html: str) -> list[dict]:
    """Extrai (idEvento, recibo) da tabela de resultados."""
    eventos = []
    vistos = set()
    for m in re.finditer(
        r"DownloadEvento\?idEvento=(\d+)&recibo=([^\"'\s&<>]*)", html
    ):
        id_evento = m.group(1)
        recibo = m.group(2)
        if id_evento in vistos:
            continue
        vistos.add(id_evento)
        eventos.append({"idEvento": id_evento, "recibo": recibo})
    return eventos


def baixar_xml(page: Page, id_evento: str, recibo: str, url_totalizador: str) -> bytes:
    """Baixa o XML do evento usando os cookies da sessão atual."""
    resp = page.request.get(
        URL_DOWNLOAD_EVENTO,
        params={"idEvento": id_evento, "recibo": recibo},
        headers={"Referer": url_totalizador, "Accept": "application/xml,*/*"},
    )
    if not resp.ok:
        raise RuntimeError(
            f"HTTP {resp.status} ao baixar idEvento={id_evento}: {resp.text()[:200]}"
        )
    conteudo = resp.body()
    if not conteudo or not conteudo.lstrip().startswith(b"<"):
        raise RuntimeError(
            f"Conteúdo não parece XML para idEvento={id_evento}: {conteudo[:200]!r}"
        )
    return conteudo


# ──────────────────────────────────────────────────────────────────────────────
# Orquestração
# ──────────────────────────────────────────────────────────────────────────────
def processar_cpfs(
    page: Page,
    cpfs: list[str],
    competencia: str,
    cnpj_formatado: str,
    pasta_saida: Path,
) -> dict:
    """Itera sobre a lista de CPFs, salva XMLs, retorna resumo."""
    url_totalizador = obter_url_totalizador(page)
    logger.info("URL do Totalizador: %s", url_totalizador)

    cnpj_numerico = somente_numeros(cnpj_formatado)
    comp_pasta = competencia_para_pasta(competencia)
    destino = pasta_saida / cnpj_numerico / comp_pasta
    destino.mkdir(parents=True, exist_ok=True)

    resumo = {"ok": [], "sem_eventos": [], "erro": []}

    for i, cpf in enumerate(cpfs, start=1):
        try:
            cpf_formatado = formatar_cpf(cpf)
            cpf_numerico = somente_numeros(cpf)
        except ValueError as erro:
            logger.error("CPF inválido: %s (%s)", cpf, erro)
            resumo["erro"].append({"cpf": cpf, "erro": str(erro)})
            continue

        logger.info("[%d/%d] CPF %s", i, len(cpfs), cpf_formatado)
        try:
            html = consultar_cpf(page, url_totalizador, cpf_formatado, competencia)
            eventos = extrair_eventos(html)

            if not eventos:
                logger.warning("  Nenhum evento S-5002 encontrado")
                resumo["sem_eventos"].append(cpf_formatado)
                continue

            logger.info("  %d evento(s) encontrado(s)", len(eventos))
            for ev in eventos:
                xml_bytes = baixar_xml(
                    page, ev["idEvento"], ev["recibo"], url_totalizador
                )
                nome = f"{cpf_numerico}_{ev['idEvento']}.xml"
                (destino / nome).write_bytes(xml_bytes)
                logger.info("  ✅ %s (%d bytes)", nome, len(xml_bytes))
                time.sleep(THROTTLE_DOWNLOAD_SEG)

            resumo["ok"].append({"cpf": cpf_formatado, "eventos": len(eventos)})
        except Exception as erro:
            logger.exception("  Falha no CPF %s: %s", cpf_formatado, erro)
            resumo["erro"].append({"cpf": cpf_formatado, "erro": str(erro)})

    return resumo


def carregar_cpfs(cpf_unico: str | None, cpfs_csv: str | None) -> list[str]:
    if cpf_unico:
        return [cpf_unico]
    if cpfs_csv:
        caminho = Path(cpfs_csv)
        if not caminho.is_absolute():
            caminho = (Path(__file__).parent / caminho).resolve()
        if not caminho.exists():
            raise FileNotFoundError(f"CSV não encontrado: {caminho}")
        with caminho.open(newline="", encoding="utf-8") as f:
            leitor = csv.DictReader(f)
            if "cpf" not in (leitor.fieldnames or []):
                raise ValueError("CSV precisa ter coluna 'cpf'")
            return [linha["cpf"].strip() for linha in leitor if linha.get("cpf")]
    raise ValueError("Informe um CPF (CONFIG['cpf'] ou --cpf) ou um CSV (CONFIG['cpfs_csv'] ou --cpfs-csv)")


def resolver_caminho(caminho_str: str) -> Path:
    """Resolve caminho relativo em relação à pasta deste arquivo (não ao CWD)."""
    p = Path(caminho_str).expanduser()
    if not p.is_absolute():
        p = (Path(__file__).parent / p).resolve()
    return p


def parsear_args() -> dict:
    """CLI override do CONFIG. Argumento ausente → usa o valor do CONFIG."""
    parser = argparse.ArgumentParser(
        description="Scraper web do portal eSocial (S-5002). "
                    "Sem argumentos, usa o bloco CONFIG no topo do arquivo."
    )
    parser.add_argument("--pfx")
    parser.add_argument("--senha-pfx")
    parser.add_argument("--cnpj")
    parser.add_argument("--competencia")
    parser.add_argument("--cpf")
    parser.add_argument("--cpfs-csv")
    parser.add_argument("--profile-dir")
    parser.add_argument("--saida")
    parser.add_argument("--headless", action="store_true", default=None)
    parser.add_argument("--login-timeout", type=int)
    args = parser.parse_args()

    cfg = dict(CONFIG)
    mapa = {
        "pfx": args.pfx,
        "senha_pfx": args.senha_pfx,
        "cnpj": args.cnpj,
        "competencia": args.competencia,
        "cpf": args.cpf,
        "cpfs_csv": args.cpfs_csv,
        "profile_dir": args.profile_dir,
        "saida": args.saida,
        "headless": args.headless,
        "login_timeout_min": args.login_timeout,
    }
    for chave, valor in mapa.items():
        if valor is not None:
            cfg[chave] = valor
    # Se passou --cpf, zera CSV (e vice-versa) pra evitar ambiguidade.
    if args.cpf:
        cfg["cpfs_csv"] = None
    elif args.cpfs_csv:
        cfg["cpf"] = None
    return cfg


def main() -> int:
    cfg = parsear_args()

    try:
        competencia = validar_competencia(cfg["competencia"])
        cnpj_formatado = formatar_cnpj(cfg["cnpj"])
        cpfs = carregar_cpfs(cfg.get("cpf"), cfg.get("cpfs_csv"))
    except (ValueError, FileNotFoundError) as erro:
        logger.error("Configuração inválida: %s", erro)
        return 2

    pfx_path = resolver_caminho(cfg["pfx"])
    if not pfx_path.exists():
        logger.error("Arquivo .pfx não encontrado: %s", pfx_path)
        return 2

    user_data_dir = resolver_caminho(cfg["profile_dir"])
    pasta_saida = resolver_caminho(cfg["saida"])

    with sync_playwright() as p:
        contexto = abrir_contexto(
            p, pfx_path, cfg["senha_pfx"], user_data_dir, cfg["headless"]
        )
        try:
            page = contexto.pages[0] if contexto.pages else contexto.new_page()
            fazer_login_interativo(page, timeout_min=cfg["login_timeout_min"])
            trocar_perfil_procurador_pj(page, cnpj_formatado)
            resumo = processar_cpfs(page, cpfs, competencia, cnpj_formatado, pasta_saida)
        finally:
            contexto.close()

    print("\n" + "=" * 60)
    print("  RESUMO")
    print("=" * 60)
    print(f"  ✅ OK             : {len(resumo['ok'])}")
    print(f"  ⚠  Sem eventos    : {len(resumo['sem_eventos'])}")
    print(f"  ❌ Erros          : {len(resumo['erro'])}")
    for erro in resumo["erro"]:
        print(f"     - {erro['cpf']}: {erro['erro']}")
    return 0 if not resumo["erro"] else 1


if __name__ == "__main__":
    sys.exit(main())

"""Parser Betha v2 — ficha financeira anual (relatorio ARFicha_Financeira).

Sucessor do `betha_v1`, com mapeamento corrigido apos validacao contra XML
real do eSocial em 2026-05-01:

    - vlrRendTrib agora vem da linha **BASE PREVIDÊNCIA** (era BASE IRRF no v1).
      O eSocial reporta o rendimento bruto tributavel, nao a base liquida de
      INSS+dependentes. BASE PREVIDÊNCIA bate; BASE IRRF nao.

Estrutura do PDF (identica ao v1):
    - 2 paginas por servidor:
        * pagina impar = primeiro semestre  (Jan..Jun)
        * pagina par   = segundo semestre   (Jul..Dez) + coluna "13 Salario"
    - Tabela principal: CÓD | Verba | INSS | IRRF | <colunas-mes>
    - Cada celula de valor: "qtd - valor" (ex: "30.00 - 9.901,91", "V - 5.941,15")
    - Celula vazia / "-" / "0,00" → 0.0

Mapeamento (corrigido):
    vlrRendTrib       -> linha "BASE PREVIDÊNCIA" do mes
    vlrPrevOficial    -> linha cod 8000 (I.N.S.S.) do mes
    vlrCRMen          -> linha cod 9000 (I.R.R.F.) do mes
    vlrRendTrib13     -> coluna 13º Salario, linha "BASE PREVIDÊNCIA"
    vlrPrevOficial13  -> coluna 13º Salario, linha cod 4 (INSS 13º)
    vlrCR13Men        -> coluna 13º Salario, linha cod 9001 (IRRF 13º)

Output: list[RegistroServidor] mensal — uma entrada por (cpf, mes), com 13º
ligado a dezembro quando houver. O sistema persiste 12 linhas por servidor
em `registros_ficha` (uma por mes).
"""
from __future__ import annotations

import logging
import re
from io import BytesIO
from typing import Any

import pdfplumber

from app.services.parsers.base import BaseParser, RegistroServidor


logger = logging.getLogger(__name__)


MESES_PT: dict[str, int] = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "março": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}

_REGEX_CPF = re.compile(r"CPF:?\s*(\d{3})\.(\d{3})\.(\d{3})-(\d{2})")
_REGEX_ANO = re.compile(r"ANO\s+DE\s+(\d{4})", re.IGNORECASE)
_REGEX_13 = re.compile(r"13\s*[ºo°]?\s*sal[aá]rio", re.IGNORECASE)


class ParserBethaV2(BaseParser):
    nome = "betha_v2"

    def identificar(self, texto_pdf: str, metadados: dict[str, Any]) -> bool:
        """Reconhece o relatorio ARFicha_Financeira anual (Betha)."""
        texto = (texto_pdf or "").upper()
        return (
            "ARFICHA_FINANCEIRA" in texto.upper()
            and "FICHA FINANCEIRA ANUAL" in texto
            and "PRIMEIRO SEMESTRE" in texto
        )

    def extrair(self, pdf_bytes: bytes) -> list[RegistroServidor]:
        registros: list[RegistroServidor] = []
        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            paginas = list(pdf.pages)
            i = 0
            while i < len(paginas):
                pag1 = paginas[i]
                pag2 = paginas[i + 1] if i + 1 < len(paginas) else None
                try:
                    registros.extend(self._processar_servidor(pag1, pag2))
                except Exception as exc:
                    logger.warning(
                        "Falha extraindo servidor nas paginas %d-%d: %s",
                        i + 1, i + 2, exc,
                    )
                i += 2
        return registros

    def _processar_servidor(self, pagina1, pagina2) -> list[RegistroServidor]:
        texto1 = pagina1.extract_text() or ""
        cpf = _extrair_cpf(texto1)
        ano = _extrair_ano(texto1)
        if not cpf or not ano:
            raise ValueError("CPF ou ano nao encontrados no cabecalho")

        sem1 = _extrair_semestre(
            pagina1, meses_esperados=list(range(1, 7)), inclui_13=False
        )

        sem2_meses: dict[int, dict[str, float]] = {}
        decimo: dict[str, float] | None = None
        if pagina2 is not None:
            texto2 = pagina2.extract_text() or ""
            cpf2 = _extrair_cpf(texto2)
            if cpf2 and cpf2 != cpf:
                raise ValueError(
                    f"CPF diverge entre paginas consecutivas: {cpf} vs {cpf2}"
                )
            sem2 = _extrair_semestre(
                pagina2, meses_esperados=list(range(7, 13)), inclui_13=True
            )
            sem2_meses = sem2["meses"]
            decimo = sem2["decimo_terceiro"]

        registros: list[RegistroServidor] = []
        meses_total = {**sem1["meses"], **sem2_meses}
        for mes in sorted(meses_total.keys()):
            valores = meses_total[mes]
            competencia = f"{ano}-{mes:02d}"
            mensal = {
                "vlrRendTrib": valores["vlrRendTrib"],
                "vlrPrevOficial": valores["vlrPrevOficial"],
                "vlrCRMen": valores["vlrCRMen"],
            }
            reg: RegistroServidor = {
                "cpf": cpf,
                "competencia": competencia,
                "fonte": "ficha",
                "parser": self.nome,
                "mensal": mensal,
                "decimo_terceiro": None,
            }
            # 13o fica anexado a dezembro
            if mes == 12 and decimo and decimo.get("vlrRendTrib13", 0) > 0:
                reg["decimo_terceiro"] = decimo
            registros.append(reg)
        return registros


# ---------------------------------------------------------------------------
# Helpers


def _extrair_cpf(texto: str) -> str | None:
    m = _REGEX_CPF.search(texto)
    if not m:
        return None
    return "".join(m.groups())


def _extrair_ano(texto: str) -> str | None:
    m = _REGEX_ANO.search(texto)
    return m.group(1) if m else None


def _extrair_semestre(
    pagina, meses_esperados: list[int], inclui_13: bool
) -> dict[str, Any]:
    tabela = _localizar_tabela_principal(pagina)
    if tabela is None:
        raise ValueError("tabela principal nao encontrada")

    colunas_mes, coluna_13 = _mapear_colunas(tabela, meses_esperados)

    meses: dict[int, dict[str, float]] = {
        m: {"vlrRendTrib": 0.0, "vlrPrevOficial": 0.0, "vlrCRMen": 0.0}
        for m in meses_esperados
    }
    decimo_terceiro = {
        "vlrRendTrib13": 0.0,
        "vlrPrevOficial13": 0.0,
        "vlrCR13Men": 0.0,
    }

    for linha in tabela:
        rotulo, sub_linha_idx = _identificar_rotulo(linha)
        if rotulo is None:
            continue

        if rotulo == "COD_8000":
            _aplicar_valores(linha, colunas_mes, meses, "vlrPrevOficial")
        elif rotulo == "COD_9000":
            _aplicar_valores(linha, colunas_mes, meses, "vlrCRMen")
        elif rotulo == "BASE_PREVIDENCIA":
            # Mapeamento corrigido: vlrRendTrib vem de BASE PREVIDENCIA
            # (no XML do eSocial corresponde ao rendimento bruto tributavel).
            # A celula vem multilinha: "9.901,91\n8.191,93\n0,00" — pegamos
            # a sub-linha correspondente ao rotulo PREVIDENCIA (indice 0).
            _aplicar_valores(
                linha, colunas_mes, meses, "vlrRendTrib",
                sub_linha=sub_linha_idx,
            )
            if inclui_13 and coluna_13 is not None:
                decimo_terceiro["vlrRendTrib13"] = _parse_valor(
                    linha[coluna_13], sub_linha=sub_linha_idx
                )
        elif rotulo == "COD_4" and inclui_13 and coluna_13 is not None:
            decimo_terceiro["vlrPrevOficial13"] = _parse_valor(linha[coluna_13])
        elif rotulo == "COD_9001" and inclui_13 and coluna_13 is not None:
            decimo_terceiro["vlrCR13Men"] = _parse_valor(linha[coluna_13])

    return {
        "meses": meses,
        "decimo_terceiro": decimo_terceiro if inclui_13 else None,
    }


def _localizar_tabela_principal(pagina) -> list[list[str | None]] | None:
    """Maior tabela que contenha pelo menos um nome de mes no header."""
    tabelas = pagina.extract_tables() or []
    candidatas: list[list[list[str | None]]] = []
    for tabela in tabelas:
        if _tem_nome_mes(tabela):
            candidatas.append(tabela)
    if not candidatas:
        return None
    return max(candidatas, key=lambda t: len(t))


def _tem_nome_mes(tabela: list[list[str | None]]) -> bool:
    for linha in tabela:
        for celula in linha:
            if celula and _normalizar(celula) in MESES_PT:
                return True
    return False


def _mapear_colunas(
    tabela: list[list[str | None]], meses_esperados: list[int]
) -> tuple[list[int], int | None]:
    """Mapeia cada mes esperado para um indice de coluna varrendo o cabecalho.

    Retorna (lista_indices_na_ordem_dos_meses, indice_coluna_13_ou_None).
    """
    mes_para_coluna: dict[int, int] = {}
    coluna_13: int | None = None

    for linha in tabela:
        for col_idx, celula in enumerate(linha):
            if not celula:
                continue
            texto = _normalizar(celula)
            if texto in MESES_PT:
                mes = MESES_PT[texto]
                mes_para_coluna.setdefault(mes, col_idx)
            if coluna_13 is None and _REGEX_13.search(celula):
                coluna_13 = col_idx
        if all(m in mes_para_coluna for m in meses_esperados):
            break

    faltando = [m for m in meses_esperados if m not in mes_para_coluna]
    if faltando:
        raise ValueError(f"meses ausentes no cabecalho: {faltando}")
    return [mes_para_coluna[m] for m in meses_esperados], coluna_13


def _identificar_rotulo(linha: list[str | None]) -> tuple[str | None, int]:
    """Identifica linhas relevantes da tabela e devolve (rotulo, sub_linha).

    `sub_linha` e o indice 0-based da sub-linha dentro da primeira celula —
    relevante quando a celula vem multilinha (ex: a linha de bases agrupa
    "BASE PREVIDÊNCIA\\nBASE IRRF\\nBASE FGTS" numa unica celula com 3 sub-linhas).

    Linhas de codigo (8000, 9000, 4, 9001) -> identificacao pela primeira
    celula numerica.

    BASE PREVIDENCIA -> identificacao por busca em cada sub-linha da primeira
    celula. Procurada explicitamente porque BASE IRRF aparece logo em seguida
    e nao queremos confundir.
    """
    primeira = (linha[0] or "").strip()
    if primeira.isdigit():
        cod = primeira
        if cod in {"8000", "9000", "9001", "4"}:
            return f"COD_{cod}", 0
        return None, 0
    primeira_upper = primeira.upper()
    sub_linhas = primeira_upper.split("\n")
    for idx, sub in enumerate(sub_linhas):
        if re.search(r"\bBASE\s+PREVID[EÊ]NCIA\b", sub):
            return "BASE_PREVIDENCIA", idx
    return None, 0


def _aplicar_valores(
    linha: list[str | None],
    colunas_mes: list[int],
    meses: dict[int, dict[str, float]],
    campo: str,
    sub_linha: int = 0,
) -> None:
    meses_ordenados = sorted(meses.keys())
    for mes, col_idx in zip(meses_ordenados, colunas_mes):
        if col_idx < len(linha):
            meses[mes][campo] = _parse_valor(linha[col_idx], sub_linha=sub_linha)


def _normalizar(s: str) -> str:
    return s.strip().lower()


def _parse_valor(celula: str | None, sub_linha: int = 0) -> float:
    """Converte celula do formato Betha em float.

    Quando a celula vem multilinha (ex: "9.901,91\\n8.191,93\\n0,00"),
    `sub_linha` aponta qual linha extrair (0 = primeira). Se a celula nao
    for multilinha, sub_linha e ignorado.

    Casos por sub-linha:
        ""                  -> 0.0
        "0,00"              -> 0.0
        "30.00 - 9.901,91"  -> 9901.91
        "V - 5.941,15"      -> 5941.15
        "9.901,91"          -> 9901.91
    """
    if celula is None:
        return 0.0
    s_total = str(celula).strip()
    if not s_total or s_total == "-":
        return 0.0
    sub_linhas = s_total.split("\n")
    if sub_linha >= len(sub_linhas):
        return 0.0
    s = sub_linhas[sub_linha].strip()
    if not s or s == "-":
        return 0.0
    partes = re.split(r"\s+[-–—]\s+", s)
    if len(partes) >= 2:
        s = partes[-1]
    s = s.strip()
    if not s:
        return 0.0
    s = s.replace(".", "").replace(",", ".")
    s = re.sub(r"[^\d\.\-]", "", s)
    if not s or s in {"-", ".", "-."}:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0

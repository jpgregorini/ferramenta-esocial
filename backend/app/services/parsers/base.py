"""Classe abstrata para parsers de ficha financeira.

Um parser recebe os bytes de um PDF e devolve uma lista de RegistroServidor
(um por servidor/competencia). O formato do RegistroServidor segue a secao 6
do SPEC.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, TypedDict


class RegistroServidor(TypedDict, total=False):
    """Dict canonico que representa os dados de um servidor/competencia.

    Dependentes e dedDependentes nao sao preenchidos pelo parser (vem do banco).
    """

    cpf: str
    competencia: str        # YYYY-MM
    fonte: str              # "ficha"
    parser: str             # "betha_v1", "ia_fallback"
    mensal: dict[str, float]
    decimo_terceiro: dict[str, float] | None


class BaseParser(ABC):
    """Classe base. Cada parser estrutural implementa identificar() e extrair()."""

    nome: str = ""

    @abstractmethod
    def identificar(self, texto_pdf: str, metadados: dict[str, Any]) -> bool:
        """Retorna True se este parser reconhece o layout do PDF."""

    @abstractmethod
    def extrair(self, pdf_bytes: bytes) -> list[RegistroServidor]:
        """Extrai a lista de RegistroServidor a partir do PDF."""

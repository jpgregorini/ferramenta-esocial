"""Utilitarios de normalizacao e validacao de CPF."""
from __future__ import annotations

import re


def normalizar_cpf(bruto: str | None) -> str | None:
    """Remove pontos, hifens e espacos. Retorna None se 11 digitos nao for o resultado."""
    if not bruto:
        return None
    apenas_digitos = re.sub(r"\D", "", bruto)
    if len(apenas_digitos) != 11:
        return None
    return apenas_digitos


def cpf_valido(cpf: str | None) -> bool:
    """Valida CPF com os dois digitos verificadores (algoritmo oficial)."""
    cpf = normalizar_cpf(cpf)
    if cpf is None:
        return False
    if cpf == cpf[0] * 11:  # todos iguais
        return False
    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        resto = (soma * 10) % 11
        if resto == 10:
            resto = 0
        if resto != int(cpf[tamanho]):
            return False
    return True

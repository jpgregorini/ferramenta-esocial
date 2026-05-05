"""Criptografia Fernet e validacao de certificado digital A1 (.pfx).

Regras criticas (CLAUDE.md):
- Certificado A1 criptografado com Fernet antes de entrar no banco.
- Chave Fernet apenas em variavel de ambiente — nunca no codigo ou banco.
- Nao logar certificados, senhas ou chaves Fernet. Nem em DEBUG.
"""
from __future__ import annotations

from datetime import date
from typing import TypedDict

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from app.config import configuracoes


class InfoCertificado(TypedDict):
    nome_prefeitura: str
    cnpj_prefeitura: str
    valido_ate: date


def _fernet() -> Fernet:
    chave = configuracoes.fernet_key
    if not chave:
        raise RuntimeError(
            "FERNET_KEY nao configurada. Gere com: "
            "python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
        )
    return Fernet(chave.encode() if isinstance(chave, str) else chave)


def criptografar_bytes(dados: bytes) -> bytes:
    return _fernet().encrypt(dados)


def descriptografar_bytes(token: bytes) -> bytes:
    try:
        return _fernet().decrypt(token)
    except InvalidToken as exc:
        raise RuntimeError("Falha ao descriptografar. FERNET_KEY incorreta?") from exc


def criptografar_str(texto: str) -> str:
    return _fernet().encrypt(texto.encode("utf-8")).decode("ascii")


def descriptografar_str(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Falha ao descriptografar. FERNET_KEY incorreta?") from exc


def validar_pfx(pfx_bytes: bytes, senha: str) -> InfoCertificado:
    """Abre o PFX, valida a senha e extrai nome_prefeitura, cnpj_prefeitura, valido_ate.

    Formato ICP-Brasil: o CommonName do certificado vem como 'NOME:CNPJ'.
    """
    try:
        _, cert, _ = pkcs12.load_key_and_certificates(pfx_bytes, senha.encode("utf-8"))
    except Exception as exc:
        raise ValueError("Falha ao ler o certificado: senha invalida ou arquivo corrompido") from exc

    if cert is None:
        raise ValueError("Arquivo PFX nao contem certificado publico")

    try:
        cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    except IndexError as exc:
        raise ValueError("Certificado sem CommonName (CN) — formato inesperado") from exc

    nome_raw, sep, cnpj_raw = cn.rpartition(":")
    if not sep:
        nome_raw, cnpj_raw = cn, ""

    cnpj = "".join(c for c in cnpj_raw if c.isdigit())
    if len(cnpj) != 14:
        raise ValueError(
            f"CNPJ do certificado invalido (esperado 14 digitos, obtido {len(cnpj)})"
        )

    return {
        "nome_prefeitura": nome_raw.strip() or "Prefeitura",
        "cnpj_prefeitura": cnpj,
        "valido_ate": cert.not_valid_after_utc.date(),
    }

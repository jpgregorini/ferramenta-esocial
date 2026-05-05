"""Hash de senha (bcrypt) e geracao/validacao de JWT."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.config import configuracoes


_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_senha(senha: str) -> str:
    return _pwd_context.hash(senha)


def verificar_senha(senha: str, senha_hash: str) -> bool:
    return _pwd_context.verify(senha, senha_hash)


def gerar_token(dados: dict[str, Any], expiracao_minutos: int | None = None) -> str:
    payload = dados.copy()
    minutos = expiracao_minutos or configuracoes.jwt_expiracao_minutos
    payload["exp"] = datetime.now(timezone.utc) + timedelta(minutes=minutos)
    return jwt.encode(payload, configuracoes.secret_key, algorithm=configuracoes.jwt_algoritmo)


def decodificar_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, configuracoes.secret_key, algorithms=[configuracoes.jwt_algoritmo])
    except JWTError:
        return None

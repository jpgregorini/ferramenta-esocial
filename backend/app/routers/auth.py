"""Rotas de autenticacao: login, logout, me."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.auth import gerar_token, verificar_senha
from app.deps import get_db, get_usuario_atual
from app.models import Usuario
from app.schemas import LoginRequest, TokenResponse, UsuarioOut


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(dados: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    usuario = (
        db.query(Usuario)
        .filter(Usuario.email == dados.email.lower(), Usuario.ativo.is_(True))
        .first()
    )
    if not usuario or not verificar_senha(dados.senha, usuario.senha_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou senha invalidos",
        )

    token = gerar_token({
        "sub": str(usuario.id),
        "tenant_id": str(usuario.tenant_id),
        "superadmin": usuario.superadmin,
    })
    return TokenResponse(access_token=token)


@router.post("/logout")
def logout() -> Response:
    # JWT stateless — o cliente apenas descarta o token.
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UsuarioOut)
def me(usuario: Usuario = Depends(get_usuario_atual)) -> Usuario:
    return usuario

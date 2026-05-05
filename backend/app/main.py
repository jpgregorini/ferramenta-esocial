"""FastAPI — ponto de entrada da aplicacao."""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import admin as admin_router
from app.routers import auth as auth_router
from app.routers import configuracoes as configuracoes_router
from app.routers import execucoes as execucoes_router
from app.routers import prefeituras as prefeituras_router
from app.routers import relatorios as relatorios_router
from app.routers import servidores as servidores_router
from app.routers import uploads as uploads_router


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


app = FastAPI(
    title="Conferencia eSocial vs Ficha Financeira",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://ferramentaesocial.com.br", "http://localhost:5173", "http://localhost:80"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/saude", tags=["saude"])
def saude() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(admin_router.router)
app.include_router(auth_router.router)
app.include_router(configuracoes_router.router)
app.include_router(prefeituras_router.router)
app.include_router(servidores_router.router)
app.include_router(uploads_router.router)
app.include_router(execucoes_router.router)
app.include_router(relatorios_router.router)

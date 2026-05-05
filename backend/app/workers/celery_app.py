"""Configuracao do Celery.

Broker e backend = Redis (ver docker-compose). Tasks ficam em
`app.workers.tasks`. A fila padrao e `conferencia`.
"""
from __future__ import annotations

from celery import Celery

from app.config import configuracoes


celery_app = Celery(
    "conferencia_esocial",
    broker=configuracoes.redis_url,
    backend=configuracoes.redis_url,
    include=["app.workers.tasks"],
)


celery_app.conf.update(
    task_default_queue="conferencia",
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="America/Sao_Paulo",
    enable_utc=True,
    # Resultados ficam no Redis por 24h — suficiente para polling do /progresso.
    result_expires=60 * 60 * 24,
    # Tasks nao sao reiniciadas em ack-loss: preferimos marcar erro_scraping.
    task_acks_late=False,
    worker_prefetch_multiplier=1,
)

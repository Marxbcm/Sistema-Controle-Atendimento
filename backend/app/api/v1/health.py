from __future__ import annotations

from datetime import UTC

from fastapi import APIRouter, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.time import now_utc
from app.db.session import SessionLocal

router = APIRouter(tags=["Saúde e métricas"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "timestamp": now_utc().replace(tzinfo=UTC).isoformat(),
    }


@router.get("/ready")
def ready() -> dict:
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return Response(  # type: ignore[return-value]
            content='{"status":"indisponivel","detail":"Banco de dados indisponível"}',
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            media_type="application/json",
            headers={"Retry-After": "5"},
        )
    return {"status": "pronto", "database": "ok"}


@router.get("/metrics")
def metrics() -> Response:
    settings = get_settings()
    if not settings.metrics_enabled:
        return Response(status_code=status.HTTP_404_NOT_FOUND)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

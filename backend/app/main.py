from __future__ import annotations

import asyncio
import importlib
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.v1.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.context import request_id_ctx
from app.core.errors import BusinessError
from app.core.logging import configure_logging
from app.core.metrics import http_request_duration_seconds, http_requests_total
from app.core.realtime import hub
from app.core.telemetry import setup_telemetry
from app.core.time import now_utc
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.services.seed import seed_database
from app.services.simulation import simulation_manager
from app.workers.scheduler import scheduler_worker

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging("DEBUG" if settings.debug else "INFO")
    hub.set_loop(asyncio.get_running_loop())
    if settings.auto_create_tables:
        importlib.import_module("app.models")

        Base.metadata.create_all(bind=engine)
    if settings.seed_on_start:
        with SessionLocal() as db:
            seed_database(db)
    if settings.enable_scheduler:
        await scheduler_worker.start()
    setup_telemetry(app)
    logger.info("Backend iniciado", extra={"extra_fields": {"environment": settings.environment}})
    try:
        yield
    finally:
        await scheduler_worker.stop()
        await simulation_manager.stop()
        logger.info("Backend encerrado")


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version or __version__,
    description=(
        "API do Sistema de Controle de Atendimento para laboratório de análises clínicas. "
        "Totem, painel, terminal do atendente e gestão."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    contact={"name": "Laboratório de Análises Clínicas"},
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "Content-Disposition"],
)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):  # noqa: ANN001
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    token = request_id_ctx.set(request_id)
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception:
        duration = time.perf_counter() - start
        logger.exception(
            "Erro não tratado",
            extra={
                "extra_fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round(duration * 1000, 2),
                }
            },
        )
        raise
    finally:
        request_id_ctx.reset(token)

    duration = time.perf_counter() - start
    route = request.scope.get("route")
    path_label = getattr(route, "path", None) or "unmatched"
    if settings.metrics_enabled:
        http_requests_total.labels(
            method=request.method, path=path_label, status=str(status_code)
        ).inc()
        http_request_duration_seconds.labels(
            method=request.method, path=path_label
        ).observe(duration)

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if settings.environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    logger.info(
        "Requisição concluída",
        extra={
            "extra_fields": {
                "method": request.method,
                "path": request.url.path,
                "status": status_code,
                "duration_ms": round(duration * 1000, 2),
            }
        },
    )
    return response


@app.exception_handler(BusinessError)
async def business_error_handler(request: Request, exc: BusinessError) -> JSONResponse:
    headers = exc.headers or {}
    if exc.status_code == 401:
        headers.setdefault("WWW-Authenticate", "Bearer")
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "code": exc.code, "details": exc.details},
        headers=headers,
    )


@app.exception_handler(OperationalError)
async def database_unavailable_handler(request: Request, exc: OperationalError) -> JSONResponse:
    logger.error("Banco de dados indisponível: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": "Serviço temporariamente indisponível. Tente novamente em instantes.",
            "code": "banco_indisponivel",
        },
        headers={"Retry-After": "5"},
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    logger.warning("Violação de integridade: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={
            "detail": "Operação em conflito com dados existentes.",
            "code": "conflito_integridade",
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "code": "http_error"},
        headers=exc.headers,
    )


app.include_router(api_router, prefix=settings.api_v1_prefix)
app.include_router(health_router)

dist_path = Path(settings.frontend_dist)
serve_frontend = settings.serve_frontend and (dist_path / "index.html").exists()

if not serve_frontend:

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {
            "app": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "api": settings.api_v1_prefix,
            "timestamp": now_utc().isoformat(),
        }

if serve_frontend:
    assets_dir = dist_path / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> Response:
        if full_path.startswith(
            ("api/", "docs", "redoc", "openapi.json", "health", "ready", "metrics")
        ):
            raise HTTPException(status_code=404, detail="Recurso não encontrado.")
        candidate = (dist_path / full_path).resolve()
        try:
            candidate.relative_to(dist_path.resolve())
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Recurso não encontrado.") from exc
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(dist_path / "index.html")

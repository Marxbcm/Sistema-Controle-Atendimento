from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    auth,
    counters,
    metrics,
    panel,
    queue,
    reports,
    settings,
    simulation,
    tickets,
    users,
    ws,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(tickets.router)
api_router.include_router(panel.router)
api_router.include_router(queue.router)
api_router.include_router(users.router)
api_router.include_router(counters.router)
api_router.include_router(settings.router)
api_router.include_router(reports.router)
api_router.include_router(metrics.router)
api_router.include_router(simulation.router)
api_router.include_router(ws.router)

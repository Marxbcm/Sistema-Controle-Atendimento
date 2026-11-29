from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_gestor
from app.core.errors import ForbiddenError
from app.db.session import get_db
from app.models.user import User
from app.schemas.simulation import (
    SeedDayRequest,
    SeedDayResponse,
    SimulationStartRequest,
    SimulationStatusOut,
)
from app.services import audit_service, settings_service
from app.services.simulation import seed_day, simulation_manager

router = APIRouter(prefix="/simulation", tags=["Simulação (Gestor)"])


def _ensure_enabled(db: Session) -> None:
    if not settings_service.simulation_enabled(db):
        raise ForbiddenError(
            "O modo de simulação está desabilitado. Ative nos parâmetros.",
            code="simulacao_desabilitada",
        )


@router.get("/status", response_model=SimulationStatusOut)
def status(
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> SimulationStatusOut:
    _ensure_enabled(db)
    return simulation_manager.status()


@router.post("/start", response_model=SimulationStatusOut)
async def start(
    payload: SimulationStartRequest,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> SimulationStatusOut:
    _ensure_enabled(db)
    interval = payload.interval_seconds or settings_service.get_int(
        db, "simulation_interval_seconds"
    )
    result = await simulation_manager.start(interval)
    audit_service.record(
        db, "SIMULACAO_INICIADA", user=actor, detalhes={"intervalo": result.interval_seconds}
    )
    db.commit()
    return result


@router.post("/stop", response_model=SimulationStatusOut)
async def stop(
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> SimulationStatusOut:
    result = await simulation_manager.stop()
    audit_service.record(db, "SIMULACAO_PARADA", user=actor)
    db.commit()
    return result


@router.post("/seed-day", response_model=SeedDayResponse)
def seed(
    payload: SeedDayRequest,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> SeedDayResponse:
    result = seed_day(db, payload.data, payload.quantidade)
    audit_service.record(
        db,
        "SIMULACAO_DIA_GERADO",
        user=actor,
        detalhes={"data": result.data.isoformat(), "tickets": result.tickets_criados},
    )
    db.commit()
    return result

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_gestor
from app.core.time import today_local
from app.db.session import get_db
from app.models.user import User
from app.schemas.dashboard import DashboardOut
from app.services import dashboard as dashboard_service

router = APIRouter(prefix="/metrics", tags=["Indicadores (Gestor)"])


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(
    data: date | None = None,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> DashboardOut:
    return dashboard_service.get_dashboard(db, data or today_local())

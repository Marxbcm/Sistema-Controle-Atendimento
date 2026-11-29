from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.panel import PanelResponse
from app.schemas.ticket import PublicStatus
from app.services import tickets as tickets_service

router = APIRouter(tags=["Painel público"])


@router.get("/panel", response_model=PanelResponse)
def panel(db: Session = Depends(get_db)) -> PanelResponse:
    return tickets_service.build_panel(db)


@router.get("/status", response_model=PublicStatus)
def status(db: Session = Depends(get_db)) -> PublicStatus:
    return tickets_service.public_status(db)

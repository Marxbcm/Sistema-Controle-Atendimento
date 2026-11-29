from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_gestor
from app.db.session import get_db
from app.models.setting import Setting
from app.models.user import User
from app.schemas.setting import SettingOut, SettingsUpdate
from app.services import settings_service

router = APIRouter(prefix="/settings", tags=["Parâmetros (Gestor)"])


@router.get("", response_model=list[SettingOut])
def get_settings(
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> list[Setting]:
    settings = settings_service.get_all(db)
    db.commit()
    return settings


@router.put("", response_model=list[SettingOut])
def update_settings(
    payload: SettingsUpdate,
    actor: User = Depends(require_gestor),
    db: Session = Depends(get_db),
) -> list[Setting]:
    return settings_service.update_settings(db, payload.valores, actor=actor)

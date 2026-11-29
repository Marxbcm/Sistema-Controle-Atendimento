from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import APIModel


class SettingOut(APIModel):
    chave: str
    valor: str
    descricao: str | None = None
    atualizado_em: datetime | None = None


class SettingsUpdate(APIModel):
    valores: dict[str, str] = Field(min_length=1)

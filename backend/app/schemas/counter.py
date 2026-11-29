from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import APIModel


class CounterOut(APIModel):
    id: int
    numero: int
    ativo: bool
    criado_em: datetime


class CounterCreate(APIModel):
    numero: int = Field(ge=1, le=999)
    ativo: bool = True


class CounterUpdate(APIModel):
    numero: int | None = Field(default=None, ge=1, le=999)
    ativo: bool | None = None


class CounterSelection(APIModel):
    counter_id: int = Field(gt=0)

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field

from app.schemas.common import APIModel


class SimulationStartRequest(APIModel):
    interval_seconds: int | None = Field(default=None, ge=5, le=3600)


class SimulationStatusOut(APIModel):
    running: bool
    interval_seconds: int
    tickets_emitidos: int = 0
    atendimentos: int = 0
    nao_compareceram: int = 0
    ultima_acao: str | None = None
    iniciado_em: datetime | None = None


class SeedDayRequest(APIModel):
    data: date | None = None
    quantidade: int = Field(default=60, ge=1, le=500)


class SeedDayResponse(APIModel):
    data: date
    tickets_criados: int
    atendidos: int
    nao_compareceram: int
    aguardando: int
    mensagem: str

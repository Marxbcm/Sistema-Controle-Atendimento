from __future__ import annotations

from datetime import datetime

from app.models.enums import TicketType
from app.schemas.common import APIModel
from app.schemas.ticket import TicketOut


class QueueStatusOut(APIModel):
    counter_id: int
    current_ticket: TicketOut | None = None
    fila: dict[TicketType, int]
    expediente_aberto: bool
    server_time: datetime
    recall_interval_seconds: int
    expediente_inicio: str
    expediente_fim: str

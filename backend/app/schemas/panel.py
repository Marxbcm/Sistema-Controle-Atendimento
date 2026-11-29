from __future__ import annotations

from datetime import datetime

from app.models.enums import TicketState, TicketType
from app.schemas.common import APIModel


class PanelItem(APIModel):
    id: int
    numero: str
    tipo: TicketType
    estado: TicketState
    counter_numero: int | None = None
    chamada_em: datetime | None = None
    chamada2_em: datetime | None = None
    recall: bool = False
    atendente_nome: str | None = None


class PanelResponse(APIModel):
    items: list[PanelItem]
    expediente_aberto: bool
    server_time: datetime
    atualizado_em: datetime


class CallEvent(APIModel):
    numero: str
    tipo: TicketType
    counter_numero: int | None = None
    recall: bool = False

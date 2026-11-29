from __future__ import annotations

from datetime import date, datetime

from pydantic import Field

from app.models.enums import TicketState, TicketType
from app.schemas.common import APIModel


class TicketCreate(APIModel):
    tipo: TicketType


class ContingencyCreate(APIModel):
    numero: str = Field(pattern=r"^C-\d{6}-[A-Z0-9]{3,8}$")
    tipo: TicketType
    emitida_em: datetime | None = None


class TicketOut(APIModel):
    id: int
    numero: str
    tipo: TicketType
    sequencia: int
    data: date
    estado: TicketState
    emitida_em: datetime
    chamada_em: datetime | None = None
    chamada2_em: datetime | None = None
    inicio_em: datetime | None = None
    fim_em: datetime | None = None
    descartada_em: datetime | None = None
    counter_id: int | None = None
    user_id: int | None = None
    counter_numero: int | None = None
    atendente_nome: str | None = None
    recall: bool = False


class TicketIssuedOut(TicketOut):
    pessoas_a_frente: int = 0
    mensagem: str = ""


class PublicStatus(APIModel):
    expediente_aberto: bool
    server_time: datetime
    timezone: str
    expediente_inicio: str
    expediente_fim: str

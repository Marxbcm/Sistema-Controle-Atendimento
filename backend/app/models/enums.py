from __future__ import annotations

from enum import Enum
from typing import Any, TypeVar

from sqlalchemy import Enum as SAEnum

E = TypeVar("E", bound=Enum)


class UserRole(str, Enum):
    ATENDENTE = "ATENDENTE"
    GESTOR = "GESTOR"


class TicketType(str, Enum):
    SP = "SP"
    SG = "SG"
    SE = "SE"


class TicketState(str, Enum):
    EMITIDA = "EMITIDA"
    AGUARDANDO = "AGUARDANDO"
    CHAMADA = "CHAMADA"
    CHAMADA_NOVAMENTE = "CHAMADA_NOVAMENTE"
    EM_ATENDIMENTO = "EM_ATENDIMENTO"
    ATENDIDA = "ATENDIDA"
    NAO_COMPARECEU = "NAO_COMPARECEU"


ACTIVE_STATES = (
    TicketState.CHAMADA,
    TicketState.CHAMADA_NOVAMENTE,
    TicketState.EM_ATENDIMENTO,
)

PANEL_STATES = (
    TicketState.CHAMADA,
    TicketState.CHAMADA_NOVAMENTE,
    TicketState.EM_ATENDIMENTO,
    TicketState.ATENDIDA,
)

TICKET_TYPE_LABELS = {
    TicketType.SP: "Prioritária",
    TicketType.SG: "Geral",
    TicketType.SE: "Retirada de exames",
}

TICKET_STATE_LABELS = {
    TicketState.EMITIDA: "Emitida",
    TicketState.AGUARDANDO: "Aguardando",
    TicketState.CHAMADA: "Chamada",
    TicketState.CHAMADA_NOVAMENTE: "Última chamada",
    TicketState.EM_ATENDIMENTO: "Em atendimento",
    TicketState.ATENDIDA: "Atendida",
    TicketState.NAO_COMPARECEU: "Não compareceu",
}


def enum_type(enum_cls: type[E], name: str, length: int = 20) -> SAEnum:
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        length=length,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


def enum_value(value: Any) -> str:
    return value.value if isinstance(value, Enum) else str(value)

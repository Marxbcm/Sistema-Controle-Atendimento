from __future__ import annotations

import random
from collections.abc import Iterable
from datetime import date

from app.models.enums import TicketState, TicketType

TYPE_ORDER = (TicketType.SP, TicketType.SE, TicketType.SG)

EXPECTED_TM_MINUTES = {
    TicketType.SP: 15.0,
    TicketType.SG: 5.0,
    TicketType.SE: 1.2,
}

TRANSITIONS: dict[str, dict[TicketState, TicketState]] = {
    "CHAMAR": {TicketState.AGUARDANDO: TicketState.CHAMADA},
    "CHAMAR_NOVAMENTE": {TicketState.CHAMADA: TicketState.CHAMADA_NOVAMENTE},
    "INICIAR": {
        TicketState.CHAMADA: TicketState.EM_ATENDIMENTO,
        TicketState.CHAMADA_NOVAMENTE: TicketState.EM_ATENDIMENTO,
    },
    "ENCERRAR": {TicketState.EM_ATENDIMENTO: TicketState.ATENDIDA},
    "NAO_COMPARECEU": {TicketState.CHAMADA_NOVAMENTE: TicketState.NAO_COMPARECEU},
}


def preferred_type_order(
    last_priority: TicketType | str | None,
    available: Iterable[TicketType],
) -> list[TicketType]:
    """Aplica RN-05/06/D-01: SP alterna com (SE, senão SG); SE precede SG."""
    available_set = set(available)
    if last_priority == TicketType.SP:
        order = (TicketType.SE, TicketType.SG, TicketType.SP)
    else:
        order = (TicketType.SP, TicketType.SE, TicketType.SG)
    return [ticket_type for ticket_type in order if ticket_type in available_set]


def transition_target(action: str, current: TicketState) -> TicketState | None:
    return TRANSITIONS.get(action, {}).get(current)


def ticket_number(day: date, tipo: TicketType | str, sequence: int) -> str:
    tipo_value = tipo.value if isinstance(tipo, TicketType) else str(tipo)
    return f"{day:%y%m%d}-{tipo_value}{sequence:03d}"


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    index = (len(ordered) - 1) * p
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = index - lower
    result = ordered[lower] + (ordered[upper] - ordered[lower]) * fraction
    return round(result, 2)


def average(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def simulated_tm_minutes(ticket_type: TicketType, rng: random.Random | None = None) -> float:
    rng = rng or random.Random()
    if ticket_type == TicketType.SP:
        return float(rng.uniform(10, 20))
    if ticket_type == TicketType.SG:
        return float(rng.uniform(2, 8))
    return 1.0 if rng.random() >= 0.05 else 5.0


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))

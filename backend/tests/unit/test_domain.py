from __future__ import annotations

from datetime import date

from app.models.enums import TicketState, TicketType
from app.services.domain import (
    average,
    percentile,
    preferred_type_order,
    ticket_number,
    transition_target,
)


def test_rotation_starts_with_sp() -> None:
    assert preferred_type_order(None, [TicketType.SP, TicketType.SG, TicketType.SE]) == [
        TicketType.SP,
        TicketType.SE,
        TicketType.SG,
    ]


def test_rotation_after_sp_prefers_se_then_sg() -> None:
    assert preferred_type_order(
        TicketType.SP, [TicketType.SP, TicketType.SG, TicketType.SE]
    ) == [TicketType.SE, TicketType.SG, TicketType.SP]


def test_rotation_after_sp_without_se_prefers_sg() -> None:
    assert preferred_type_order(TicketType.SP, [TicketType.SP, TicketType.SG]) == [
        TicketType.SG,
        TicketType.SP,
    ]


def test_rotation_after_other_returns_to_sp() -> None:
    assert preferred_type_order(TicketType.SE, [TicketType.SP, TicketType.SG]) == [
        TicketType.SP,
        TicketType.SG,
    ]


def test_rotation_ignores_unavailable_types() -> None:
    assert preferred_type_order(TicketType.SP, [TicketType.SG]) == [TicketType.SG]
    assert preferred_type_order(None, []) == []


def test_ticket_number_format() -> None:
    assert ticket_number(date(2026, 11, 28), TicketType.SP, 7) == "261128-SP007"
    assert ticket_number(date(2026, 1, 2), "SG", 123) == "260102-SG123"


def test_transition_rules() -> None:
    assert transition_target("CHAMAR", TicketState.AGUARDANDO) == TicketState.CHAMADA
    assert (
        transition_target("CHAMAR_NOVAMENTE", TicketState.CHAMADA)
        == TicketState.CHAMADA_NOVAMENTE
    )
    assert transition_target("INICIAR", TicketState.CHAMADA) == TicketState.EM_ATENDIMENTO
    assert (
        transition_target("INICIAR", TicketState.CHAMADA_NOVAMENTE)
        == TicketState.EM_ATENDIMENTO
    )
    assert transition_target("ENCERRAR", TicketState.EM_ATENDIMENTO) == TicketState.ATENDIDA
    assert (
        transition_target("NAO_COMPARECEU", TicketState.CHAMADA_NOVAMENTE)
        == TicketState.NAO_COMPARECEU
    )
    assert transition_target("NAO_COMPARECEU", TicketState.CHAMADA) is None
    assert transition_target("ENCERRAR", TicketState.CHAMADA) is None


def test_percentile_and_average() -> None:
    assert percentile([], 0.5) is None
    assert percentile([10.0], 0.95) == 10.0
    assert percentile([0.0, 10.0], 0.5) == 5.0
    assert percentile([1.0, 2.0, 3.0, 4.0], 0.95) == 3.85
    assert average([]) is None
    assert average([1.0, 2.0, 3.0]) == 2.0

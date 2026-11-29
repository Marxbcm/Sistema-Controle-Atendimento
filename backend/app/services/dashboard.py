from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.core.time import (
    get_tz,
    local_day_utc_bounds,
    now_local,
    to_local,
)
from app.models.enums import TicketState, TicketType
from app.models.ticket import Ticket
from app.repositories import audit as audit_repo
from app.repositories import counters as counters_repo
from app.repositories import tickets as tickets_repo
from app.schemas.dashboard import (
    CounterMetricOut,
    DashboardOut,
    HourMetricOut,
    RotationMetricOut,
    TMMetricOut,
    WaitMetricOut,
)
from app.services import settings_service
from app.services.domain import EXPECTED_TM_MINUTES, average, clamp, percentile
from app.services.reports import _by_type, _summary


def _wait_metrics(tickets: list[Ticket]) -> list[WaitMetricOut]:
    result: list[WaitMetricOut] = []
    for ticket_type in (TicketType.SP, TicketType.SE, TicketType.SG):
        waits = [
            (ticket.chamada_em - ticket.emitida_em).total_seconds() / 60
            for ticket in tickets
            if ticket.tipo == ticket_type
            and ticket.chamada_em is not None
            and ticket.emitida_em is not None
        ]
        result.append(
            WaitMetricOut(
                tipo=ticket_type,
                media_min=average(waits),
                p50_min=percentile(waits, 0.5),
                p95_min=percentile(waits, 0.95),
                amostra=len(waits),
            )
        )
    return result


def _tm_metrics(tickets: list[Ticket]) -> list[TMMetricOut]:
    result: list[TMMetricOut] = []
    for ticket_type in (TicketType.SP, TicketType.SE, TicketType.SG):
        durations = [
            (ticket.fim_em - ticket.inicio_em).total_seconds() / 60
            for ticket in tickets
            if ticket.tipo == ticket_type
            and ticket.estado == TicketState.ATENDIDA
            and ticket.inicio_em is not None
            and ticket.fim_em is not None
        ]
        result.append(
            TMMetricOut(
                tipo=ticket_type,
                media_min=average(durations),
                esperado_min=EXPECTED_TM_MINUTES[ticket_type],
                amostra=len(durations),
            )
        )
    return result


def _hour_metrics(tickets: list[Ticket]) -> list[HourMetricOut]:
    hours = {hour: HourMetricOut(hora=hour) for hour in range(7, 18)}
    for ticket in tickets:
        emitted = to_local(ticket.emitida_em)
        if emitted is not None:
            hour = min(max(emitted.hour, 7), 17)
            hours[hour].emitidas += 1
        if ticket.fim_em is not None and ticket.estado == TicketState.ATENDIDA:
            finished = to_local(ticket.fim_em)
            if finished is not None:
                hour = min(max(finished.hour, 7), 17)
                hours[hour].atendidas += 1
    return list(hours.values())


def _counter_metrics(db: Session, tickets: list[Ticket]) -> list[CounterMetricOut]:
    counters = counters_repo.list_counters(db)
    by_counter: dict[int, list[Ticket]] = {}
    for ticket in tickets:
        if ticket.counter_id is not None:
            by_counter.setdefault(ticket.counter_id, []).append(ticket)
    result: list[CounterMetricOut] = []
    for counter in counters:
        group = by_counter.get(counter.id, [])
        durations = [
            (ticket.fim_em - ticket.inicio_em).total_seconds() / 60
            for ticket in group
            if ticket.estado == TicketState.ATENDIDA
            and ticket.inicio_em is not None
            and ticket.fim_em is not None
        ]
        result.append(
            CounterMetricOut(
                counter_numero=counter.numero,
                atendimentos=sum(1 for ticket in group if ticket.estado == TicketState.ATENDIDA),
                tm_media_min=average(durations),
            )
        )
    return result


def _occupancy(db: Session, day: date, tickets: list[Ticket]) -> float:
    inicio_str, fim_str, _ = settings_service.expediente_config(db)
    start_time = settings_service.validate_value("expediente_inicio", inicio_str)
    end_time = settings_service.validate_value("expediente_fim", fim_str)
    tz = get_tz()
    start = datetime.combine(day, time.fromisoformat(start_time), tzinfo=tz)
    end = datetime.combine(day, time.fromisoformat(end_time), tzinfo=tz)
    if end <= start:
        end = end + timedelta(days=1)
    now = now_local()
    if day > now.date():
        return 0.0
    if day == now.date() and now < end:
        end = now
    if end <= start:
        return 0.0
    available_minutes = (end - start).total_seconds() / 60
    active_counters = len(counters_repo.list_counters(db, only_active=True)) or 1
    capacity = available_minutes * active_counters
    if capacity <= 0:
        return 0.0
    used = sum(
        (ticket.fim_em - ticket.inicio_em).total_seconds() / 60
        for ticket in tickets
        if ticket.inicio_em is not None and ticket.fim_em is not None
    )
    return round(clamp(used / capacity * 100, 0, 100), 2)


def _rotation(tickets: list[Ticket]) -> RotationMetricOut:
    calls = sorted(
        [ticket for ticket in tickets if ticket.chamada_em is not None],
        key=lambda ticket: (ticket.chamada_em, ticket.id),
    )
    if len(calls) <= 1:
        return RotationMetricOut(chamadas=len(calls), aderentes=len(calls), percentual=100.0)

    adherent = 1
    total = 1
    previous_type: TicketType | None = calls[0].tipo
    for index in range(1, len(calls)):
        current = calls[index]
        current_call = current.chamada_em
        if current_call is None:
            continue
        total += 1
        other_waiting = False
        for other in tickets:
            if other.tipo == current.tipo:
                continue
            if other.emitida_em > current_call:
                continue
            if other.chamada_em is not None and other.chamada_em <= current_call:
                continue
            if other.descartada_em is not None and other.descartada_em <= current_call:
                continue
            other_waiting = True
            break
        if previous_type != current.tipo or not other_waiting:
            adherent += 1
        previous_type = current.tipo
    return RotationMetricOut(
        chamadas=total,
        aderentes=adherent,
        percentual=round(adherent / total * 100, 2) if total else 100.0,
    )


def get_dashboard(db: Session, day: date) -> DashboardOut:
    tickets = tickets_repo.list_for_day(db, day)
    start_utc, end_utc = local_day_utc_bounds(day)
    contingencia = audit_repo.count_action_between(db, "SENHA_CONTINGENCIA", start_utc, end_utc)
    summary = _summary(tickets, contingencia)

    waiting = {ticket_type: 0 for ticket_type in TicketType}
    for ticket in tickets:
        if ticket.estado == TicketState.AGUARDANDO and ticket.descartada_em is None:
            waiting[ticket.tipo] += 1

    sp_calls = [
        ticket
        for ticket in tickets
        if ticket.tipo == TicketType.SP and ticket.chamada_em is not None
    ]
    sla_minutes = settings_service.get_int(db, "sla_sp_minutes")
    if sp_calls:
        within_sla = 0
        for ticket in sp_calls:
            called_at = ticket.chamada_em
            if called_at is None:
                continue
            if (called_at - ticket.emitida_em).total_seconds() / 60 <= sla_minutes:
                within_sla += 1
        sla = round(within_sla / len(sp_calls) * 100, 2)
    else:
        sla = 100.0

    emitted = summary.emitidas
    no_show_rate = round(summary.nao_compareceu / emitted * 100, 2) if emitted else 0.0

    return DashboardOut(
        data=day,
        resumo=summary,
        por_tipo=_by_type(tickets),
        espera_por_tipo=_wait_metrics(tickets),
        tm_por_tipo=_tm_metrics(tickets),
        por_hora=_hour_metrics(tickets),
        por_guiche=_counter_metrics(db, tickets),
        fila_restante=waiting,
        taxa_nao_comparecimento=no_show_rate,
        ocupacao_guiche=_occupancy(db, day, tickets),
        sla_sp=sla,
        aderencia_rotacao=_rotation(tickets),
    )

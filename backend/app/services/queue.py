from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.metrics import (
    tickets_attended_total,
    tickets_called_total,
    tickets_no_show_total,
)
from app.core.time import now_utc, today_local
from app.models.enums import TicketState, TicketType
from app.models.idempotency import IdempotencyRecord
from app.models.ticket import Ticket
from app.models.user import User
from app.repositories import counters as counters_repo
from app.repositories import tickets as tickets_repo
from app.services import audit_service, notifications, settings_service
from app.services.day_state import (
    get_or_create_queue_state,
    lock_query,
)
from app.services.domain import preferred_type_order, transition_target
from app.services.tickets import (
    active_ticket_or_conflict,
    ensure_counter,
    refresh_queue_metrics,
)

IDEMPOTENCY_ENDPOINT = "call-next"


def _find_idempotent_ticket(
    db: Session, key: str | None
) -> Ticket | None:
    if not key:
        return None
    record = db.get(IdempotencyRecord, key)
    if record is None:
        return None
    if record.endpoint != IDEMPOTENCY_ENDPOINT:
        raise ConflictError(
            "Idempotency-Key já utilizada em outra operação.",
            code="idempotency_key_reutilizada",
        )
    if record.ticket_id is None:
        return None
    return db.get(Ticket, record.ticket_id)


def call_event(ticket: Ticket, *, recall: bool) -> dict:
    return {
        "numero": ticket.numero,
        "tipo": ticket.tipo.value,
        "counter_numero": ticket.counter_numero,
        "recall": recall,
    }


def call_next(
    db: Session,
    *,
    user: User,
    counter_id: int,
    idempotency_key: str | None = None,
    ignore_expediente: bool = False,
) -> Ticket | None:
    existing = _find_idempotent_ticket(db, idempotency_key)
    if existing is not None:
        return existing

    _, _, aberto = settings_service.expediente_config(db)
    if not aberto and not ignore_expediente:
        raise ForbiddenError(
            "Fora do horário de expediente não é possível chamar senhas.",
            code="fora_expediente",
        )

    try:
        counter = ensure_counter(db, counter_id, lock=True)
        active_ticket_or_conflict(db, counter_id)

        day = today_local()
        state = get_or_create_queue_state(db, day, for_update=True)

        existing = _find_idempotent_ticket(db, idempotency_key)
        if existing is not None:
            db.commit()
            return existing

        counts = tickets_repo.waiting_counts(db, day)
        available = [ticket_type for ticket_type, total in counts.items() if total > 0]
        order = preferred_type_order(state.ultima_prioridade_chamada, available)

        ticket: Ticket | None = None
        for ticket_type in order:
            query = (
                select(Ticket)
                .where(
                    Ticket.data == day,
                    Ticket.tipo == ticket_type,
                    Ticket.estado == TicketState.AGUARDANDO,
                    Ticket.descartada_em.is_(None),
                )
                .order_by(Ticket.sequencia)
                .limit(1)
            )
            query = lock_query(query, db, skip_locked=True)
            ticket = db.scalar(query)
            if ticket is not None:
                break

        if ticket is None:
            db.commit()
            return None

        ticket.estado = TicketState.CHAMADA
        ticket.chamada_em = now_utc()
        ticket.counter = counter
        ticket.user = user
        state.ultima_prioridade_chamada = ticket.tipo.value

        audit_service.record(
            db,
            "CHAMADA",
            ticket=ticket,
            user=user,
            counter=counter,
            estado_anterior=TicketState.AGUARDANDO.value,
            estado_novo=TicketState.CHAMADA.value,
            detalhes={"senha": ticket.numero, "guiche": counter.numero},
        )

        if idempotency_key:
            db.add(
                IdempotencyRecord(
                    key=idempotency_key,
                    endpoint=IDEMPOTENCY_ENDPOINT,
                    ticket_id=ticket.id,
                    response_json=json.dumps({"ticket_id": ticket.id}),
                )
            )

        db.commit()
    except Exception:
        db.rollback()
        raise

    tickets_called_total.inc()
    refresh_queue_metrics(db)
    notifications.notify_panel(call_event(ticket, recall=False))
    return ticket


def _get_ticket_for_action(db: Session, ticket_id: int, counter_id: int) -> Ticket:
    ticket = tickets_repo.get_by_id(db, ticket_id, for_update=True)
    if ticket is None:
        raise NotFoundError("Senha não encontrada.")
    if ticket.counter_id != counter_id:
        raise ConflictError(
            "Esta senha pertence a outro guichê.",
            code="senha_de_outro_guiche",
        )
    return ticket


def recall(
    db: Session,
    *,
    ticket_id: int,
    user: User,
    counter_id: int,
    ignore_expediente: bool = False,
) -> Ticket:
    _, _, aberto = settings_service.expediente_config(db)
    if not aberto and not ignore_expediente:
        raise ForbiddenError(
            "Fora do horário de expediente não é possível chamar novamente.",
            code="fora_expediente",
        )
    try:
        ticket = _get_ticket_for_action(db, ticket_id, counter_id)
        target = transition_target("CHAMAR_NOVAMENTE", ticket.estado)
        if target is None:
            if ticket.estado == TicketState.CHAMADA_NOVAMENTE:
                raise ConflictError(
                    "Esta senha já foi chamada novamente (máximo de 2 chamadas).",
                    code="limite_chamadas",
                )
            raise ConflictError(
                f"Não é possível chamar novamente uma senha no estado {ticket.estado.value}.",
                code="transicao_invalida",
            )
        previous = ticket.estado
        ticket.estado = target
        ticket.chamada2_em = now_utc()
        audit_service.record(
            db,
            "CHAMADA_NOVAMENTE",
            ticket=ticket,
            user=user,
            counter=counter_id,
            estado_anterior=previous.value,
            estado_novo=target.value,
            detalhes={"senha": ticket.numero},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    notifications.notify_panel(call_event(ticket, recall=True))
    return ticket


def start(
    db: Session,
    *,
    ticket_id: int,
    user: User,
    counter_id: int,
) -> Ticket:
    try:
        ticket = _get_ticket_for_action(db, ticket_id, counter_id)
        target = transition_target("INICIAR", ticket.estado)
        if target is None:
            raise ConflictError(
                f"Não é possível iniciar atendimento no estado {ticket.estado.value}.",
                code="transicao_invalida",
            )
        previous = ticket.estado
        ticket.estado = target
        ticket.inicio_em = now_utc()
        audit_service.record(
            db,
            "INICIO_ATENDIMENTO",
            ticket=ticket,
            user=user,
            counter=counter_id,
            estado_anterior=previous.value,
            estado_novo=target.value,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    notifications.notify_panel()
    return ticket


def finish(
    db: Session,
    *,
    ticket_id: int,
    user: User,
    counter_id: int,
) -> Ticket:
    try:
        ticket = _get_ticket_for_action(db, ticket_id, counter_id)
        target = transition_target("ENCERRAR", ticket.estado)
        if target is None:
            raise ConflictError(
                f"Não é possível encerrar atendimento no estado {ticket.estado.value}.",
                code="transicao_invalida",
            )
        previous = ticket.estado
        ticket.estado = target
        ticket.fim_em = now_utc()
        audit_service.record(
            db,
            "FIM_ATENDIMENTO",
            ticket=ticket,
            user=user,
            counter=counter_id,
            estado_anterior=previous.value,
            estado_novo=target.value,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    tickets_attended_total.labels(tipo=ticket.tipo.value).inc()
    notifications.notify_panel()
    return ticket


def no_show(
    db: Session,
    *,
    ticket_id: int,
    user: User,
    counter_id: int,
) -> Ticket:
    try:
        ticket = _get_ticket_for_action(db, ticket_id, counter_id)
        target = transition_target("NAO_COMPARECEU", ticket.estado)
        if target is None:
            raise ConflictError(
                "O não comparecimento só pode ser registrado após a 2ª chamada.",
                code="transicao_invalida",
            )
        previous = ticket.estado
        ticket.estado = target
        audit_service.record(
            db,
            "NAO_COMPARECEU",
            ticket=ticket,
            user=user,
            counter=counter_id,
            estado_anterior=previous.value,
            estado_novo=target.value,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    tickets_no_show_total.labels(tipo=ticket.tipo.value).inc()
    notifications.notify_panel()
    return ticket


def auto_no_show_expired(db: Session, timeout_seconds: int) -> int:
    if timeout_seconds <= 0:
        return 0
    cutoff = now_utc() - timedelta(seconds=timeout_seconds)
    query = select(Ticket).where(
        Ticket.estado == TicketState.CHAMADA_NOVAMENTE,
        Ticket.chamada2_em.is_not(None),
        Ticket.chamada2_em <= cutoff,
        Ticket.inicio_em.is_(None),
    )
    tickets = list(db.scalars(query))
    if not tickets:
        return 0
    for ticket in tickets:
        ticket.estado = TicketState.NAO_COMPARECEU
        audit_service.record(
            db,
            "NAO_COMPARECEU",
            ticket=ticket,
            counter=ticket.counter_id,
            estado_anterior=TicketState.CHAMADA_NOVAMENTE.value,
            estado_novo=TicketState.NAO_COMPARECEU.value,
            detalhes={"motivo": "timeout_apos_segunda_chamada", "ator": "SISTEMA"},
        )
        tickets_no_show_total.labels(tipo=ticket.tipo.value).inc()
    db.commit()
    notifications.notify_panel()
    return len(tickets)


def discard_waiting(db: Session, day=None) -> int:
    day = day or today_local()
    query = select(Ticket).where(
        Ticket.data == day,
        Ticket.estado == TicketState.AGUARDANDO,
        Ticket.descartada_em.is_(None),
    )
    tickets = list(db.scalars(query))
    if not tickets:
        return 0
    timestamp = now_utc()
    for ticket in tickets:
        ticket.descartada_em = timestamp
        audit_service.record(
            db,
            "DESCARTE",
            ticket=ticket,
            estado_anterior=TicketState.AGUARDANDO.value,
            estado_novo=TicketState.AGUARDANDO.value,
            detalhes={"motivo": "fim_do_expediente", "ator": "SISTEMA"},
            timestamp=timestamp,
        )
    db.commit()
    refresh_queue_metrics(db)
    notifications.notify_panel()
    return len(tickets)


def count_waiting_by_type(db: Session) -> dict[TicketType, int]:
    return tickets_repo.waiting_counts(db, today_local())


def active_ticket_for_counter(db: Session, counter_id: int) -> Ticket | None:
    return counters_repo.active_ticket_for_counter(db, counter_id)

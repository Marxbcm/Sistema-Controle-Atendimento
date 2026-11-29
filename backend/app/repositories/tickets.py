from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import ACTIVE_STATES, PANEL_STATES, TicketState, TicketType
from app.models.ticket import Ticket


def get_by_id(db: Session, ticket_id: int, *, for_update: bool = False) -> Ticket | None:
    query = select(Ticket).where(Ticket.id == ticket_id)
    if for_update:
        query = query.with_for_update()
    return db.scalar(query)


def get_by_number(db: Session, numero: str) -> Ticket | None:
    return db.scalar(select(Ticket).where(Ticket.numero == numero))


def count_ahead(db: Session, day: date, tipo: TicketType, sequencia: int) -> int:
    query = select(func.count(Ticket.id)).where(
        Ticket.data == day,
        Ticket.tipo == tipo,
        Ticket.sequencia < sequencia,
        Ticket.estado == TicketState.AGUARDANDO,
        Ticket.descartada_em.is_(None),
    )
    return int(db.scalar(query) or 0)


def waiting_counts(db: Session, day: date) -> dict[TicketType, int]:
    query = (
        select(Ticket.tipo, func.count(Ticket.id))
        .where(
            Ticket.data == day,
            Ticket.estado == TicketState.AGUARDANDO,
            Ticket.descartada_em.is_(None),
        )
        .group_by(Ticket.tipo)
    )
    counts = {ticket_type: 0 for ticket_type in TicketType}
    for tipo, total in db.execute(query):
        counts[tipo] = int(total)
    return counts


def panel_tickets(db: Session, day: date, limit: int = 5) -> list[Ticket]:
    query = (
        select(Ticket)
        .where(
            Ticket.data == day,
            Ticket.chamada_em.is_not(None),
            Ticket.estado.in_(PANEL_STATES),
        )
        .order_by(Ticket.chamada_em.desc(), Ticket.id.desc())
        .limit(limit)
    )
    return list(db.scalars(query))


def current_for_counter(db: Session, counter_id: int) -> Ticket | None:
    query = (
        select(Ticket)
        .where(Ticket.counter_id == counter_id, Ticket.estado.in_(ACTIVE_STATES))
        .order_by(Ticket.chamada_em.desc())
        .limit(1)
    )
    return db.scalar(query)


def list_for_day(db: Session, day: date) -> list[Ticket]:
    query = select(Ticket).where(Ticket.data == day).order_by(Ticket.emitida_em, Ticket.id)
    return list(db.scalars(query))


def list_for_range(db: Session, start: date, end: date) -> list[Ticket]:
    query = (
        select(Ticket)
        .where(Ticket.data >= start, Ticket.data <= end)
        .order_by(Ticket.data, Ticket.emitida_em, Ticket.id)
    )
    return list(db.scalars(query))

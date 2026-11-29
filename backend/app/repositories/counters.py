from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.counter import Counter
from app.models.enums import ACTIVE_STATES
from app.models.ticket import Ticket


def list_counters(db: Session, *, only_active: bool = False) -> list[Counter]:
    query = select(Counter).order_by(Counter.numero)
    if only_active:
        query = query.where(Counter.ativo.is_(True))
    return list(db.scalars(query))


def get_by_id(db: Session, counter_id: int, *, for_update: bool = False) -> Counter | None:
    query = select(Counter).where(Counter.id == counter_id)
    if for_update:
        query = query.with_for_update()
    return db.scalar(query)


def active_ticket_for_counter(
    db: Session, counter_id: int, *, for_update: bool = False
) -> Ticket | None:
    query = (
        select(Ticket)
        .where(Ticket.counter_id == counter_id, Ticket.estado.in_(ACTIVE_STATES))
        .order_by(Ticket.chamada_em.desc())
        .limit(1)
    )
    if for_update:
        query = query.with_for_update()
    return db.scalar(query)

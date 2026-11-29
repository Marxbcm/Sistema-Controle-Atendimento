from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.time import now_utc
from app.models.enums import TicketType
from app.models.queue_state import QueueState
from app.models.ticket_sequence import TicketSequence


def supports_skip_locked(db: Session) -> bool:
    bind = db.get_bind()
    dialect = bind.dialect
    if dialect.name == "sqlite":
        return False
    version = getattr(dialect, "server_version_info", None) or ()
    if dialect.name == "mysql":
        if getattr(dialect, "is_mariadb", False):
            return tuple(version[:3]) >= (10, 6, 0)
        return tuple(version[:3]) >= (8, 0, 1)
    return False


def lock_query(query, db: Session, *, skip_locked: bool = False):  # noqa: ANN001
    if db.get_bind().dialect.name == "sqlite":
        return query
    if skip_locked and supports_skip_locked(db):
        return query.with_for_update(skip_locked=True)
    return query.with_for_update()


def _insert_ignore_queue_state(db: Session, day: date) -> None:
    dialect = db.get_bind().dialect.name
    values = {"data": day, "atualizado_em": now_utc()}
    if dialect == "mysql":
        mysql_statement = mysql_insert(QueueState).values(**values)
        db.execute(
            mysql_statement.on_duplicate_key_update(data=mysql_statement.inserted.data)
        )
    elif dialect == "sqlite":
        sqlite_statement = sqlite_insert(QueueState).values(**values)
        db.execute(sqlite_statement.on_conflict_do_nothing(index_elements=["data"]))
    else:
        db.add(QueueState(data=day))
        db.flush()


def _insert_ignore_sequence(db: Session, day: date, tipo: TicketType) -> None:
    dialect = db.get_bind().dialect.name
    values = {"data": day, "tipo": tipo.value, "ultimo": 0}
    if dialect == "mysql":
        mysql_statement = mysql_insert(TicketSequence).values(**values)
        db.execute(
            mysql_statement.on_duplicate_key_update(tipo=mysql_statement.inserted.tipo)
        )
    elif dialect == "sqlite":
        sqlite_statement = sqlite_insert(TicketSequence).values(**values)
        db.execute(
            sqlite_statement.on_conflict_do_nothing(index_elements=["data", "tipo"])
        )
    else:
        db.add(TicketSequence(data=day, tipo=tipo.value, ultimo=0))
        db.flush()


def get_or_create_queue_state(
    db: Session, day: date, *, for_update: bool = True
) -> QueueState:
    if db.get(QueueState, day) is None:
        _insert_ignore_queue_state(db, day)
    query = select(QueueState).where(QueueState.data == day)
    if for_update:
        query = lock_query(query, db)
    state = db.scalar(query)
    if state is None:
        raise RuntimeError("Não foi possível inicializar o estado da fila do dia")
    return state


def next_sequence(db: Session, day: date, tipo: TicketType) -> int:
    if db.get(TicketSequence, (day, tipo.value)) is None:
        _insert_ignore_sequence(db, day, tipo)
    query = select(TicketSequence).where(
        TicketSequence.data == day, TicketSequence.tipo == tipo.value
    )
    row = db.scalar(lock_query(query, db))
    if row is None:
        raise RuntimeError("Não foi possível gerar a sequência da senha")
    row.ultimo += 1
    db.flush()
    return row.ultimo

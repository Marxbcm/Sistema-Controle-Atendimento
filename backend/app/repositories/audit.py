from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


def list_for_tickets(
    db: Session,
    ticket_ids: list[int],
    actions: tuple[str, ...] | None = None,
) -> list[AuditLog]:
    if not ticket_ids:
        return []
    query = select(AuditLog).where(AuditLog.ticket_id.in_(ticket_ids))
    if actions:
        query = query.where(AuditLog.acao.in_(actions))
    query = query.order_by(AuditLog.timestamp, AuditLog.id)
    return list(db.scalars(query))


def count_action_between(
    db: Session,
    action: str,
    start_utc: datetime,
    end_utc: datetime,
) -> int:
    query = select(func.count(AuditLog.id)).where(
        AuditLog.acao == action,
        AuditLog.timestamp >= start_utc,
        AuditLog.timestamp < end_utc,
    )
    return int(db.scalar(query) or 0)


def list_between(db: Session, start_utc: datetime, end_utc: datetime) -> list[AuditLog]:
    query = (
        select(AuditLog)
        .where(AuditLog.timestamp >= start_utc, AuditLog.timestamp < end_utc)
        .order_by(AuditLog.timestamp, AuditLog.id)
    )
    return list(db.scalars(query))

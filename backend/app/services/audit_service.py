from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.context import get_request_id
from app.core.time import now_utc
from app.models.audit_log import AuditLog
from app.models.counter import Counter
from app.models.ticket import Ticket
from app.models.user import User


def record(
    db: Session,
    action: str,
    *,
    ticket: Ticket | int | None = None,
    user: User | int | None = None,
    counter: Counter | int | None = None,
    estado_anterior: str | None = None,
    estado_novo: str | None = None,
    detalhes: dict[str, Any] | None = None,
    timestamp: datetime | None = None,
    correlation_id: str | None = None,
) -> AuditLog:
    ticket_id = ticket.id if isinstance(ticket, Ticket) else ticket
    user_id = user.id if isinstance(user, User) else user
    counter_id = counter.id if isinstance(counter, Counter) else counter
    log = AuditLog(
        ticket_id=ticket_id,
        user_id=user_id,
        counter_id=counter_id,
        acao=action,
        estado_anterior=estado_anterior,
        estado_novo=estado_novo,
        timestamp=timestamp or now_utc(),
        correlation_id=correlation_id or get_request_id(),
        detalhes=json.dumps(detalhes, ensure_ascii=False) if detalhes else None,
    )
    db.add(log)
    return log

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Response
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.errors import BusinessError
from app.db.session import get_db
from app.models.user import User
from app.schemas.counter import CounterSelection
from app.schemas.queue import QueueStatusOut
from app.schemas.ticket import TicketOut
from app.services import queue as queue_service
from app.services import tickets as tickets_service

router = APIRouter(prefix="/queue", tags=["Fila e atendimento"])


def _validate_idempotency_key(key: str | None) -> str | None:
    if key is None:
        return None
    cleaned = key.strip()
    if not cleaned:
        return None
    if len(cleaned) > 100:
        raise BusinessError(
            "Idempotency-Key deve ter no máximo 100 caracteres.", status_code=422
        )
    return cleaned


@router.get("/status", response_model=QueueStatusOut)
def status(
    counter_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QueueStatusOut:
    return tickets_service.queue_status(db, counter_id)


@router.post("/call-next", response_model=TicketOut)
def call_next(
    payload: CounterSelection,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketOut | Response:
    key = _validate_idempotency_key(idempotency_key)
    ticket = queue_service.call_next(
        db,
        user=user,
        counter_id=payload.counter_id,
        idempotency_key=key,
    )
    if ticket is None:
        return Response(status_code=http_status.HTTP_204_NO_CONTENT)
    return TicketOut.model_validate(ticket)


@router.post("/{ticket_id}/recall", response_model=TicketOut)
def recall(
    ticket_id: int,
    payload: CounterSelection,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketOut:
    ticket = queue_service.recall(
        db, ticket_id=ticket_id, user=user, counter_id=payload.counter_id
    )
    return TicketOut.model_validate(ticket)


@router.post("/{ticket_id}/start", response_model=TicketOut)
def start(
    ticket_id: int,
    payload: CounterSelection,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketOut:
    ticket = queue_service.start(
        db, ticket_id=ticket_id, user=user, counter_id=payload.counter_id
    )
    return TicketOut.model_validate(ticket)


@router.post("/{ticket_id}/finish", response_model=TicketOut)
def finish(
    ticket_id: int,
    payload: CounterSelection,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketOut:
    ticket = queue_service.finish(
        db, ticket_id=ticket_id, user=user, counter_id=payload.counter_id
    )
    return TicketOut.model_validate(ticket)


@router.post("/{ticket_id}/no-show", response_model=TicketOut)
def no_show(
    ticket_id: int,
    payload: CounterSelection,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketOut:
    ticket = queue_service.no_show(
        db, ticket_id=ticket_id, user=user, counter_id=payload.counter_id
    )
    return TicketOut.model_validate(ticket)

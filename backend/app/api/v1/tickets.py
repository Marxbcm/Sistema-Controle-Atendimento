from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import totem_rate_limit
from app.db.session import get_db
from app.schemas.common import MessageOut
from app.schemas.ticket import (
    ContingencyCreate,
    TicketCreate,
    TicketIssuedOut,
    TicketOut,
)
from app.services import tickets as tickets_service

router = APIRouter(prefix="/tickets", tags=["Totem"])


@router.post(
    "",
    response_model=TicketIssuedOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(totem_rate_limit)],
)
def emit_ticket(payload: TicketCreate, db: Session = Depends(get_db)) -> TicketIssuedOut:
    ticket, ahead = tickets_service.emit_ticket(db, payload.tipo)
    data = TicketOut.model_validate(ticket).model_dump()
    data["pessoas_a_frente"] = ahead
    data["mensagem"] = "Senha emitida com sucesso."
    return TicketIssuedOut(**data)


@router.post(
    "/contingency",
    response_model=MessageOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(totem_rate_limit)],
)
def contingency(payload: ContingencyCreate, db: Session = Depends(get_db)) -> MessageOut:
    created = tickets_service.emit_contingency(
        db,
        numero=payload.numero,
        tipo=payload.tipo,
        emitida_em=payload.emitida_em,
    )
    if created:
        message = "Senha de contingência registrada para reconciliação."
    else:
        message = "Senha de contingência já havia sido registrada."
    return MessageOut(mensagem=message)

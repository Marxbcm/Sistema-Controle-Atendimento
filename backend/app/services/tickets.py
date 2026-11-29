from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BusinessError, ConflictError, ForbiddenError, NotFoundError
from app.core.metrics import queue_size_gauge, tickets_issued_total
from app.core.time import now_utc, to_utc_naive, today_local
from app.models.audit_log import AuditLog
from app.models.counter import Counter
from app.models.enums import TicketState, TicketType
from app.models.ticket import Ticket
from app.models.user import User
from app.repositories import counters as counters_repo
from app.repositories import tickets as tickets_repo
from app.schemas.panel import PanelItem, PanelResponse
from app.schemas.queue import QueueStatusOut
from app.schemas.ticket import PublicStatus, TicketOut
from app.services import audit_service, settings_service
from app.services.day_state import get_or_create_queue_state, next_sequence
from app.services.domain import ticket_number


def refresh_queue_metrics(db: Session) -> None:
    counts = tickets_repo.waiting_counts(db, today_local())
    for ticket_type, total in counts.items():
        queue_size_gauge.labels(tipo=ticket_type.value).set(total)


def emit_ticket(
    db: Session,
    tipo: TicketType,
    *,
    ignore_expediente: bool = False,
    correlation_id: str | None = None,
) -> tuple[Ticket, int]:
    _, _, aberto = settings_service.expediente_config(db)
    if not aberto and not ignore_expediente:
        raise ForbiddenError(
            "Fora do horário de expediente. A emissão de senhas está indisponível.",
            code="fora_expediente",
        )

    day = today_local()
    try:
        get_or_create_queue_state(db, day, for_update=True)
        sequence = next_sequence(db, day, tipo)
        ticket = Ticket(
            numero=ticket_number(day, tipo, sequence),
            tipo=tipo,
            sequencia=sequence,
            data=day,
            estado=TicketState.AGUARDANDO,
            emitida_em=now_utc(),
        )
        db.add(ticket)
        db.flush()
        ahead = tickets_repo.count_ahead(db, day, tipo, sequence)
        audit_service.record(
            db,
            "EMISSAO",
            ticket=ticket,
            estado_novo=TicketState.AGUARDANDO.value,
            detalhes={"tipo": tipo.value, "pessoas_a_frente": ahead},
            correlation_id=correlation_id,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    tickets_issued_total.labels(tipo=tipo.value).inc()
    refresh_queue_metrics(db)
    return ticket, ahead


def emit_contingency(
    db: Session,
    *,
    numero: str,
    tipo: TicketType,
    emitida_em: datetime | None,
    correlation_id: str | None = None,
) -> bool:
    exists = db.scalar(
        select(AuditLog.id).where(
            AuditLog.acao == "SENHA_CONTINGENCIA",
            AuditLog.detalhes.contains(numero),
        )
    )
    if exists:
        return False
    timestamp = to_utc_naive(emitida_em) if emitida_em else now_utc()
    audit_service.record(
        db,
        "SENHA_CONTINGENCIA",
        estado_novo=TicketState.EMITIDA.value,
        detalhes={
            "numero": numero,
            "tipo": tipo.value,
            "emitida_em": emitida_em.isoformat() if emitida_em else None,
        },
        timestamp=timestamp,
        correlation_id=correlation_id,
    )
    db.commit()
    return True


def build_panel(db: Session) -> PanelResponse:
    day = today_local()
    items = tickets_repo.panel_tickets(db, day, limit=5)
    _, _, aberto = settings_service.expediente_config(db)
    return PanelResponse(
        items=[PanelItem.model_validate(ticket) for ticket in items],
        expediente_aberto=aberto,
        server_time=now_utc(),
        atualizado_em=now_utc(),
    )


def public_status(db: Session) -> PublicStatus:
    inicio, fim, aberto = settings_service.expediente_config(db)
    cfg = get_settings()
    return PublicStatus(
        expediente_aberto=aberto,
        server_time=now_utc(),
        timezone=cfg.timezone,
        expediente_inicio=inicio,
        expediente_fim=fim,
    )


def queue_status(db: Session, counter_id: int) -> QueueStatusOut:
    counter = db.get(Counter, counter_id)
    if counter is None:
        raise NotFoundError("Guichê não encontrado.")
    if not counter.ativo:
        raise ConflictError("Guichê inativo. Selecione outro guichê.", code="guiche_inativo")
    inicio, fim, aberto = settings_service.expediente_config(db)
    current = tickets_repo.current_for_counter(db, counter_id)
    return QueueStatusOut(
        counter_id=counter_id,
        current_ticket=TicketOut.model_validate(current) if current else None,
        fila=tickets_repo.waiting_counts(db, today_local()),
        expediente_aberto=aberto,
        server_time=now_utc(),
        recall_interval_seconds=settings_service.get_int(db, "recall_interval_seconds"),
        expediente_inicio=inicio,
        expediente_fim=fim,
    )


def active_ticket_or_conflict(db: Session, counter_id: int) -> None:
    active = counters_repo.active_ticket_for_counter(db, counter_id, for_update=True)
    if active is not None:
        raise ConflictError(
            "Este guichê já possui um atendimento em andamento. "
            "Finalize antes de chamar outra senha.",
            code="guiche_ocupado",
            details={"ticket_id": active.id, "numero": active.numero},
        )


def ensure_counter(db: Session, counter_id: int, *, lock: bool = False) -> Counter:
    counter = counters_repo.get_by_id(db, counter_id, for_update=lock)
    if counter is None:
        raise NotFoundError("Guichê não encontrado.")
    if not counter.ativo:
        raise ConflictError("Guichê inativo. Selecione outro guichê.", code="guiche_inativo")
    return counter


def ensure_user(user: User | None) -> User:
    if user is None:
        raise BusinessError("Atendente inválido.", status_code=401)
    return user

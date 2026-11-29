from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, event
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time import now_utc
from app.db.base import Base
from app.models.enums import UserRole  # noqa: F401  (garante import do módulo de enums)
from app.models.user import User


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int | None] = mapped_column(
        ForeignKey("tickets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    counter_id: Mapped[int | None] = mapped_column(
        ForeignKey("counters.id", ondelete="SET NULL"), nullable=True
    )
    acao: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    estado_anterior: Mapped[str | None] = mapped_column(String(20), nullable=True)
    estado_novo: Mapped[str | None] = mapped_column(String(20), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=now_utc, index=True
    )
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    detalhes: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped[User | None] = relationship(lazy="joined")


@event.listens_for(AuditLog, "before_update")
def _audit_log_no_update(mapper, connection, target) -> None:  # noqa: ANN001
    raise ValueError("audit_log é append-only: atualização não permitida")


@event.listens_for(AuditLog, "before_delete")
def _audit_log_no_delete(mapper, connection, target) -> None:  # noqa: ANN001
    raise ValueError("audit_log é append-only: exclusão não permitida")

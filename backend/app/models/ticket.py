from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time import now_utc
from app.db.base import Base
from app.models.enums import TicketState, TicketType, enum_type

if TYPE_CHECKING:
    from app.models.counter import Counter
    from app.models.user import User


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("data", "tipo", "sequencia", name="uq_tickets_data_tipo_sequencia"),
        Index("ix_tickets_fila", "estado", "tipo", "sequencia"),
        Index("ix_tickets_data_chamada", "data", "chamada_em"),
        Index("ix_tickets_counter_estado", "counter_id", "estado"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    numero: Mapped[str] = mapped_column(String(24), nullable=False, unique=True, index=True)
    tipo: Mapped[TicketType] = mapped_column(
        enum_type(TicketType, "ticket_type", 2), nullable=False
    )
    sequencia: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    estado: Mapped[TicketState] = mapped_column(
        enum_type(TicketState, "ticket_state", 20),
        nullable=False,
        default=TicketState.AGUARDANDO,
        index=True,
    )

    emitida_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now_utc)
    chamada_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    chamada2_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    inicio_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fim_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    descartada_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    counter_id: Mapped[int | None] = mapped_column(
        ForeignKey("counters.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now_utc)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=now_utc, onupdate=now_utc
    )

    counter: Mapped[Counter | None] = relationship(lazy="joined")
    user: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[user_id])

    @property
    def counter_numero(self) -> int | None:
        return self.counter.numero if self.counter else None

    @property
    def atendente_nome(self) -> str | None:
        return self.user.nome if self.user else None

    @property
    def recall(self) -> bool:
        return self.chamada2_em is not None

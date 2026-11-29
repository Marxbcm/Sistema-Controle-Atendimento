from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import now_utc
from app.db.base import Base


class QueueState(Base):
    __tablename__ = "queue_state"

    data: Mapped[date] = mapped_column(Date, primary_key=True)
    ultima_prioridade_chamada: Mapped[str | None] = mapped_column(String(2), nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=now_utc, onupdate=now_utc
    )

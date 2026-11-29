from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TicketSequence(Base):
    __tablename__ = "ticket_sequences"

    data: Mapped[date] = mapped_column(Date, primary_key=True)
    tipo: Mapped[str] = mapped_column(String(2), primary_key=True)
    ultimo: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


def serialize_utc_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def serialize_date(value: date) -> str:
    return value.isoformat()


class APIModel(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_encoders={datetime: serialize_utc_datetime, date: serialize_date},
    )


class MessageOut(APIModel):
    mensagem: str
    detalhes: Any | None = None

from __future__ import annotations

import json
import logging
from typing import Any

from app.core.realtime import hub

logger = logging.getLogger(__name__)


def notify_panel(call_event: dict[str, Any] | None = None) -> None:
    """Monta o snapshot do painel e o publica via WebSocket (best-effort)."""
    try:
        from app.db.session import SessionLocal
        from app.services.tickets import build_panel

        with SessionLocal() as db:
            payload = build_panel(db)
        message = {
            "type": "panel",
            "data": json.loads(payload.model_dump_json()),
            "call": call_event,
        }
        hub.publish_threadsafe(message)
    except Exception:  # pragma: no cover - notificação nunca deve quebrar a regra de negócio
        logger.exception("Falha ao notificar painel")

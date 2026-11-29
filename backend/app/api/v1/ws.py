from __future__ import annotations

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.realtime import hub
from app.db.session import SessionLocal
from app.services.tickets import build_panel

router = APIRouter(tags=["Painel em tempo real"])


@router.websocket("/ws/panel")
async def panel_websocket(websocket: WebSocket) -> None:
    await hub.connect(websocket)
    try:
        with SessionLocal() as db:
            snapshot = build_panel(db)
        await websocket.send_json(
            {
                "type": "panel",
                "data": json.loads(snapshot.model_dump_json()),
                "call": None,
            }
        )
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.disconnect(websocket)

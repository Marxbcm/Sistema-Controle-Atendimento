from __future__ import annotations

import asyncio
import contextlib
import logging

from app.core.config import get_settings
from app.services import notifications, queue, settings_service

logger = logging.getLogger(__name__)


class SchedulerWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self._last_open: bool | None = None

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        settings = get_settings()
        interval = max(5, settings.scheduler_interval_seconds)
        while self._running:
            await asyncio.sleep(interval)
            if not self._running:
                break
            try:
                await asyncio.to_thread(self._check)
            except Exception:
                logger.exception("Falha no scheduler de expediente")

    def _check(self) -> None:
        from app.db.session import SessionLocal

        with SessionLocal() as db:
            _, _, aberto = settings_service.expediente_config(db)

            if self._last_open is None:
                self._last_open = aberto
                if not aberto:
                    discarded = queue.discard_waiting(db)
                    if discarded:
                        logger.info("Senhas descartadas na inicialização: %s", discarded)
                    notifications.notify_panel()
            elif aberto != self._last_open:
                if not aberto:
                    discarded = queue.discard_waiting(db)
                    logger.info("Fim do expediente: %s senhas descartadas", discarded)
                self._last_open = aberto
                notifications.notify_panel()

            timeout = settings_service.get_int(db, "recall_interval_seconds")
            expired = queue.auto_no_show_expired(db, timeout)
            if expired:
                logger.info("Senhas marcadas como não compareceu por timeout: %s", expired)


scheduler_worker = SchedulerWorker()

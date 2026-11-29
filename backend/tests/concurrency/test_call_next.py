from __future__ import annotations

import os
import threading
from typing import Any

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.errors import BusinessError
from app.db.base import Base
from app.models.enums import TicketType
from app.models.ticket import Ticket
from app.models.user import User
from app.services import queue, tickets
from app.services.seed import seed_database

MYSQL_URL = os.environ.get("TEST_MYSQL_URL")

pytestmark = pytest.mark.skipif(
    not MYSQL_URL,
    reason="Defina TEST_MYSQL_URL apontando para um banco MySQL/MariaDB descartável.",
)


def test_parallel_call_next_never_duplicates() -> None:
    assert MYSQL_URL is not None
    if "test" not in MYSQL_URL.lower():
        pytest.skip("TEST_MYSQL_URL deve apontar para um banco de testes descartável.")

    engine = create_engine(MYSQL_URL, pool_pre_ping=True, pool_size=10, max_overflow=10)
    session_factory = sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    try:
        with session_factory() as db:
            seed_database(db)
            user_id = db.scalar(select(User.id).where(User.login == "atendente"))
            assert user_id is not None
            for ticket_type in (
                TicketType.SP,
                TicketType.SG,
                TicketType.SE,
                TicketType.SP,
                TicketType.SG,
            ):
                tickets.emit_ticket(db, ticket_type, ignore_expediente=True)

        results: list[tuple[str, Any]] = []
        lock = threading.Lock()
        barrier = threading.Barrier(5)

        def worker(counter_id: int) -> None:
            with session_factory() as db:
                user = db.get(User, user_id)
                assert user is not None
                barrier.wait(timeout=10)
                try:
                    ticket = queue.call_next(
                        db,
                        user=user,
                        counter_id=counter_id,
                        ignore_expediente=True,
                    )
                    outcome = ("ok", ticket.id if ticket is not None else None)
                except BusinessError as exc:
                    outcome = ("error", exc.code)
                except Exception as exc:  # pragma: no cover - falha inesperada
                    outcome = ("unexpected", repr(exc))
                with lock:
                    results.append(outcome)

        threads = [
            threading.Thread(target=worker, args=(counter_id,))
            for counter_id in (1, 2, 3, 1, 2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        successes = [value for status, value in results if status == "ok"]
        errors = [value for status, value in results if status == "error"]
        unexpected = [value for status, value in results if status == "unexpected"]

        assert unexpected == []
        assert len(successes) == 3
        assert None not in successes
        assert len(set(successes)) == 3
        assert errors == ["guiche_ocupado", "guiche_ocupado"]

        with session_factory() as db:
            total = db.scalar(select(func.count(Ticket.id)))
            assert total == 3
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()

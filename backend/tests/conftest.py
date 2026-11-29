from __future__ import annotations

import os

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["ENABLE_SCHEDULER"] = "false"
os.environ["SIMULATION_ENABLED"] = "true"
os.environ["SERVE_FRONTEND"] = "false"
os.environ["SECRET_KEY"] = "test-secret-key-with-at-least-32-characters"
os.environ["EXPEDIENTE_INICIO"] = "00:00"
os.environ["EXPEDIENTE_FIM"] = "23:59"
os.environ["TOTEM_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["LOGIN_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["METRICS_ENABLED"] = "false"

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import app.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.seed import seed_database  # noqa: E402

TABLES = [
    "idempotency_records",
    "audit_log",
    "tickets",
    "ticket_sequences",
    "queue_state",
    "settings",
    "users",
    "counters",
]

GESTOR = ("gestor", "Gestor@123")
ATENDENTE = ("atendente", "Atendente@123")


@pytest.fixture(scope="session", autouse=True)
def create_schema() -> Iterator[None]:
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def clean_database(create_schema: None) -> Iterator[None]:
    with engine.begin() as connection:
        for table in TABLES:
            connection.execute(text(f"DELETE FROM {table}"))
    with SessionLocal() as db:
        seed_database(db)
    yield


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, credentials: tuple[str, str]) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"login": credentials[0], "senha": credentials[1]},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def gestor_headers(client: TestClient) -> dict[str, str]:
    return login(client, GESTOR)


@pytest.fixture
def atendente_headers(client: TestClient) -> dict[str, str]:
    return login(client, ATENDENTE)

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi.testclient import TestClient

from app.core.time import today_local
from tests.conftest import login


def emit(client: TestClient, tipo: str) -> dict[str, Any]:
    response = client.post("/api/v1/tickets", json={"tipo": tipo})
    assert response.status_code == 201, response.text
    return response.json()


def call_next(
    client: TestClient,
    headers: dict[str, str],
    counter_id: int = 1,
    key: str | None = None,
):
    request_headers = dict(headers)
    if key:
        request_headers["Idempotency-Key"] = key
    return client.post(
        "/api/v1/queue/call-next",
        json={"counter_id": counter_id},
        headers=request_headers,
    )


def test_health_ready_and_panel_websocket(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "ok"

    with client.websocket_connect("/api/v1/ws/panel") as websocket:
        snapshot = websocket.receive_json()
        assert snapshot["type"] == "panel"
        assert snapshot["data"]["items"] == []
        websocket.send_text("ping")
        assert websocket.receive_json() == {"type": "pong"}


def test_login_and_role_guards(client: TestClient) -> None:
    bad = client.post(
        "/api/v1/auth/login", json={"login": "gestor", "senha": "senha-errada"}
    )
    assert bad.status_code == 401
    assert bad.json()["code"] == "credenciais_invalidas"

    assert client.get("/api/v1/auth/me").status_code == 401

    atendente = login(client, ("atendente", "Atendente@123"))
    forbidden = client.get("/api/v1/users", headers=atendente)
    assert forbidden.status_code == 403

    public_panel = client.get("/api/v1/panel")
    assert public_panel.status_code == 200
    assert public_panel.json()["expediente_aberto"] is True

    public_status = client.get("/api/v1/status")
    assert public_status.status_code == 200
    assert public_status.json()["timezone"] == "America/Sao_Paulo"


def test_emission_and_rotation(
    client: TestClient, atendente_headers: dict[str, str]
) -> None:
    sp1 = emit(client, "SP")
    sp2 = emit(client, "SP")
    sg = emit(client, "SG")
    se = emit(client, "SE")

    assert sp1["numero"].endswith("-SP001")
    assert sp2["numero"].endswith("-SP002")
    assert sp1["pessoas_a_frente"] == 0
    assert sp2["pessoas_a_frente"] == 1
    assert sg["pessoas_a_frente"] == 0
    assert se["pessoas_a_frente"] == 0

    first = call_next(client, atendente_headers, counter_id=1)
    assert first.status_code == 200
    assert first.json()["id"] == sp1["id"]

    second = call_next(client, atendente_headers, counter_id=2)
    assert second.status_code == 200
    assert second.json()["id"] == se["id"]

    third = call_next(client, atendente_headers, counter_id=3)
    assert third.status_code == 200
    assert third.json()["id"] == sp2["id"]

    started = client.post(
        f"/api/v1/queue/{sp1['id']}/start",
        json={"counter_id": 1},
        headers=atendente_headers,
    )
    assert started.status_code == 200
    assert started.json()["estado"] == "EM_ATENDIMENTO"

    finished = client.post(
        f"/api/v1/queue/{sp1['id']}/finish",
        json={"counter_id": 1},
        headers=atendente_headers,
    )
    assert finished.status_code == 200
    assert finished.json()["estado"] == "ATENDIDA"

    fourth = call_next(client, atendente_headers, counter_id=1)
    assert fourth.status_code == 200
    assert fourth.json()["id"] == sg["id"]

    status = client.get(
        "/api/v1/queue/status?counter_id=1", headers=atendente_headers
    )
    assert status.status_code == 200
    data = status.json()
    assert data["fila"] == {"SP": 0, "SG": 0, "SE": 0}
    assert data["current_ticket"]["id"] == sg["id"]


def test_recall_no_show_and_panel(
    client: TestClient, atendente_headers: dict[str, str]
) -> None:
    sp = emit(client, "SP")
    sg = emit(client, "SG")

    called = call_next(client, atendente_headers, counter_id=1)
    assert called.json()["id"] == sp["id"]

    panel = client.get("/api/v1/panel").json()
    assert [item["numero"] for item in panel["items"]] == [sp["numero"]]

    recalled = client.post(
        f"/api/v1/queue/{sp['id']}/recall",
        json={"counter_id": 1},
        headers=atendente_headers,
    )
    assert recalled.status_code == 200
    assert recalled.json()["estado"] == "CHAMADA_NOVAMENTE"
    assert recalled.json()["recall"] is True

    again = client.post(
        f"/api/v1/queue/{sp['id']}/recall",
        json={"counter_id": 1},
        headers=atendente_headers,
    )
    assert again.status_code == 409
    assert again.json()["code"] == "limite_chamadas"

    missed = client.post(
        f"/api/v1/queue/{sp['id']}/no-show",
        json={"counter_id": 1},
        headers=atendente_headers,
    )
    assert missed.status_code == 200
    assert missed.json()["estado"] == "NAO_COMPARECEU"

    panel_after = client.get("/api/v1/panel").json()
    assert panel_after["items"] == []

    next_ticket = call_next(client, atendente_headers, counter_id=1)
    assert next_ticket.status_code == 200
    assert next_ticket.json()["id"] == sg["id"]


def test_start_finish_and_idempotency(
    client: TestClient, atendente_headers: dict[str, str]
) -> None:
    sp = emit(client, "SP")
    sg = emit(client, "SG")

    first = call_next(client, atendente_headers, counter_id=1, key="idem-1")
    assert first.status_code == 200
    assert first.json()["id"] == sp["id"]

    replay = call_next(client, atendente_headers, counter_id=1, key="idem-1")
    assert replay.status_code == 200
    assert replay.json()["id"] == sp["id"]

    busy = call_next(client, atendente_headers, counter_id=1, key="idem-2")
    assert busy.status_code == 409
    assert busy.json()["code"] == "guiche_ocupado"

    started = client.post(
        f"/api/v1/queue/{sp['id']}/start",
        json={"counter_id": 1},
        headers=atendente_headers,
    )
    assert started.status_code == 200

    finished = client.post(
        f"/api/v1/queue/{sp['id']}/finish",
        json={"counter_id": 1},
        headers=atendente_headers,
    )
    assert finished.status_code == 200
    assert finished.json()["estado"] == "ATENDIDA"

    status = client.get(
        "/api/v1/queue/status?counter_id=1", headers=atendente_headers
    ).json()
    assert status["current_ticket"] is None
    assert status["fila"]["SG"] == 1

    report = client.get(
        f"/api/v1/reports/daily?data={today_local().isoformat()}",
        headers=atendente_headers,
    )
    assert report.status_code == 403

    gestor = login(client, ("gestor", "Gestor@123"))
    daily = client.get(
        f"/api/v1/reports/daily?data={today_local().isoformat()}",
        headers=gestor,
    )
    assert daily.status_code == 200
    payload = daily.json()
    assert payload["resumo"]["emitidas"] == 2
    assert payload["resumo"]["atendidas"] == 1
    assert payload["resumo"]["aguardando"] == 1
    assert {item["numero"] for item in payload["detalhado"]} == {
        sp["numero"],
        sg["numero"],
    }


def test_reports_dashboard_and_exports(
    client: TestClient, gestor_headers: dict[str, str]
) -> None:
    sp = emit(client, "SP")
    called = call_next(client, gestor_headers, counter_id=1)
    assert called.status_code == 200
    client.post(
        f"/api/v1/queue/{sp['id']}/start",
        json={"counter_id": 1},
        headers=gestor_headers,
    )
    client.post(
        f"/api/v1/queue/{sp['id']}/finish",
        json={"counter_id": 1},
        headers=gestor_headers,
    )

    day = today_local().isoformat()
    daily = client.get(f"/api/v1/reports/daily?data={day}", headers=gestor_headers)
    assert daily.status_code == 200
    payload = daily.json()
    assert payload["data"] == day
    assert payload["resumo"]["emitidas"] == 1
    assert payload["resumo"]["atendidas"] == 1
    assert len(payload["por_tipo"]) == 3
    assert len(payload["tm_por_tipo"]) == 3

    csv_response = client.get(
        f"/api/v1/reports/daily?data={day}&formato=csv", headers=gestor_headers
    )
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")
    assert sp["numero"] in csv_response.text
    assert "attachment; filename=" in csv_response.headers["content-disposition"]

    pdf_response = client.get(
        f"/api/v1/reports/daily?data={day}&formato=pdf", headers=gestor_headers
    )
    assert pdf_response.status_code == 200
    assert pdf_response.headers["content-type"] == "application/pdf"
    assert pdf_response.content.startswith(b"%PDF")

    month = today_local().strftime("%Y-%m")
    monthly = client.get(f"/api/v1/reports/monthly?mes={month}", headers=gestor_headers)
    assert monthly.status_code == 200
    assert monthly.json()["mes"] == month
    assert monthly.json()["resumo"]["emitidas"] >= 1

    dashboard = client.get("/api/v1/metrics/dashboard", headers=gestor_headers)
    assert dashboard.status_code == 200
    metrics = dashboard.json()
    assert metrics["resumo"]["atendidas"] == 1
    assert set(metrics["fila_restante"]) == {"SP", "SG", "SE"}
    assert "aderencia_rotacao" in metrics


def test_settings_and_simulation_seed(
    client: TestClient, gestor_headers: dict[str, str]
) -> None:
    settings_response = client.get("/api/v1/settings", headers=gestor_headers)
    assert settings_response.status_code == 200
    keys = {item["chave"] for item in settings_response.json()}
    assert {"expediente_inicio", "simulation_enabled", "recall_interval_seconds"} <= keys

    invalid = client.put(
        "/api/v1/settings",
        json={"valores": {"expediente_inicio": "99:99"}},
        headers=gestor_headers,
    )
    assert invalid.status_code == 422

    unknown = client.put(
        "/api/v1/settings",
        json={"valores": {"parametro_inexistente": "1"}},
        headers=gestor_headers,
    )
    assert unknown.status_code == 422

    updated = client.put(
        "/api/v1/settings",
        json={
            "valores": {
                "simulation_enabled": "true",
                "recall_interval_seconds": "30",
            }
        },
        headers=gestor_headers,
    )
    assert updated.status_code == 200
    values = {item["chave"]: item["valor"] for item in updated.json()}
    assert values["simulation_enabled"] == "true"
    assert values["recall_interval_seconds"] == "30"

    simulated_day = date(2026, 11, 20)
    seeded = client.post(
        "/api/v1/simulation/seed-day",
        json={"data": simulated_day.isoformat(), "quantidade": 25},
        headers=gestor_headers,
    )
    assert seeded.status_code == 200, seeded.text
    seed_payload = seeded.json()
    assert seed_payload["tickets_criados"] == 25
    assert (
        seed_payload["atendidos"]
        + seed_payload["nao_compareceram"]
        + seed_payload["aguardando"]
        == 25
    )

    report = client.get(
        f"/api/v1/reports/daily?data={simulated_day.isoformat()}",
        headers=gestor_headers,
    )
    assert report.status_code == 200
    assert report.json()["resumo"]["emitidas"] == 25

    duplicate = client.post(
        "/api/v1/simulation/seed-day",
        json={"data": simulated_day.isoformat(), "quantidade": 5},
        headers=gestor_headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "data_com_dados"

    future = client.post(
        "/api/v1/simulation/seed-day",
        json={"data": "2099-01-01", "quantidade": 5},
        headers=gestor_headers,
    )
    assert future.status_code == 409
    assert future.json()["code"] == "data_futura"

    status = client.get("/api/v1/simulation/status", headers=gestor_headers)
    assert status.status_code == 200
    assert status.json()["running"] is False

    started = client.post(
        "/api/v1/simulation/start",
        json={"interval_seconds": 30},
        headers=gestor_headers,
    )
    assert started.status_code == 200
    assert started.json()["running"] is True

    stopped = client.post("/api/v1/simulation/stop", headers=gestor_headers)
    assert stopped.status_code == 200
    assert stopped.json()["running"] is False


def test_user_and_counter_management(
    client: TestClient, gestor_headers: dict[str, str]
) -> None:
    created = client.post(
        "/api/v1/users",
        json={
            "nome": "Novo Atendente",
            "login": "novo.atendente",
            "senha": "NovaSenha@123",
            "papel": "ATENDENTE",
        },
        headers=gestor_headers,
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]

    duplicate = client.post(
        "/api/v1/users",
        json={
            "nome": "Outro",
            "login": "novo.atendente",
            "senha": "OutraSenha@123",
        },
        headers=gestor_headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "login_duplicado"

    updated = client.put(
        f"/api/v1/users/{user_id}",
        json={"nome": "Atendente Renomeado", "senha": "SenhaNova@123"},
        headers=gestor_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["nome"] == "Atendente Renomeado"

    new_login = client.post(
        "/api/v1/auth/login",
        json={"login": "novo.atendente", "senha": "SenhaNova@123"},
    )
    assert new_login.status_code == 200

    deactivated = client.delete(
        f"/api/v1/users/{user_id}", headers=gestor_headers
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["ativo"] is False

    blocked = client.post(
        "/api/v1/auth/login",
        json={"login": "novo.atendente", "senha": "SenhaNova@123"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "usuario_inativo"

    me = client.get("/api/v1/auth/me", headers=gestor_headers).json()
    self_delete = client.delete(
        f"/api/v1/users/{me['id']}", headers=gestor_headers
    )
    assert self_delete.status_code == 409
    assert self_delete.json()["code"] == "auto_desativacao"

    counter = client.post(
        "/api/v1/counters", json={"numero": 4}, headers=gestor_headers
    )
    assert counter.status_code == 201
    counter_id = counter.json()["id"]

    duplicate_counter = client.post(
        "/api/v1/counters", json={"numero": 4}, headers=gestor_headers
    )
    assert duplicate_counter.status_code == 409
    assert duplicate_counter.json()["code"] == "numero_duplicado"

    renamed = client.put(
        f"/api/v1/counters/{counter_id}",
        json={"numero": 5},
        headers=gestor_headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["numero"] == 5

    deactivated_counter = client.delete(
        f"/api/v1/counters/{counter_id}", headers=gestor_headers
    )
    assert deactivated_counter.status_code == 200
    assert deactivated_counter.json()["ativo"] is False

    active = client.get(
        "/api/v1/counters?somente_ativos=true", headers=gestor_headers
    )
    assert active.status_code == 200
    assert all(item["ativo"] for item in active.json())
    assert all(item["numero"] != 5 for item in active.json())


def test_contingency_ticket_is_reported(
    client: TestClient, gestor_headers: dict[str, str]
) -> None:
    payload = {"numero": "C-261128-ABC", "tipo": "SP"}
    first = client.post("/api/v1/tickets/contingency", json=payload)
    assert first.status_code == 202

    second = client.post("/api/v1/tickets/contingency", json=payload)
    assert second.status_code == 202
    assert "já havia" in second.json()["mensagem"]

    report = client.get(
        f"/api/v1/reports/daily?data={today_local().isoformat()}",
        headers=gestor_headers,
    )
    assert report.status_code == 200
    assert report.json()["resumo"]["contingencia"] == 1

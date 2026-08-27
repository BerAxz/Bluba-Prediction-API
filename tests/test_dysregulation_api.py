from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.main import app
from app.models import DysregulationEvent, Prediction


def test_dysregulation_post_history_detail_and_idempotency():
    client = TestClient(app)
    client_event_id = f"test-api-{uuid4()}"
    payload = {
        "occurred_at": "2099-08-25T14:20:00-04:00",
        "type": "Desregulación",
        "intensity": "Nivel 4 (Crisis / riesgo de seguridad)",
        "suspected_trigger_text": "Cambiamos de sala y había demasiado ruido.",
        "strategy_applied": "Espacio tranquilo",
        "strategy_result": "Regulación Exitosa",
        "reported_by_type": "FAMILY",
        "client_event_id": client_event_id,
    }
    event_id = None
    try:
        created = client.post("/cases/PAC-001/dysregulations", json=payload)
        assert created.status_code == 201
        body = created.json()
        event_id = body["event"]["id"]
        assert body["event"]["severity_level"] == 4
        assert body["trigger_report"]["raw_text"] == payload["suspected_trigger_text"]
        assert {item["tag"] for item in body["trigger_report"]["tags"]} >= {"NOISE", "AUDITORY"}

        duplicate = client.post("/cases/PAC-001/dysregulations", json=payload)
        assert duplicate.status_code == 201
        assert duplicate.json()["event"]["id"] == event_id
        conflict = client.post(
            "/cases/PAC-001/dysregulations",
            json={**payload, "strategy_result": "Sin efecto"},
        )
        assert conflict.status_code == 409

        history = client.get("/cases/PAC-001/dysregulations?from=2099-08-25&to=2099-08-25")
        assert history.status_code == 200
        assert history.json()["total"] == 1
        assert history.json()["items"][0]["event_id"] == event_id
        assert "NOISE" in history.json()["items"][0]["suspected_trigger"]["tags"]

        detail = client.get(f"/cases/PAC-001/dysregulations/{event_id}")
        assert detail.status_code == 200
        assert detail.json()["event"]["severity_level"] == 4
        assert detail.json()["strategy"]["result"] == "Regulación Exitosa"

        wrong_case = client.get(f"/cases/PAC-002/dysregulations/{event_id}")
        assert wrong_case.status_code == 404
    finally:
        if event_id:
            with SessionLocal.begin() as db:
                db.execute(delete(DysregulationEvent).where(DysregulationEvent.id_evento == event_id))


def test_dysregulation_filter_normalizes_new_and_historical_intensity_labels():
    client = TestClient(app)
    client_ids = [f"test-level-{uuid4()}" for _ in range(2)]
    base = {
        "occurred_at": "2098-06-10T10:00:00-04:00",
        "type": "Desregulación Emocional",
        "suspected_trigger_text": "Cambio inesperado con mucho ruido.",
        "strategy_applied": "Acompañamiento sin apoyo específico",
        "strategy_result": "Regulación Parcial",
        "reported_by_type": "FAMILY",
    }
    event_ids = []
    try:
        for intensity, client_id in zip(
            ("Nivel 3 (Desregulación alta)", "Severa (8-10)"), client_ids
        ):
            response = client.post(
                "/cases/PAC-001/dysregulations",
                json={**base, "intensity": intensity, "client_event_id": client_id},
            )
            assert response.status_code == 201
            assert response.json()["event"]["severity_level"] == 3
            event_ids.append(response.json()["event"]["id"])

        by_frontend_value = client.get(
            "/cases/PAC-001/dysregulations",
            params={
                "from": "2098-06-10",
                "to": "2098-06-10",
                "intensity": "Nivel 3 (Desregulación alta)",
            },
        )
        assert by_frontend_value.status_code == 200
        assert by_frontend_value.json()["total"] == 2
        assert {item["severity_level"] for item in by_frontend_value.json()["items"]} == {3}

        by_normalized_level = client.get(
            "/cases/PAC-001/dysregulations",
            params={"from": "2098-06-10", "to": "2098-06-10", "severity_level": 3},
        )
        assert by_normalized_level.status_code == 200
        assert by_normalized_level.json()["total"] == 2

        conflict = client.get(
            "/cases/PAC-001/dysregulations",
            params={"intensity": "Nivel 4 (Crisis / riesgo de seguridad)", "severity_level": 2},
        )
        assert conflict.status_code == 422
    finally:
        if event_ids:
            with SessionLocal.begin() as db:
                db.execute(delete(DysregulationEvent).where(DysregulationEvent.id_evento.in_(event_ids)))


def test_change_explanation_endpoint_handles_single_and_multiple_predictions():
    client = TestClient(app)
    with SessionLocal() as db:
        before_ids = set(db.scalars(select(Prediction.id).where(Prediction.case_id == "PAC-002")).all())
    created_ids = set()
    try:
        first = client.post("/cases/PAC-002/predict", json={"cutoff": "2026-08-24"})
        assert first.status_code == 200
        single = client.get("/cases/PAC-002/predictions/latest/change-explanation")
        assert single.status_code == 200
        assert single.json()["comparison_supported"] is False
        assert single.json()["reason"] == "NO_PREVIOUS_PREDICTION"

        second = client.post("/cases/PAC-002/predict", json={"cutoff": "2026-08-25T14:30:00-04:00"})
        assert second.status_code == 200
        comparison = client.get("/cases/PAC-002/predictions/latest/change-explanation")
        assert comparison.status_code == 200
        assert comparison.json()["comparison_supported"] is True
        assert comparison.json()["risk_change"]["direction"] in {"INCREASE", "DECREASE", "STABLE"}
    finally:
        with SessionLocal() as db:
            created_ids = set(db.scalars(select(Prediction.id).where(Prediction.case_id == "PAC-002")).all()) - before_ids
        if created_ids:
            with SessionLocal.begin() as db:
                db.execute(delete(Prediction).where(Prediction.id.in_(created_ids)))


def test_dysregulation_then_predict_exposes_the_new_prediction():
    client = TestClient(app)
    client_event_id = f"test-cycle-{uuid4()}"
    event_id = None
    prediction_id = None
    payload = {
        "occurred_at": "2099-09-15T23:30:00-03:00",
        "type": "Crisis sensorial",
        "intensity": "Nivel 3 (Desregulación alta)",
        "strategy_applied": "No informado",
        "strategy_result": "No informado",
        "reported_by_type": "FAMILY",
        "client_event_id": client_event_id,
    }
    try:
        created = client.post("/cases/PAC-001/dysregulations", json=payload)
        assert created.status_code == 201
        event_id = created.json()["event"]["id"]

        prediction = client.post("/cases/PAC-001/predict", json={"cutoff": "2099-09-15"})
        assert prediction.status_code == 200
        prediction_id = prediction.json()["prediction_id"]
        assert prediction.json()["cutoff"] == "2099-09-15"

        latest = client.get("/cases/PAC-001/predictions/latest")
        assert latest.status_code == 200
        assert latest.json()["prediction_id"] == prediction_id
    finally:
        with SessionLocal.begin() as db:
            if prediction_id:
                db.execute(delete(Prediction).where(Prediction.id == prediction_id))
            if event_id:
                db.execute(delete(DysregulationEvent).where(DysregulationEvent.id_evento == event_id))

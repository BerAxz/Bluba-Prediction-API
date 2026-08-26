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
        "intensity": "Alta",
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
        assert body["trigger_report"]["raw_text"] == payload["suspected_trigger_text"]
        assert {item["tag"] for item in body["trigger_report"]["tags"]} >= {"NOISE", "AUDITORY"}

        duplicate = client.post("/cases/PAC-001/dysregulations", json=payload)
        assert duplicate.status_code == 201
        assert duplicate.json()["event"]["id"] == event_id

        history = client.get("/cases/PAC-001/dysregulations?from=2099-08-25&to=2099-08-25")
        assert history.status_code == 200
        assert history.json()["total"] == 1
        assert history.json()["items"][0]["event_id"] == event_id
        assert "NOISE" in history.json()["items"][0]["suspected_trigger"]["tags"]

        detail = client.get(f"/cases/PAC-001/dysregulations/{event_id}")
        assert detail.status_code == 200
        assert detail.json()["strategy"]["result"] == "Regulación Exitosa"

        wrong_case = client.get(f"/cases/PAC-002/dysregulations/{event_id}")
        assert wrong_case.status_code == 404
    finally:
        if event_id:
            with SessionLocal.begin() as db:
                db.execute(delete(DysregulationEvent).where(DysregulationEvent.id_evento == event_id))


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

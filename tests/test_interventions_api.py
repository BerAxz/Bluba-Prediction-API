from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.main import app
from app.models import InterventionRecord


CLIENT_ID = "test-intervention-statistical-001"


def test_intervention_outcome_is_recorded_idempotently_and_reported_descriptively():
    client = TestClient(app)
    body = {
        "occurred_at": "2026-08-25T14:00:00-04:00",
        "intervention_type": "SENSORY_BREAK",
        "description": "Pausa en espacio tranquilo",
        "adherence": "APPLIED",
        "client_intervention_id": CLIENT_ID,
    }
    try:
        created = client.post("/cases/PAC-001/interventions", json=body)
        assert created.status_code == 201
        intervention_id = created.json()["id"]

        duplicate = client.post("/cases/PAC-001/interventions", json=body)
        assert duplicate.status_code == 201
        assert duplicate.json()["id"] == intervention_id
        conflict = client.post(
            "/cases/PAC-001/interventions",
            json={**body, "description": "Otra descripción"},
        )
        assert conflict.status_code == 409

        outcome = {
            "outcome_observed_at": "2026-08-25T14:30:00-04:00",
            "outcome": "REGULATED",
            "notes": "Recuperó regulación en 30 minutos",
        }
        updated = client.patch(f"/cases/PAC-001/interventions/{intervention_id}/outcome", json=outcome)
        assert updated.status_code == 200
        assert updated.json()["outcome"] == "REGULATED"
        assert client.patch(f"/cases/PAC-001/interventions/{intervention_id}/outcome", json=outcome).status_code == 200

        changed = dict(outcome, outcome="WORSENED")
        assert client.patch(f"/cases/PAC-001/interventions/{intervention_id}/outcome", json=changed).status_code == 409

        history = client.get("/cases/PAC-001/interventions")
        assert history.status_code == 200
        assert any(item["client_intervention_id"] == CLIENT_ID for item in history.json())

        effectiveness = client.get("/cases/PAC-001/interventions/effectiveness")
        assert effectiveness.status_code == 200
        assert effectiveness.json()["causal_effect_estimated"] is False
        assert effectiveness.json()["reason"] == "DESCRIPTIVE_ONLY_NO_CONTROL_GROUP"
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(InterventionRecord).where(InterventionRecord.client_intervention_id == CLIENT_ID))

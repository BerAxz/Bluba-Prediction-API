from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.cli.__main__ import import_data
from app.db.session import SessionLocal
from app.main import app
from app.models import AdaptiveResponse, DailyFollowup, DysregulationEvent, Prediction
from app.services.timezone import local_day_bounds


def test_local_2330_event_is_stored_utc_and_filtered_by_local_day():
    client = TestClient(app)
    zone = ZoneInfo("America/Santiago")
    local_value = datetime(2097, 1, 15, 23, 30, tzinfo=zone)
    client_event_id = f"timezone-{uuid4()}"
    event_id = None
    payload = {
        "occurred_at": local_value.isoformat(),
        "type": "Desregulación emocional",
        "intensity": "Nivel 2 (Desregulación moderada)",
        "strategy_applied": "No informado",
        "strategy_result": "No informado",
        "reported_by_type": "FAMILY",
        "client_event_id": client_event_id,
    }
    try:
        created = client.post("/cases/PAC-001/dysregulations", json=payload)
        assert created.status_code == 201
        event_id = created.json()["event"]["id"]
        expected_utc = local_value.astimezone(UTC)
        assert created.json()["event"]["occurred_at"].endswith("Z")
        assert datetime.fromisoformat(created.json()["event"]["occurred_at"].replace("Z", "+00:00")) == expected_utc

        same_local_day = client.get(
            "/cases/PAC-001/dysregulations",
            params={"from": "2097-01-15", "to": "2097-01-15"},
        )
        next_local_day = client.get(
            "/cases/PAC-001/dysregulations",
            params={"from": "2097-01-16", "to": "2097-01-16"},
        )
        assert same_local_day.json()["total"] == 1
        assert next_local_day.json()["total"] == 0
    finally:
        if event_id:
            with SessionLocal.begin() as db:
                db.execute(delete(DysregulationEvent).where(DysregulationEvent.id_evento == event_id))


def test_csv_event_timestamps_are_interpreted_in_chile_timezone():
    import_data(Path("data"))
    with SessionLocal() as db:
        event = db.scalar(select(DysregulationEvent).where(DysregulationEvent.id_evento == "EVT-001"))
        assert event is not None
        expected = datetime(2026, 7, 3, 16, 30, tzinfo=ZoneInfo("America/Santiago"))
        assert event.fecha_hora == expected.astimezone(UTC).replace(tzinfo=None)


def test_chile_calendar_bounds_keep_daylight_saving_transition_hours():
    durations = {
        local_day_bounds(day)[1] - local_day_bounds(day)[0]
        for day in (date(2026, 4, 4), date(2026, 9, 6))
    }
    assert timedelta(hours=23) in durations
    assert timedelta(hours=25) in durations


def test_prediction_id_is_exposed_and_day_comparison_ignores_same_cutoff_pair():
    client = TestClient(app)
    first = client.post("/cases/PAC-002/predict", json={"cutoff": "2097-02-10"})
    second = client.post("/cases/PAC-002/predict", json={"cutoff": "2097-02-10"})
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["prediction_id"] != second.json()["prediction_id"]
    assert first.json()["cutoff"] == second.json()["cutoff"] == "2097-02-10"

    comparison = client.get("/cases/PAC-002/predictions/latest/change-explanation")
    assert comparison.status_code == 200
    assert comparison.json()["current_prediction"]["id"] == second.json()["prediction_id"]
    assert comparison.json()["comparison_supported"] is False
    assert comparison.json()["reason"] == "NO_PREVIOUS_PREDICTION"

    with SessionLocal.begin() as db:
        db.execute(delete(Prediction).where(Prediction.id.in_([first.json()["prediction_id"], second.json()["prediction_id"]])))


def test_adaptive_client_response_id_cannot_move_between_cases():
    client = TestClient(app)
    client_response_id = f"cross-case-{uuid4()}"
    case_id = "PAC-001"
    other_id = "PAC-002"
    observed_at = datetime(2097, 3, 1, 9, 0, tzinfo=ZoneInfo("America/Santiago"))
    body = {
        "question_id": f"{case_id}:sleep_quality",
        "feature_name": "sleep_quality",
        "raw_answer": "RESTFUL",
        "observed_at": observed_at.isoformat(),
        "client_response_id": client_response_id,
    }
    first = client.post(f"/cases/{case_id}/adaptive-responses", json=body)
    assert first.status_code == 201
    moved = client.post(
        f"/cases/{other_id}/adaptive-responses",
        json={**body, "question_id": f"{other_id}:sleep_quality"},
    )
    assert moved.status_code == 409

    response_id = first.json()["response"]["id"]
    prediction_ids = {
        first.json()["prediction_before"]["prediction_id"],
        first.json()["prediction_after"]["prediction_id"],
    }
    with SessionLocal.begin() as db:
        db.execute(delete(Prediction).where(Prediction.id.in_(prediction_ids)))
        db.execute(delete(AdaptiveResponse).where(AdaptiveResponse.id == response_id))
        db.execute(
            delete(DailyFollowup).where(
                DailyFollowup.id_registro_diario == f"{case_id}-ADAPT-{response_id}"
            )
        )

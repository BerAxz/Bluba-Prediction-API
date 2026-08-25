from datetime import date

from fastapi.testclient import TestClient

from app.main import app
from app.repositories.cases import get_case
from app.db.session import SessionLocal
from app.services.feature_builder import FeatureBuilder


def test_features_use_only_data_at_cutoff():
    with SessionLocal() as db:
        case = get_case(db, "PAC-001")
        early = FeatureBuilder().build(case, date(2026, 7, 2))
        late = FeatureBuilder().build(case, date(2026, 7, 31))

    early_features = early["features"]
    assert early_features["sleep_quality_latest"] == "Interrumpido"
    assert early_features["latest_session_initial_alert"] == "Óptimo (Regulado)"
    assert early_features["dysregulations_last_3_days"] is None
    assert early_features["dysregulations_last_3_days_is_missing"] is True
    assert early_features["days_since_last_dysregulation"] is None
    assert early_features["profile_signal_match"] == "__MISSING__"

    # Later events and daily values must not alter the point-in-time vector.
    assert late["features"]["sleep_quality_latest"] != early_features["sleep_quality_latest"]
    assert early["cutoff"] == date(2026, 7, 2)


def test_missing_categorical_values_are_explicit():
    with SessionLocal() as db:
        case = get_case(db, "PAC-001")
        features = FeatureBuilder().build(case, date(2025, 1, 1))["features"]
    assert features["sleep_quality_latest"] == "__MISSING__"
    assert features["sleep_quality_latest_is_missing"] is True
    assert features["regulation_trend_3_days"] == "__MISSING__"
    assert features["regulation_trend_3_days_is_missing"] is True
    assert features["days_since_last_dysregulation"] is None
    assert features["days_since_last_dysregulation_is_missing"] is True


def test_features_endpoint():
    response = TestClient(app).get("/cases/PAC-001/features?cutoff=2026-07-02")
    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == "PAC-001"
    assert payload["cutoff"] == "2026-07-02"
    assert payload["features"]["latest_session_final_alert"] == "Óptimo (Regulado)"

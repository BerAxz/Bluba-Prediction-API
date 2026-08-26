from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.main import app
from app.models import AdaptiveResponse, Case, DailyFollowup, DataOrigin
from app.prediction.adaptive_question import AdaptiveQuestionService
from app.prediction.confidence import ConfidenceService
from app.prediction.risk_model import load_model
from app.prediction.training import train_model
from app.repositories.cases import get_case
from app.services.feature_builder import FeatureBuilder
from app.synthetic.service import clear_synthetic, generate_synthetic


def _missing_sleep_case(db):
    return db.scalar(
        select(Case)
        .join(DailyFollowup, DailyFollowup.id_caso == Case.id_caso)
        .where(Case.data_origin == DataOrigin.SYNTHETIC, DailyFollowup.calidad_sueno.is_(None))
        .order_by(Case.id_caso, DailyFollowup.fecha)
    )


def test_confidence_components_and_monotonic_coverage(tmp_path):
    generate_synthetic(12, 20, 61)
    try:
        with SessionLocal() as db:
            train_model(db, "SYNTHETIC", seed=61, artifacts_dir=tmp_path)
            model = load_model(tmp_path / "model.joblib")
            case = _missing_sleep_case(db)
            cutoff = max(record.fecha for record in case.daily_followups)
            features = FeatureBuilder().build(case, cutoff)["features"]
            complete = dict(features)
            one_missing = dict(features)
            three_missing = dict(features)
            for name in ("sleep_quality_latest", "wake_state_latest", "regulation_latest"):
                complete[name] = "observed"
                complete[f"{name}_is_missing"] = False
            one_missing["sleep_quality_latest"] = "__MISSING__"
            one_missing["sleep_quality_latest_is_missing"] = True
            for name in ("sleep_quality_latest", "wake_state_latest", "regulation_latest"):
                three_missing[name] = "__MISSING__"
                three_missing[f"{name}_is_missing"] = True
            service = ConfidenceService()
            a = service.calculate(model, case, cutoff, complete)
            b = service.calculate(model, case, cutoff, one_missing)
            c = service.calculate(model, case, cutoff, three_missing)
            assert a.confidence > b.confidence > c.confidence
            assert a.components.keys() == {
                "data_coverage", "recency", "history_depth",
                "model_stability", "effective_sample_size",
            }
            assert a.data_coverage > b.data_coverage > c.data_coverage
            assert a.recency == b.recency == c.recency
            assert a.history_depth == b.history_depth == c.history_depth
            assert any(item["feature"] == "sleep_quality" for item in c.missing_features)
    finally:
        clear_synthetic()


def test_adaptive_question_uses_contrafactual_range_without_persisting(tmp_path):
    generate_synthetic(12, 20, 62)
    try:
        with SessionLocal() as db:
            train_model(db, "SYNTHETIC", seed=62, artifacts_dir=tmp_path)
            model = load_model(tmp_path / "model.joblib")
            case = _missing_sleep_case(db)
            cutoff = max(record.fecha for record in case.daily_followups)
            features = FeatureBuilder().build(case, cutoff)["features"]
            result = AdaptiveQuestionService().recommend(model, case, cutoff, features)
            assert result["needs_more_information"] is True
            assert result["feature"] in AdaptiveQuestionService.QUESTIONS
            assert result["information_value"] > 0
            assert result["possible_risk_range"]["max"] >= result["possible_risk_range"]["min"]
            assert db.scalar(select(func.count()).select_from(AdaptiveResponse).where(AdaptiveResponse.case_id == case.id_caso)) == 0
    finally:
        clear_synthetic()


def test_adaptive_response_persistence_temporal_visibility_idempotency_and_validation():
    generate_synthetic(12, 20, 63)
    try:
        with SessionLocal() as db:
            candidate = next(case for case in db.scalars(select(Case).where(Case.data_origin == DataOrigin.SYNTHETIC)).all() if case.daily_followups and case.daily_followups[-1].calidad_sueno is None)
            case_id = candidate.id_caso
            observed_date = datetime.now().date()
            for record in candidate.daily_followups:
                record.calidad_sueno = None
            db.commit()
        observed = datetime.combine(observed_date, datetime.min.time()).replace(hour=9)
        with SessionLocal() as db:
            existing_features = FeatureBuilder().build(get_case(db, case_id), observed_date - timedelta(days=1))["features"]
            existing = existing_features["sleep_quality_latest"]
        raw_answer = "RESTFUL" if existing == "Interrumpido" else "INTERRUPTED"
        expected_value = "Reparador" if raw_answer == "RESTFUL" else "Interrumpido"
        body = {
            "question_id": f"{case_id}:sleep_quality",
            "feature_name": "sleep_quality",
            "raw_answer": raw_answer,
            "observed_at": observed.isoformat(),
            "client_response_id": "permanent-e2e-response-63",
        }
        client = TestClient(app)
        response = client.post(f"/cases/{case_id}/adaptive-responses", json=body)
        assert response.status_code == 201
        payload = response.json()
        assert payload["response"]["normalized_value"] == expected_value
        assert payload["prediction_after"]["confidence"] >= payload["prediction_before"]["confidence"]
        duplicate = client.post(f"/cases/{case_id}/adaptive-responses", json=body)
        assert duplicate.status_code == 201
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(AdaptiveResponse).where(AdaptiveResponse.client_response_id == body["client_response_id"])) == 1
            stored = get_case(db, case_id)
            before = FeatureBuilder().build(stored, observed_date - timedelta(days=1))["features"]
            after = FeatureBuilder().build(stored, max(observed_date, datetime.now(UTC).date()))["features"]
            assert before["sleep_quality_latest"] == existing
            assert after["sleep_quality_latest"] == expected_value
            assert payload["prediction_after"]["components"]["data_coverage"] > payload["prediction_before"]["components"]["data_coverage"]
        invalid = dict(body, client_response_id="invalid-response-63", raw_answer="banana")
        assert client.post(f"/cases/{case_id}/adaptive-responses", json=invalid).status_code == 422
        invalid_date = dict(body, client_response_id="invalid-date-63", observed_at="not-a-date")
        assert client.post(f"/cases/{case_id}/adaptive-responses", json=invalid_date).status_code == 422
    finally:
        clear_synthetic()

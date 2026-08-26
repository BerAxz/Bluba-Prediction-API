from datetime import date

from sqlalchemy import func, select
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.models import Case, DataOrigin, Prediction
from app.prediction.risk_model import FEATURE_NAMES, LogisticRiskModel, RuleBasedRiskModel
from app.prediction.service import predict_case
from app.prediction.explanation import PredictionExplanationService
from app.prediction.confidence import ConfidenceService
from app.prediction.training import build_training_set, train_model
from app.repositories.cases import get_case
from app.services.feature_builder import FeatureBuilder
from app.synthetic.service import clear_synthetic, generate_synthetic


def test_logistic_model_uses_pipeline_and_balanced_weights():
    model = LogisticRiskModel().fit(
        [{"sleep_quality_latest": "Reparador"}, {"sleep_quality_latest": "Interrumpido"}], [0, 1]
    )
    assert model.pipeline.named_steps["one_hot"].__class__.__name__ == "OneHotEncoder"
    assert model.pipeline.named_steps["classifier"].class_weight == "balanced"
    assert 0 <= model.predict_probability({"sleep_quality_latest": "Interrumpido"}) <= 1
    assert 0 <= RuleBasedRiskModel().predict_probability({}) <= 1


def test_tag_features_are_part_of_the_model_contract_and_are_encoded():
    tag_features = {
        "historical_trigger_noise_count": 1,
        "historical_trigger_transition_count": 0,
        "historical_trigger_auditory_count": 1,
        "sensory_trigger_history_match": True,
    }
    model = LogisticRiskModel().fit(
        [
            {**tag_features, "historical_trigger_noise_count": 0, "historical_trigger_auditory_count": 0, "sensory_trigger_history_match": False},
            tag_features,
        ],
        [0, 1],
    )

    assert set(tag_features) <= set(FEATURE_NAMES)
    encoded_features = model.pipeline.named_steps["one_hot"].feature_names_in_
    assert set(tag_features) <= set(encoded_features)
    assert 0 <= model.predict_probability(tag_features) <= 1


def test_training_labels_next_day_and_features_stop_at_cutoff():
    generate_synthetic(4, 12, 13)
    try:
        with SessionLocal() as db:
            rows, labels = build_training_set(db, "SYNTHETIC")
            assert len(rows) == 4 * 11
            assert len(rows) == len(labels)
            assert set(labels) == {0, 1}
            # Future targets are labels only; they are absent from the feature contract.
            assert all("latent_risk_probability" not in row for row in rows)
    finally:
        clear_synthetic()


def test_training_metadata_and_prediction_persistence(tmp_path):
    generate_synthetic(12, 20, 21)
    try:
        with SessionLocal() as db:
            metadata = train_model(db, "SYNTHETIC", seed=21, artifacts_dir=tmp_path)
            case = db.scalar(select(Case).where(Case.data_origin == DataOrigin.SYNTHETIC).order_by(Case.id_caso))
            result = predict_case(db, case, date(2026, 1, 5), tmp_path)
            db.commit()
            assert metadata["training_source"] == "SYNTHETIC"
            assert metadata["version"] == "logistic-risk-v4-statistical"
            assert set(metadata["tag_features"]) <= set(metadata["features"])
            assert "with_tags" in metadata["validation"]
            assert "without_tags" in metadata["validation"]
            assert metadata["case_split"]["overlap"] == 0
            assert "alert_threshold" in metadata
            assert "training_data_audit" in metadata
            assert metadata["clinical_validation"] is False
            assert result["training_source"] == "SYNTHETIC"
            assert 0 <= result["confidence"] <= 1
            assert result["risk_level"] in {"LOW", "MODERATE", "HIGH"}
            assert result["wallet_score"] == round(100 * (1 - result["risk_probability"]))
            assert db.scalar(select(func.count()).select_from(Prediction).where(Prediction.case_id == case.id_caso)) == 1
            factors = PredictionExplanationService().explain(__import__("joblib").load(tmp_path / "model.joblib"), __import__("app.services.feature_builder", fromlist=["FeatureBuilder"]).FeatureBuilder().build(case, date(2026, 1, 5))["features"])
            assert factors
            assert abs(sum(item["relative_contribution"] for item in factors) - 1) < 0.001
            assert {item["direction"] for item in factors} <= {"INCREASE", "DECREASE"}
            db.commit()
        response = TestClient(__import__("app.main", fromlist=["app"]).app).get(f"/cases/{case.id_caso}/predictions/latest/explanation")
        assert response.status_code == 200
        assert response.json()
    finally:
        clear_synthetic()


def test_confidence_decreases_with_missing_sleep_wake_and_regulation(tmp_path):
    generate_synthetic(12, 20, 31)
    try:
        with SessionLocal() as db:
            train_model(db, "SYNTHETIC", seed=31, artifacts_dir=tmp_path)
            model = __import__("joblib").load(tmp_path / "model.joblib")
            case = get_case(db, "PAC-001")
            cutoff = date(2026, 7, 31)
            builder = FeatureBuilder()
            full = builder.build(case, cutoff)["features"]
            sleep_missing = dict(full)
            sleep_missing["sleep_quality_latest"] = "__MISSING__"
            sleep_missing["sleep_quality_latest_is_missing"] = True
            three_missing = dict(sleep_missing)
            for name in ("wake_state_latest", "regulation_latest"):
                three_missing[name] = "__MISSING__"
                three_missing[f"{name}_is_missing"] = True
            service = ConfidenceService()
            all_data = service.calculate(model, case, cutoff, full)
            without_sleep = service.calculate(model, case, cutoff, sleep_missing)
            without_three = service.calculate(model, case, cutoff, three_missing)
            assert all_data.confidence > without_sleep.confidence > without_three.confidence
            assert {item["feature"] for item in without_three.missing_features} >= {"sleep_quality", "wake_state", "regulation"}
    finally:
        clear_synthetic()

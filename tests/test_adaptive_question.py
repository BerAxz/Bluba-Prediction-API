from datetime import date

from app.db.session import SessionLocal
from app.prediction.adaptive_question import AdaptiveQuestionService
from app.prediction.risk_model import load_model
from app.prediction.training import train_model
from app.repositories.cases import get_case
from app.services.feature_builder import FeatureBuilder
from app.services.adaptive_catalog import options_for
from app.synthetic.service import clear_synthetic, generate_synthetic


def test_adaptive_question_selects_only_highest_missing_feature(tmp_path):
    generate_synthetic(12, 20, 51)
    try:
        with SessionLocal() as db:
            train_model(db, "SYNTHETIC", seed=51, artifacts_dir=tmp_path)
            model = load_model(tmp_path / "model.joblib")
            case = get_case(db, "PAC-001")
            cutoff = date(2026, 7, 31)
            features = FeatureBuilder().build(case, cutoff)["features"]
            features["sleep_quality_latest"] = "__MISSING__"
            features["sleep_quality_latest_is_missing"] = True
            features["wake_state_latest"] = "__MISSING__"
            features["wake_state_latest_is_missing"] = True
            result = AdaptiveQuestionService().recommend(model, case, cutoff, features)
            assert result["needs_more_information"] is True
            assert result["feature"] in {"sleep_quality", "wake_state"}
            assert result["question"].startswith("¿")
            assert result["importance"] > 0
            assert [option["label"] for option in result["options"]] == [
                option.label for option in options_for(result["feature"])
            ]
    finally:
        clear_synthetic()


def test_adaptive_question_returns_false_when_complete_or_low_value(tmp_path):
    generate_synthetic(12, 20, 52)
    try:
        with SessionLocal() as db:
            train_model(db, "SYNTHETIC", seed=52, artifacts_dir=tmp_path)
            model = load_model(tmp_path / "model.joblib")
            case = get_case(db, "PAC-001")
            features = FeatureBuilder().build(case, date(2026, 7, 31))["features"]
            result = AdaptiveQuestionService().recommend(model, case, date(2026, 7, 31), features)
            assert result == {"needs_more_information": False, "feature": None, "importance": 0.0, "question": None, "reason": None, "options": []}
    finally:
        clear_synthetic()


def test_adaptive_question_detects_old_information(tmp_path):
    generate_synthetic(12, 20, 53)
    try:
        with SessionLocal() as db:
            train_model(db, "SYNTHETIC", seed=53, artifacts_dir=tmp_path)
            model = load_model(tmp_path / "model.joblib")
            case = get_case(db, "PAC-001")
            cutoff = date(2026, 8, 10)
            features = FeatureBuilder().build(case, cutoff)["features"]
            result = AdaptiveQuestionService().recommend(model, case, cutoff, features)
            assert result["needs_more_information"] is True
            assert result["feature"] in AdaptiveQuestionService.QUESTIONS
            assert "antiguo" in result["reason"]
    finally:
        clear_synthetic()

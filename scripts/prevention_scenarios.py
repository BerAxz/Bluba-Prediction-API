from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

# Validation must never spend API credits or make scenario output depend on an
# external text service.
os.environ["OPENAI_ENABLED"] = "false"

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.db.session import SessionLocal
from app.models import Case, DataOrigin, Prediction
from app.nlp.services import KeywordTextSignalExtractor
from app.prediction.adaptive_question import AdaptiveQuestionService
from app.prediction.risk_change import RiskChangeExplanationService
from app.prediction.risk_model import load_model
from app.prediction.service import predict_case
from app.prediction.training import train_model
from app.repositories.cases import get_case
from app.services.feature_builder import FeatureBuilder
from app.services.strategy import StrategyService
from app.synthetic.service import clear_synthetic, generate_synthetic


SEED = 84
CASES = 16
DAYS = 30
SCENARIOS = {
    "SYN-00002": "RECOVERY",
    "SYN-00003": "SUDDEN_TRIGGER",
    "SYN-00004": "PROGRESSIVE_LOAD",
    "SYN-00010": "STABLE_SPARSE_DATA",
}
TAG_COUNT_FEATURES = (
    "historical_trigger_noise_count",
    "historical_trigger_transition_count",
    "historical_trigger_auditory_count",
)


def _direction(first: float, last: float, tolerance: float = 0.0001) -> str:
    if last > first + tolerance:
        return "INCREASE"
    if last < first - tolerance:
        return "DECREASE"
    return "STABLE"


def run_prevention_scenarios() -> dict:
    with SessionLocal() as db:
        existing = db.scalar(
            select(func.count()).select_from(Case).where(Case.data_origin == DataOrigin.SYNTHETIC)
        ) or 0
    if existing:
        raise RuntimeError("La validación requiere una base sin casos SYNTHETIC existentes")

    generate_synthetic(CASES, DAYS, SEED)
    try:
        with TemporaryDirectory(prefix="bluba-prevention-") as directory:
            artifacts_dir = Path(directory)
            with SessionLocal() as db:
                metadata = train_model(db, "SYNTHETIC", seed=SEED, artifacts_dir=artifacts_dir)
                model = load_model(artifacts_dir / "model.joblib")
                scenario_results = []
                prediction_ids: set[int] = set()

                for case_id, scenario in SCENARIOS.items():
                    case = get_case(db, case_id)
                    if case is None:
                        raise AssertionError(f"No se generó el caso esperado: {case_id}")
                    ordered_daily = sorted(case.daily_followups, key=lambda item: item.fecha)
                    cutoffs = [ordered_daily[index].fecha for index in (9, 19, 29)]
                    iterations = []
                    historical_tag_counts = []

                    for number, cutoff in enumerate(cutoffs, start=1):
                        case = get_case(db, case_id)
                        features = FeatureBuilder().build(case, cutoff)["features"]
                        prediction = predict_case(db, case, cutoff, artifacts_dir)
                        db.commit()
                        prediction_ids.add(prediction["prediction_id"])
                        latent = next(
                            record.latent_risk_probability
                            for record in case.daily_followups
                            if record.fecha == cutoff
                        )
                        tag_counts = {name: features[name] for name in TAG_COUNT_FEATURES}
                        historical_tag_counts.append(tag_counts)
                        iterations.append({
                            "iteration": number,
                            "cutoff": cutoff.isoformat(),
                            "latent_scenario_risk": round(float(latent), 4),
                            "predicted_risk": prediction["risk_probability"],
                            "risk_level": prediction["risk_level"],
                            "confidence": prediction["confidence"],
                            "wallet_score": prediction["wallet_score"],
                            "missing_features": len(prediction["missing_features"]),
                            "historical_tag_counts": tag_counts,
                        })

                    predictions = db.scalars(
                        select(Prediction)
                        .options(selectinload(Prediction.factors))
                        .where(Prediction.case_id == case_id)
                        .order_by(Prediction.prediction_time.desc(), Prediction.id.desc())
                    ).all()
                    change = RiskChangeExplanationService().compare(predictions[1], predictions[0])
                    case = get_case(db, case_id)
                    final_features = FeatureBuilder().build(case, cutoffs[-1])["features"]
                    question = AdaptiveQuestionService().recommend(model, case, cutoffs[-1], final_features)
                    strategies = StrategyService(KeywordTextSignalExtractor()).recommend(
                        case, cutoffs[-1], final_features
                    )
                    latent_direction = _direction(
                        iterations[0]["latent_scenario_risk"], iterations[-1]["latent_scenario_risk"]
                    )
                    model_direction = _direction(
                        iterations[0]["predicted_risk"], iterations[-1]["predicted_risk"]
                    )
                    scenario_results.append({
                        "case_id": case_id,
                        "scenario": scenario,
                        "iterations": iterations,
                        "latent_direction": latent_direction,
                        "model_direction": model_direction,
                        "direction_matches_scenario": latent_direction == model_direction,
                        "latest_change_supported": change["comparison_supported"],
                        "latest_change": change["risk_change"],
                        "explanation_factors": len(predictions[0].factors),
                        "top_factor": predictions[0].factors[0].feature if predictions[0].factors else None,
                        "needs_more_information": question["needs_more_information"],
                        "adaptive_feature": question.get("feature"),
                        "similar_previous_events": strategies["similar_previous_events"],
                        "recommended_strategies": len(strategies["strategies"]),
                        "tag_counts_are_monotonic": all(
                            historical_tag_counts[index][feature] <= historical_tag_counts[index + 1][feature]
                            for index in range(len(historical_tag_counts) - 1)
                            for feature in TAG_COUNT_FEATURES
                        ),
                    })

                stored_predictions = db.scalar(
                    select(func.count()).select_from(Prediction).where(Prediction.id.in_(prediction_ids))
                ) or 0
                checks = {
                    "users_tested": len(scenario_results),
                    "iterations_per_user": 3,
                    "predictions_created": len(prediction_ids),
                    "predictions_persisted": stored_predictions,
                    "all_probabilities_in_range": all(
                        0 <= item["predicted_risk"] <= 1
                        for scenario in scenario_results
                        for item in scenario["iterations"]
                    ),
                    "all_confidences_in_range": all(
                        0 <= item["confidence"] <= 1
                        for scenario in scenario_results
                        for item in scenario["iterations"]
                    ),
                    "all_wallet_scores_consistent": all(
                        item["wallet_score"] == round(100 * (1 - item["predicted_risk"]))
                        for scenario in scenario_results
                        for item in scenario["iterations"]
                    ),
                    "all_changes_comparable": all(
                        scenario["latest_change_supported"] for scenario in scenario_results
                    ),
                    "all_have_explanations": all(
                        scenario["explanation_factors"] > 0 for scenario in scenario_results
                    ),
                    "all_tag_counts_point_in_time": all(
                        scenario["tag_counts_are_monotonic"] for scenario in scenario_results
                    ),
                }
                return {
                    "configuration": {
                        "seed": SEED,
                        "generated_cases": CASES,
                        "days_per_case": DAYS,
                        "openai_enabled": False,
                        "model_version": metadata["version"],
                        "training_examples": metadata["number_examples"],
                        "positive_examples": metadata["positive_examples"],
                        "training_validation": metadata["validation"],
                    },
                    "checks": checks,
                    "scenarios": scenario_results,
                }
    finally:
        clear_synthetic()


if __name__ == "__main__":
    print(json.dumps(run_prevention_scenarios(), ensure_ascii=False, indent=2))

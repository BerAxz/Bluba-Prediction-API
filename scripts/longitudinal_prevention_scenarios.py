from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["OPENAI_ENABLED"] = "false"

from sklearn.metrics import accuracy_score, brier_score_loss, confusion_matrix, precision_score, roc_auc_score
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.db.session import SessionLocal
from app.models import Case, DataOrigin, Prediction
from app.nlp.services import KeywordTextSignalExtractor
from app.prediction.adaptive_question import AdaptiveQuestionService
from app.prediction.risk_change import RiskChangeExplanationService
from app.prediction.risk_model import FEATURE_NAMES, TAG_FEATURES, LogisticRiskModel, load_model, save_model
from app.prediction.service import predict_case
from app.prediction.training import _cases
from app.repositories.cases import get_case
from app.services.feature_builder import FeatureBuilder
from app.services.strategy import StrategyService
from app.synthetic.service import clear_synthetic, generate_synthetic


SEED = 184
TOTAL_CASES = 32
TRAIN_CASES = 24
TEST_CASES = 8
DAYS = 180
MONTHLY_INDEXES = (29, 59, 89, 119, 149, 179)
SCENARIOS = {
    "SYN-00025": "PROGRESSIVE_LOAD",
    "SYN-00026": "SUDDEN_TRIGGER_SPARSE",
    "SYN-00028": "STABLE_COMPLETE",
    "SYN-00030": "RECOVERY_COMPLETE",
}


def _rows_for_cases(cases: list[Case]) -> tuple[list[dict], list[int]]:
    builder = FeatureBuilder()
    rows, labels = [], []
    for case in cases:
        observed_days = {record.fecha for record in case.daily_followups}
        event_days = {event.fecha_hora.date() for event in case.dysregulation_events}
        for cutoff in sorted(observed_days):
            if cutoff + timedelta(days=1) not in observed_days:
                continue
            rows.append(builder.build(case, cutoff)["features"])
            labels.append(int(cutoff + timedelta(days=1) in event_days))
    return rows, labels


def _ablate_tags(rows: list[dict]) -> list[dict]:
    result = []
    for row in rows:
        copy = dict(row)
        for feature in TAG_FEATURES:
            copy[feature] = None
            copy[f"{feature}_is_missing"] = True
        result.append(copy)
    return result


def _metrics(labels: list[int], probabilities: list[float]) -> dict:
    decisions = [int(value >= 0.5) for value in probabilities]
    tn, fp, fn, tp = confusion_matrix(labels, decisions, labels=[0, 1]).ravel()
    return {
        "examples": len(labels),
        "positives": sum(labels),
        "positive_rate": round(sum(labels) / len(labels), 6),
        "roc_auc": round(float(roc_auc_score(labels, probabilities)), 6),
        "accuracy": round(float(accuracy_score(labels, decisions)), 6),
        "sensitivity": round(tp / (tp + fn), 6) if tp + fn else None,
        "specificity": round(tn / (tn + fp), 6) if tn + fp else None,
        "precision": round(float(precision_score(labels, decisions, zero_division=0)), 6),
        "brier_score": round(float(brier_score_loss(labels, probabilities)), 6),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def _direction(first: float, last: float, tolerance: float = 0.0001) -> str:
    if last > first + tolerance:
        return "INCREASE"
    if last < first - tolerance:
        return "DECREASE"
    return "STABLE"


def run_longitudinal_scenarios() -> dict:
    with SessionLocal() as db:
        existing = db.scalar(
            select(func.count()).select_from(Case).where(Case.data_origin == DataOrigin.SYNTHETIC)
        ) or 0
    if existing:
        raise RuntimeError("La validación requiere una base sin casos SYNTHETIC existentes")

    generate_synthetic(TOTAL_CASES, DAYS, SEED)
    try:
        with TemporaryDirectory(prefix="bluba-longitudinal-") as directory:
            artifacts_dir = Path(directory)
            with SessionLocal() as db:
                cases = list(_cases(db, "SYNTHETIC"))
                train_cases = cases[:TRAIN_CASES]
                test_cases = cases[TRAIN_CASES:]
                train_ids = {case.id_caso for case in train_cases}
                test_ids = {case.id_caso for case in test_cases}
                if train_ids & test_ids:
                    raise AssertionError("Los niños de entrenamiento y prueba deben ser disjuntos")

                train_rows, train_labels = _rows_for_cases(train_cases)
                test_rows, test_labels = _rows_for_cases(test_cases)
                model = LogisticRiskModel().fit(train_rows, train_labels)
                model_without_tags = LogisticRiskModel().fit(_ablate_tags(train_rows), train_labels)
                probabilities = [model.predict_probability(row) for row in test_rows]
                probabilities_without_tags = [
                    model_without_tags.predict_probability(row) for row in _ablate_tags(test_rows)
                ]
                heldout_validation = {
                    "with_tags": _metrics(test_labels, probabilities),
                    "without_tags": _metrics(test_labels, probabilities_without_tags),
                }

                version = "logistic-risk-v3-tags-quality-longitudinal-eval"
                metadata = {
                    "version": version,
                    "training_source": "SYNTHETIC_CHILD_SPLIT",
                    "features": list(FEATURE_NAMES),
                    "number_examples": len(train_labels),
                    "positive_examples": sum(train_labels),
                    "clinical_validation": False,
                }
                save_model(model, artifacts_dir / "model.joblib")
                (artifacts_dir / "model_metadata.json").write_text(
                    json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                loaded_model = load_model(artifacts_dir / "model.joblib")
                scenario_results = []
                prediction_ids: set[int] = set()

                for case_id, scenario in SCENARIOS.items():
                    case = get_case(db, case_id)
                    ordered_daily = sorted(case.daily_followups, key=lambda item: item.fecha)
                    cutoffs = [ordered_daily[index].fecha for index in MONTHLY_INDEXES]
                    iterations = []
                    tag_history = []
                    for month, cutoff in enumerate(cutoffs, start=1):
                        case = get_case(db, case_id)
                        features = FeatureBuilder().build(case, cutoff)["features"]
                        result = predict_case(db, case, cutoff, artifacts_dir)
                        db.commit()
                        prediction_ids.add(result["prediction_id"])
                        latent = next(
                            record.latent_risk_probability for record in case.daily_followups if record.fecha == cutoff
                        )
                        tag_counts = {feature: features[feature] for feature in TAG_FEATURES[:3]}
                        tag_history.append(tag_counts)
                        iterations.append({
                            "month": month,
                            "cutoff": cutoff.isoformat(),
                            "latent_scenario_risk": round(float(latent), 4),
                            "predicted_risk": result["risk_probability"],
                            "risk_level": result["risk_level"],
                            "confidence": result["confidence"],
                            "history_depth": result["components"]["history_depth"],
                            "missing_features": len(result["missing_features"]),
                            "wallet_score": result["wallet_score"],
                            "historical_tag_counts": tag_counts,
                        })

                    stored = db.scalars(
                        select(Prediction)
                        .options(selectinload(Prediction.factors))
                        .where(Prediction.case_id == case_id)
                        .order_by(Prediction.prediction_time.desc(), Prediction.id.desc())
                    ).all()
                    change = RiskChangeExplanationService().compare(stored[1], stored[0])
                    case = get_case(db, case_id)
                    final_features = FeatureBuilder().build(case, cutoffs[-1])["features"]
                    question = AdaptiveQuestionService().recommend(loaded_model, case, cutoffs[-1], final_features)
                    strategies = StrategyService(KeywordTextSignalExtractor()).recommend(case, cutoffs[-1], final_features)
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
                        "confidence_change": round(iterations[-1]["confidence"] - iterations[0]["confidence"], 6),
                        "history_depth_increased": iterations[-1]["history_depth"] >= iterations[0]["history_depth"],
                        "latest_change": change["risk_change"],
                        "explanation_factors": len(stored[0].factors),
                        "top_factor": stored[0].factors[0].feature if stored[0].factors else None,
                        "needs_more_information": question["needs_more_information"],
                        "adaptive_feature": question.get("feature"),
                        "similar_previous_events": strategies["similar_previous_events"],
                        "recommended_strategies": len(strategies["strategies"]),
                        "tag_counts_are_monotonic": all(
                            tag_history[index][feature] <= tag_history[index + 1][feature]
                            for index in range(len(tag_history) - 1)
                            for feature in TAG_FEATURES[:3]
                        ),
                    })

                persisted = db.scalar(
                    select(func.count()).select_from(Prediction).where(Prediction.id.in_(prediction_ids))
                ) or 0
                return {
                    "configuration": {
                        "seed": SEED,
                        "days_per_child": DAYS,
                        "months_per_child": 6,
                        "total_children": TOTAL_CASES,
                        "training_children": len(train_ids),
                        "heldout_children": len(test_ids),
                        "selected_children": len(SCENARIOS),
                        "train_test_overlap": len(train_ids & test_ids),
                        "openai_enabled": False,
                        "model_version": version,
                        "training_examples": len(train_labels),
                        "training_positives": sum(train_labels),
                    },
                    "heldout_validation": heldout_validation,
                    "checks": {
                        "monthly_predictions_created": len(prediction_ids),
                        "monthly_predictions_persisted": persisted,
                        "all_probabilities_in_range": all(
                            0 <= item["predicted_risk"] <= 1
                            for scenario in scenario_results for item in scenario["iterations"]
                        ),
                        "all_confidences_in_range": all(
                            0 <= item["confidence"] <= 1
                            for scenario in scenario_results for item in scenario["iterations"]
                        ),
                        "all_history_depths_increased": all(
                            scenario["history_depth_increased"] for scenario in scenario_results
                        ),
                        "all_have_explanations": all(
                            scenario["explanation_factors"] > 0 for scenario in scenario_results
                        ),
                        "all_tag_counts_point_in_time": all(
                            scenario["tag_counts_are_monotonic"] for scenario in scenario_results
                        ),
                    },
                    "scenarios": scenario_results,
                }
    finally:
        clear_synthetic()


if __name__ == "__main__":
    print(json.dumps(run_longitudinal_scenarios(), ensure_ascii=False, indent=2))

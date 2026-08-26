"""Multi-seed, child-held-out validation of the statistical risk model."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
import json
import os
import random

os.environ["OPENAI_ENABLED"] = "false"

import numpy as np
from sklearn.metrics import brier_score_loss, confusion_matrix, roc_auc_score
from sqlalchemy import func, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Case, DataOrigin
from app.prediction.confidence import ConfidenceService
from app.prediction.risk_model import LogisticRiskModel
from app.prediction.training import _cases, optimize_alert_threshold
from app.services.feature_builder import FeatureBuilder
from app.synthetic.service import clear_synthetic, generate_synthetic


@dataclass(frozen=True)
class Example:
    case_id: str
    trajectory: str
    coverage: str
    cutoff: date
    features: dict
    label: int


def _examples(cases: list[Case]) -> list[Example]:
    builder = FeatureBuilder()
    result = []
    for case in cases:
        observed = {record.fecha for record in case.daily_followups}
        events = {event.fecha_hora.date() for event in case.dysregulation_events}
        for cutoff in sorted(observed):
            target_day = cutoff + timedelta(days=1)
            if target_day not in observed:
                continue
            result.append(Example(
                case_id=case.id_caso,
                trajectory=case.synthetic_trajectory or "UNKNOWN",
                coverage=case.synthetic_coverage_profile or "UNKNOWN",
                cutoff=cutoff,
                features=builder.build(case, cutoff)["features"],
                label=int(target_day in events),
            ))
    return result


def _ece(labels: list[int], probabilities: list[float], bins: int = 10) -> float:
    total = len(labels)
    error = 0.0
    for lower in np.linspace(0.0, 1.0, bins, endpoint=False):
        upper = lower + 1 / bins
        indexes = [
            index for index, value in enumerate(probabilities)
            if lower <= value < upper or (upper >= 1.0 and value == 1.0)
        ]
        if not indexes:
            continue
        observed = sum(labels[index] for index in indexes) / len(indexes)
        predicted = sum(probabilities[index] for index in indexes) / len(indexes)
        error += len(indexes) / total * abs(observed - predicted)
    return float(error)


def _metrics(labels: list[int], probabilities: list[float], threshold: float) -> dict:
    decisions = [int(value >= threshold) for value in probabilities]
    tn, fp, fn, tp = confusion_matrix(labels, decisions, labels=[0, 1]).ravel()
    return {
        "examples": len(labels),
        "positives": int(sum(labels)),
        "positive_rate": round(sum(labels) / len(labels), 6),
        "roc_auc": round(float(roc_auc_score(labels, probabilities)), 6) if len(set(labels)) == 2 else None,
        "brier_score": round(float(brier_score_loss(labels, probabilities)), 6),
        "expected_calibration_error": round(_ece(labels, probabilities), 6),
        "sensitivity": round(tp / (tp + fn), 6) if tp + fn else None,
        "specificity": round(tn / (tn + fp), 6) if tn + fp else None,
        "precision": round(tp / (tp + fp), 6) if tp + fp else None,
        "weighted_error_cost": round(
            fn * settings.prediction_false_negative_cost
            + fp * settings.prediction_false_positive_cost,
            6,
        ),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def _segments(examples: list[Example], probabilities: list[float], threshold: float, field: str) -> dict:
    result = {}
    values = sorted({getattr(item, field) for item in examples})
    for value in values:
        indexes = [index for index, item in enumerate(examples) if getattr(item, field) == value]
        result[value] = _metrics(
            [examples[index].label for index in indexes],
            [probabilities[index] for index in indexes],
            threshold,
        )
    return result


def _cluster_bootstrap_interval(
    examples: list[Example], probabilities: list[float], threshold: float, seed: int, estimators: int = 200
) -> dict:
    indexes_by_case = {
        case_id: [index for index, item in enumerate(examples) if item.case_id == case_id]
        for case_id in sorted({item.case_id for item in examples})
    }
    case_ids = list(indexes_by_case)
    rng = random.Random(seed)
    values = {"roc_auc": [], "brier_score": [], "sensitivity": [], "specificity": []}
    for _ in range(estimators):
        sampled = [rng.choice(case_ids) for _ in case_ids]
        indexes = [index for case_id in sampled for index in indexes_by_case[case_id]]
        labels = [examples[index].label for index in indexes]
        scores = [probabilities[index] for index in indexes]
        metrics = _metrics(labels, scores, threshold)
        for name in values:
            if metrics[name] is not None:
                values[name].append(metrics[name])
    return {
        name: {
            "lower": round(float(np.quantile(samples, 0.025)), 6),
            "upper": round(float(np.quantile(samples, 0.975)), 6),
            "replicates": len(samples),
        }
        for name, samples in values.items()
        if samples
    }


def _snapshot_confidence(model: LogisticRiskModel, cases: list[Case], days: int) -> dict:
    builder = FeatureBuilder()
    service = ConfidenceService()
    indexes = sorted({min(days - 1, value) for value in (29, 89, 179, 364, days - 1)})
    snapshots = []
    direction_matches = []
    for case in cases:
        daily = sorted(case.daily_followups, key=lambda item: item.fecha)
        case_snapshots = []
        for index in indexes:
            cutoff = daily[index].fecha
            features = builder.build(case, cutoff)["features"]
            probability = model.predict_probability(features)
            confidence = service.calculate(model, case, cutoff, features, probability)
            case_snapshots.append({
                "day": index + 1,
                "latent": float(daily[index].latent_risk_probability),
                "predicted": probability,
                "confidence": confidence.confidence,
                "history_depth": confidence.history_depth,
                "interval_width": confidence.interval_upper - confidence.interval_lower,
            })
        latent_change = case_snapshots[-1]["latent"] - case_snapshots[0]["latent"]
        predicted_change = case_snapshots[-1]["predicted"] - case_snapshots[0]["predicted"]
        direction_matches.append(
            abs(latent_change) < 0.03 and abs(predicted_change) < 0.10
            or latent_change >= 0.03 and predicted_change > 0
            or latent_change <= -0.03 and predicted_change < 0
        )
        snapshots.extend(case_snapshots)
    return {
        "snapshots": len(snapshots),
        "mean_confidence": round(float(np.mean([item["confidence"] for item in snapshots])), 6),
        "mean_interval_width": round(float(np.mean([item["interval_width"] for item in snapshots])), 6),
        "first_mean_history_depth": round(float(np.mean([
            item["history_depth"] for item in snapshots if item["day"] == indexes[0] + 1
        ])), 6),
        "last_mean_history_depth": round(float(np.mean([
            item["history_depth"] for item in snapshots if item["day"] == indexes[-1] + 1
        ])), 6),
        "direction_match_rate": round(sum(direction_matches) / len(direction_matches), 6),
    }


def run_iteration(seed: int, cases_count: int, days: int) -> dict:
    with SessionLocal() as db:
        existing = db.scalar(
            select(func.count()).select_from(Case).where(Case.data_origin == DataOrigin.SYNTHETIC)
        ) or 0
    if existing:
        raise RuntimeError("La iteración requiere una base sin casos SYNTHETIC existentes")

    generated = generate_synthetic(cases_count, days, seed)
    try:
        with SessionLocal() as db:
            cases = list(_cases(db, "SYNTHETIC"))
            ids = [case.id_caso for case in cases]
            random.Random(seed).shuffle(ids)
            development_size = round(cases_count * 0.625)
            calibration_size = round(cases_count * 0.1875)
            development_ids = set(ids[:development_size])
            calibration_ids = set(ids[development_size:development_size + calibration_size])
            test_ids = set(ids[development_size + calibration_size:])
            development_cases = [case for case in cases if case.id_caso in development_ids]
            calibration_cases = [case for case in cases if case.id_caso in calibration_ids]
            test_cases = [case for case in cases if case.id_caso in test_ids]
            development = _examples(development_cases)
            calibration = _examples(calibration_cases)
            test = _examples(test_cases)

            model = LogisticRiskModel().fit(
                [item.features for item in development], [item.label for item in development]
            )
            raw_calibration = [model.predict_raw_probability(item.features) for item in calibration]
            raw_test = [model.predict_raw_probability(item.features) for item in test]
            calibration_applied = model.calibrate(
                [item.features for item in calibration], [item.label for item in calibration]
            )
            bootstrap_estimators = model.fit_bootstrap(
                [item.features for item in development],
                [item.label for item in development],
                [item.case_id for item in development],
                estimators=settings.model_bootstrap_estimators,
                seed=seed,
            )
            calibrated_calibration = [model.predict_probability(item.features) for item in calibration]
            calibrated_test = [model.predict_probability(item.features) for item in test]
            threshold = optimize_alert_threshold(
                [item.label for item in calibration],
                calibrated_calibration,
                settings.prediction_false_negative_cost,
                settings.prediction_false_positive_cost,
            )
            selected_threshold = float(threshold["threshold"])
            raw_metrics = _metrics([item.label for item in test], raw_test, 0.5)
            default_metrics = _metrics([item.label for item in test], calibrated_test, 0.5)
            selected_metrics = _metrics([item.label for item in test], calibrated_test, selected_threshold)
            return {
                "seed": seed,
                "generated": generated,
                "split": {
                    "development_children": len(development_ids),
                    "calibration_children": len(calibration_ids),
                    "test_children": len(test_ids),
                    "overlap": len(development_ids & calibration_ids | development_ids & test_ids | calibration_ids & test_ids),
                    "development_examples": len(development),
                    "calibration_examples": len(calibration),
                    "test_examples": len(test),
                },
                "calibration": {
                    "applied": calibration_applied,
                    "positives": sum(item.label for item in calibration),
                    "negatives": len(calibration) - sum(item.label for item in calibration),
                    "slope": round(float(model.calibrator.coef_[0][0]), 6) if calibration_applied else None,
                    "raw_brier": round(float(brier_score_loss(
                        [item.label for item in calibration], raw_calibration
                    )), 6),
                    "calibrated_brier": round(float(brier_score_loss(
                        [item.label for item in calibration], calibrated_calibration
                    )), 6),
                },
                "bootstrap_estimators": bootstrap_estimators,
                "threshold": threshold,
                "test_raw": raw_metrics,
                "test_calibrated_default_threshold": default_metrics,
                "test_calibrated_selected_threshold": selected_metrics,
                "test_cluster_bootstrap_95": _cluster_bootstrap_interval(
                    test, calibrated_test, selected_threshold, seed + 10_000
                ),
                "by_trajectory": _segments(test, calibrated_test, selected_threshold, "trajectory"),
                "by_coverage": _segments(test, calibrated_test, selected_threshold, "coverage"),
                "longitudinal_snapshots": _snapshot_confidence(model, test_cases, days),
            }
    finally:
        clear_synthetic()


def run_multiseed(seeds: tuple[int, ...], cases_count: int = 48, days: int = 365) -> dict:
    iterations = [run_iteration(seed, cases_count, days) for seed in seeds]
    selected = [item["test_calibrated_selected_threshold"] for item in iterations]
    return {
        "configuration": {
            "seeds": list(seeds),
            "cases_per_seed": cases_count,
            "days_per_child": days,
            "openai_enabled": False,
            "false_negative_cost": settings.prediction_false_negative_cost,
            "false_positive_cost": settings.prediction_false_positive_cost,
        },
        "aggregate": {
            name: {
                "mean": round(float(np.mean([item[name] for item in selected])), 6),
                "minimum": round(float(np.min([item[name] for item in selected])), 6),
                "maximum": round(float(np.max([item[name] for item in selected])), 6),
            }
            for name in ("roc_auc", "brier_score", "expected_calibration_error", "sensitivity", "specificity", "precision")
        },
        "iterations": iterations,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", default="271,389,577")
    parser.add_argument("--cases", type=int, default=48)
    parser.add_argument("--days", type=int, default=365)
    args = parser.parse_args()
    seeds = tuple(int(value.strip()) for value in args.seeds.split(",") if value.strip())
    print(json.dumps(run_multiseed(seeds, args.cases, args.days), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

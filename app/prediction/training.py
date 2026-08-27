from __future__ import annotations

from datetime import date, timedelta
from dataclasses import dataclass
import json
from pathlib import Path
import random
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from sklearn.metrics import accuracy_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

from app.models import Case, DataOrigin, DysregulationEvent, DysregulationTriggerReport
from app.services.feature_builder import FeatureBuilder
from app.prediction.risk_model import FEATURE_NAMES, TAG_FEATURES, LogisticRiskModel, save_model
from app.services.tag_quality import summarize_tag_quality
from app.services.timezone import local_date


VALID_SOURCES = {"SYNTHETIC", "REAL", "COMBINED"}


@dataclass(frozen=True)
class TrainingExample:
    case_id: str
    cutoff: date
    features: dict
    label: int


def _cases(db: Session, source: str):
    if source not in VALID_SOURCES: raise ValueError(f"training_source inválido: {source}")
    query = select(Case).options(
        selectinload(Case.daily_followups),
        selectinload(Case.sessions),
        selectinload(Case.dysregulation_events)
        .selectinload(DysregulationEvent.trigger_report)
        .selectinload(DysregulationTriggerReport.tags),
    ).order_by(Case.id_caso)
    if source == "SYNTHETIC": query = query.where(Case.data_origin == DataOrigin.SYNTHETIC)
    elif source == "REAL": query = query.where(Case.data_origin == DataOrigin.REAL)
    return db.scalars(query).all()


def build_training_examples(db: Session, source: str, builder: FeatureBuilder | None = None) -> list[TrainingExample]:
    builder = builder or FeatureBuilder()
    examples = []
    for case in _cases(db, source):
        observed_days = {record.fecha for record in case.daily_followups}
        event_days = {local_date(event.fecha_hora) for event in case.dysregulation_events}
        for cutoff in sorted(observed_days):
            # A label is only created when D+1 is an observed historical day.
            if cutoff + timedelta(days=1) not in observed_days: continue
            examples.append(TrainingExample(
                case.id_caso,
                cutoff,
                builder.build(case, cutoff)["features"],
                int(cutoff + timedelta(days=1) in event_days),
            ))
    return examples


def build_training_set(db: Session, source: str, builder: FeatureBuilder | None = None):
    examples = build_training_examples(db, source, builder)
    return [item.features for item in examples], [item.label for item in examples]


def _split_by_case(examples: list[TrainingExample], seed: int, fraction: float) -> tuple[list[TrainingExample], list[TrainingExample]]:
    case_ids = sorted({item.case_id for item in examples})
    if len(case_ids) < 2:
        return examples, []
    calibration_size = min(len(case_ids) - 1, max(1, round(len(case_ids) * fraction)))
    shuffled = list(case_ids)
    random.Random(seed).shuffle(shuffled)
    for offset in range(len(shuffled)):
        rotated = shuffled[offset:] + shuffled[:offset]
        calibration_ids = set(rotated[:calibration_size])
        development = [item for item in examples if item.case_id not in calibration_ids]
        calibration = [item for item in examples if item.case_id in calibration_ids]
        if len({item.label for item in development}) == 2 and len({item.label for item in calibration}) == 2:
            return development, calibration
    return examples, []


def _calibration_metrics(model: LogisticRiskModel, examples: list[TrainingExample]) -> dict:
    if not examples or len({item.label for item in examples}) < 2:
        return {"examples": len(examples), "positives": sum(item.label for item in examples), "calibrated": False}
    labels = [item.label for item in examples]
    raw = [model.predict_raw_probability(item.features) for item in examples]
    calibrated = [model.predict_probability(item.features) for item in examples]
    return {
        "examples": len(examples),
        "positives": sum(labels),
        "calibrated": getattr(model, "calibrator", None) is not None,
        "raw_brier_score": round(float(brier_score_loss(labels, raw)), 6),
        "calibrated_brier_score": round(float(brier_score_loss(labels, calibrated)), 6),
        "raw_roc_auc": round(float(roc_auc_score(labels, raw)), 6),
        "calibrated_roc_auc": round(float(roc_auc_score(labels, calibrated)), 6),
    }


def optimize_alert_threshold(labels: list[int], probabilities: list[float], false_negative_cost: float, false_positive_cost: float) -> dict:
    if not labels or len(set(labels)) < 2:
        return {"threshold": 0.5, "reason": "INSUFFICIENT_CALIBRATION_LABELS"}
    candidates = sorted({0.01, 0.5, 0.99, *(round(value, 4) for value in probabilities)})
    best = None
    for threshold in candidates:
        decisions = [int(value >= threshold) for value in probabilities]
        false_negatives = sum(target == 1 and prediction == 0 for target, prediction in zip(labels, decisions))
        false_positives = sum(target == 0 and prediction == 1 for target, prediction in zip(labels, decisions))
        true_positives = sum(target == 1 and prediction == 1 for target, prediction in zip(labels, decisions))
        true_negatives = sum(target == 0 and prediction == 0 for target, prediction in zip(labels, decisions))
        cost = false_negatives * false_negative_cost + false_positives * false_positive_cost
        candidate = (cost, false_negatives, false_positives, threshold, true_positives, true_negatives)
        if best is None or candidate < best:
            best = candidate
    cost, fn, fp, threshold, tp, tn = best
    return {
        "threshold": threshold,
        "reason": "MINIMUM_WEIGHTED_ERROR_COST",
        "false_negative_cost": false_negative_cost,
        "false_positive_cost": false_positive_cost,
        "weighted_cost": round(float(cost), 6),
        "sensitivity": round(tp / (tp + fn), 6) if tp + fn else None,
        "specificity": round(tn / (tn + fp), 6) if tn + fp else None,
        "false_negatives": fn,
        "false_positives": fp,
    }


def _without_tags(rows: list[dict]) -> list[dict]:
    result = []
    for row in rows:
        copy = dict(row)
        for feature in TAG_FEATURES:
            copy[feature] = None
            copy[f"{feature}_is_missing"] = True
        result.append(copy)
    return result


def _cross_validated_metrics(
    rows: list[dict],
    labels: list[int],
    groups: list[str],
    seed: int,
    include_tags: bool,
) -> dict:
    positive = sum(labels)
    negative = len(labels) - positive
    folds = min(3, len(set(groups)), positive, negative)
    if folds < 2:
        return {
            "folds": 0,
            "roc_auc": None,
            "accuracy": None,
            "case_overlap": None,
            "warning": "not_enough_cases_or_examples_per_class",
        }
    source_rows = rows if include_tags else _without_tags(rows)
    splitter = StratifiedGroupKFold(n_splits=folds, shuffle=True, random_state=seed)
    actual, predicted, probabilities = [], [], []
    overlap = 0
    for train_indexes, test_indexes in splitter.split(source_rows, labels, groups):
        overlap += len(
            {groups[index] for index in train_indexes}
            & {groups[index] for index in test_indexes}
        )
        model = LogisticRiskModel().fit(
            [source_rows[index] for index in train_indexes],
            [labels[index] for index in train_indexes],
        )
        for index in test_indexes:
            probability = model.predict_probability(source_rows[index])
            actual.append(labels[index])
            probabilities.append(probability)
            predicted.append(int(probability >= 0.5))
    return {
        "folds": folds,
        "roc_auc": round(float(roc_auc_score(actual, probabilities)), 6),
        "accuracy": round(float(accuracy_score(actual, predicted)), 6),
        "case_overlap": overlap,
        "warning": "small_positive_class" if positive < 20 else None,
    }


def train_model(db: Session, source: str = "SYNTHETIC", seed: int = 42, artifacts_dir: Path = Path("artifacts")) -> dict:
    from app.core.config import settings
    from app.services.training_data_audit import audit_training_data

    examples = build_training_examples(db, source)
    rows = [item.features for item in examples]
    labels = [item.label for item in examples]
    if not rows: raise ValueError(f"No hay ejemplos de entrenamiento para source={source}")
    development, calibration = _split_by_case(examples, seed, settings.model_calibration_fraction)
    model = LogisticRiskModel()
    model.pipeline.named_steps["classifier"].set_params(random_state=seed)
    model.fit([item.features for item in development], [item.label for item in development])
    calibration_labels = [item.label for item in calibration]
    calibration_positives = sum(calibration_labels)
    calibration_negatives = len(calibration_labels) - calibration_positives
    calibration_eligible = (
        calibration_positives >= settings.model_min_calibration_positives
        and calibration_negatives >= settings.model_min_calibration_negatives
    )
    calibration_applied = calibration_eligible and model.calibrate(
        [item.features for item in calibration], calibration_labels
    )
    bootstrap_count = model.fit_bootstrap(
        [item.features for item in development],
        [item.label for item in development],
        [item.case_id for item in development],
        settings.model_bootstrap_estimators,
        seed,
    )
    calibration_probabilities = [model.predict_probability(item.features) for item in calibration]
    if calibration_eligible:
        threshold = optimize_alert_threshold(
            calibration_labels,
            calibration_probabilities,
            settings.prediction_false_negative_cost,
            settings.prediction_false_positive_cost,
        )
        threshold["reliable"] = True
    else:
        threshold = {
            "threshold": 0.5,
            "reason": "INSUFFICIENT_HELD_OUT_LABELS",
            "reliable": False,
            "false_negative_cost": settings.prediction_false_negative_cost,
            "false_positive_cost": settings.prediction_false_positive_cost,
            "required_positives": settings.model_min_calibration_positives,
            "required_negatives": settings.model_min_calibration_negatives,
            "observed_positives": calibration_positives,
            "observed_negatives": calibration_negatives,
        }
    version = "logistic-risk-v4-statistical"
    tag_rows = sum(
        any(row.get(feature) not in (None, "__MISSING__", 0, False) for feature in TAG_FEATURES)
        for row in rows
    )
    tag_quality = summarize_tag_quality(db)
    metadata = {
        "version": version,
        "training_date": date.today().isoformat(),
        "training_source": source,
        "number_examples": len(labels),
        "positive_examples": sum(labels),
        "features": list(FEATURE_NAMES),
        "tag_features": list(TAG_FEATURES),
        "tag_rows": tag_rows,
        "tag_row_coverage": round(tag_rows / len(rows), 6),
        "tag_quality": tag_quality,
        "case_split": {
            "development_cases": len({item.case_id for item in development}),
            "calibration_cases": len({item.case_id for item in calibration}),
            "overlap": len({item.case_id for item in development} & {item.case_id for item in calibration}),
        },
        "calibration": {
            **_calibration_metrics(model, calibration),
            "applied": calibration_applied,
            "eligible": calibration_eligible,
            "required_positives": settings.model_min_calibration_positives,
            "required_negatives": settings.model_min_calibration_negatives,
            "reason": None if calibration_eligible else "INSUFFICIENT_HELD_OUT_LABELS",
        },
        "bootstrap_estimators": bootstrap_count,
        "alert_threshold": threshold,
        "training_data_audit": audit_training_data(db, source),
        "validation": {
            "with_tags": _cross_validated_metrics(
                rows, labels, [item.case_id for item in examples], seed, True
            ),
            "without_tags": _cross_validated_metrics(
                rows, labels, [item.case_id for item in examples], seed, False
            ),
        },
        "seed": seed,
        "clinical_validation": False,
    }
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    save_model(model, artifacts_dir / "model.joblib")
    (artifacts_dir / "model_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata

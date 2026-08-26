from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder


FEATURE_NAMES = (
    "sleep_quality_latest", "wake_state_latest", "regulation_latest",
    "gastrointestinal_latest", "medication_adherence_latest",
    "latest_session_initial_alert", "latest_session_final_alert",
    "days_since_last_dysregulation", "dysregulations_last_3_days",
    "regulation_trend_3_days", "sensory_profile", "profile_signal_match",
    "sleep_quality_latest_is_missing", "wake_state_latest_is_missing",
    "regulation_latest_is_missing", "gastrointestinal_latest_is_missing",
    "medication_adherence_latest_is_missing", "latest_session_initial_alert_is_missing",
    "latest_session_final_alert_is_missing", "days_since_last_dysregulation_is_missing",
    "dysregulations_last_3_days_is_missing", "regulation_trend_3_days_is_missing",
    "sensory_profile_is_missing", "profile_signal_match_is_missing",
    "historical_trigger_noise_count", "historical_trigger_transition_count",
    "historical_trigger_auditory_count", "sensory_trigger_history_match",
    "historical_trigger_noise_count_is_missing", "historical_trigger_transition_count_is_missing",
    "historical_trigger_auditory_count_is_missing", "sensory_trigger_history_match_is_missing",
)

TAG_FEATURES = (
    "historical_trigger_noise_count",
    "historical_trigger_transition_count",
    "historical_trigger_auditory_count",
    "sensory_trigger_history_match",
)


def _row(features: dict) -> dict:
    # The model receives only the explicit, interpretable feature contract.
    return {name: str(features.get(name, "__MISSING__")) for name in FEATURE_NAMES}


def _frame(features: dict, feature_names: tuple[str, ...] = FEATURE_NAMES) -> pd.DataFrame:
    return pd.DataFrame(
        [{name: str(features.get(name, "__MISSING__")) for name in feature_names}],
        columns=feature_names,
    )


@runtime_checkable
class RiskModel(Protocol):
    feature_names: tuple[str, ...]

    def fit(self, rows: list[dict], labels: list[int]) -> "RiskModel": ...
    def predict_probability(self, features: dict) -> float: ...


class LogisticRiskModel:
    feature_names = FEATURE_NAMES

    def __init__(self):
        self.pipeline = self._new_pipeline(42)
        self.calibrator = None
        self.bootstrap_pipelines: list[Pipeline] = []

    @staticmethod
    def _new_pipeline(seed: int) -> Pipeline:
        return Pipeline([
            ("one_hot", OneHotEncoder(handle_unknown="ignore")),
            ("classifier", LogisticRegression(class_weight="balanced", max_iter=1000, random_state=seed)),
        ])

    def fit(self, rows: list[dict], labels: list[int]) -> "LogisticRiskModel":
        if len(set(labels)) < 2:
            raise ValueError("El entrenamiento necesita ejemplos positivos y negativos")
        self.pipeline.fit(pd.DataFrame([_row(row) for row in rows], columns=FEATURE_NAMES), labels)
        return self

    @staticmethod
    def _pipeline_probability(pipeline: Pipeline, features: dict) -> float:
        fitted_names = tuple(getattr(pipeline.named_steps["one_hot"], "feature_names_in_", FEATURE_NAMES))
        probabilities = pipeline.predict_proba(_frame(features, fitted_names))[0]
        positive_index = list(pipeline.named_steps["classifier"].classes_).index(1)
        return float(probabilities[positive_index])

    def predict_raw_probability(self, features: dict) -> float:
        return self._pipeline_probability(self.pipeline, features)

    def calibrate(self, rows: list[dict], labels: list[int]) -> bool:
        if not rows or len(set(labels)) < 2:
            self.calibrator = None
            return False
        raw = np.asarray([self.predict_raw_probability(row) for row in rows], dtype=float)
        raw = np.clip(raw, 1e-6, 1 - 1e-6)
        logits = np.log(raw / (1 - raw)).reshape(-1, 1)
        self.calibrator = LogisticRegression(max_iter=1000, random_state=42).fit(logits, labels)
        return True

    def _calibrated(self, probability: float) -> float:
        calibrator = getattr(self, "calibrator", None)
        if calibrator is None:
            return probability
        value = min(max(probability, 1e-6), 1 - 1e-6)
        logit = np.log(value / (1 - value))
        positive_index = list(calibrator.classes_).index(1)
        return float(calibrator.predict_proba([[logit]])[0][positive_index])

    def fit_bootstrap(
        self,
        rows: list[dict],
        labels: list[int],
        groups: list[str] | None = None,
        estimators: int = 20,
        seed: int = 42,
    ) -> int:
        self.bootstrap_pipelines = []
        if estimators <= 0 or len(rows) < 2:
            return 0
        rng = np.random.default_rng(seed)
        if groups:
            unique_groups = sorted(set(groups))
            indexes_by_group = {
                group: [index for index, value in enumerate(groups) if value == group]
                for group in unique_groups
            }
        for estimator_index in range(estimators):
            if groups:
                sampled_groups = rng.choice(unique_groups, size=len(unique_groups), replace=True)
                indexes = [index for group in sampled_groups for index in indexes_by_group[str(group)]]
            else:
                indexes = rng.integers(0, len(rows), size=len(rows)).tolist()
            sampled_labels = [labels[index] for index in indexes]
            if len(set(sampled_labels)) < 2:
                continue
            pipeline = self._new_pipeline(seed + estimator_index + 1)
            pipeline.fit(
                pd.DataFrame([_row(rows[index]) for index in indexes], columns=FEATURE_NAMES),
                sampled_labels,
            )
            self.bootstrap_pipelines.append(pipeline)
        return len(self.bootstrap_pipelines)

    def predict_distribution(self, features: dict) -> list[float]:
        pipelines = getattr(self, "bootstrap_pipelines", [])
        if not pipelines:
            return [self.predict_probability(features)]
        return [self._calibrated(self._pipeline_probability(pipeline, features)) for pipeline in pipelines]

    def predict_interval(self, features: dict, level: float = 0.95) -> tuple[float, float]:
        probabilities = self.predict_distribution(features)
        if len(probabilities) < 2:
            probability = probabilities[0]
            return probability, probability
        tail = (1 - level) / 2
        return float(np.quantile(probabilities, tail)), float(np.quantile(probabilities, 1 - tail))

    def predict_probability(self, features: dict) -> float:
        return self._calibrated(self.predict_raw_probability(features))


class RuleBasedRiskModel:
    """Transparent fallback/baseline; not the primary predictive model."""

    feature_names = FEATURE_NAMES

    def fit(self, rows: list[dict], labels: list[int]) -> "RuleBasedRiskModel":
        return self

    def predict_probability(self, features: dict) -> float:
        score = 0.15
        if features.get("regulation_latest") in {"Desregulación Frecuente", "Alto Riesgo de Desregulación"}: score += 0.30
        if features.get("sleep_quality_latest") in {"Interrumpido", "Dificultad de Conciliación"}: score += 0.20
        if features.get("wake_state_latest") == "Irritable/Llorando": score += 0.15
        if isinstance(features.get("dysregulations_last_3_days"), int): score += min(0.25, features["dysregulations_last_3_days"] * 0.10)
        trigger_count = sum(
            int(features.get(name, 0) or 0)
            for name in (
                "historical_trigger_noise_count",
                "historical_trigger_transition_count",
                "historical_trigger_auditory_count",
            )
        )
        score += min(0.15, trigger_count * 0.03)
        return min(score, 0.99)


def save_model(model: RiskModel, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)


def load_model(path: Path) -> RiskModel:
    if not path.is_file():
        raise FileNotFoundError(f"No existe el artefacto del modelo: {path}")
    model = joblib.load(path)
    if not isinstance(model, RiskModel):
        raise TypeError("El artefacto no implementa RiskModel")
    return model

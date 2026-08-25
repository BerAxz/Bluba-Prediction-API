from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

import joblib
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
)


def _row(features: dict) -> dict:
    # The model receives only the explicit, interpretable feature contract.
    return {name: str(features.get(name, "__MISSING__")) for name in FEATURE_NAMES}


@runtime_checkable
class RiskModel(Protocol):
    feature_names: tuple[str, ...]

    def fit(self, rows: list[dict], labels: list[int]) -> "RiskModel": ...
    def predict_probability(self, features: dict) -> float: ...


class LogisticRiskModel:
    feature_names = FEATURE_NAMES

    def __init__(self):
        self.pipeline = Pipeline([
            ("one_hot", OneHotEncoder(handle_unknown="ignore")),
            ("classifier", LogisticRegression(class_weight="balanced", max_iter=1000, random_state=42)),
        ])

    def fit(self, rows: list[dict], labels: list[int]) -> "LogisticRiskModel":
        if len(set(labels)) < 2:
            raise ValueError("El entrenamiento necesita ejemplos positivos y negativos")
        self.pipeline.fit(pd.DataFrame([_row(row) for row in rows], columns=FEATURE_NAMES), labels)
        return self

    def predict_probability(self, features: dict) -> float:
        frame = pd.DataFrame([_row(features)], columns=FEATURE_NAMES)
        probabilities = self.pipeline.predict_proba(frame)[0]
        positive_index = list(self.pipeline.named_steps["classifier"].classes_).index(1)
        return float(probabilities[positive_index])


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

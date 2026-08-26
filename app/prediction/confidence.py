from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math

from app.models import Case
from app.prediction.explanation import PredictionExplanationService
from app.prediction.risk_model import FEATURE_NAMES, LogisticRiskModel
from app.core.config import settings


@dataclass
class ConfidenceResult:
    confidence: float
    data_coverage: float
    recency: float
    history_depth: float
    missing_features: list[dict]

    @property
    def weighted_coverage(self) -> float:
        """Backward-compatible name for data coverage."""
        return self.data_coverage

    @property
    def components(self) -> dict[str, float]:
        return {"data_coverage": self.data_coverage, "recency": self.recency, "history_depth": self.history_depth}


class ConfidenceService:
    """Measures input quality; it is intentionally independent from risk probability."""

    GROUP_FEATURES = {
        "sleep": ("sleep_quality_latest",),
        "wake": ("wake_state_latest",),
        "regulation": ("regulation_latest", "regulation_trend_3_days"),
        "session_alert": ("latest_session_initial_alert", "latest_session_final_alert"),
        "recent_dysregulation": ("days_since_last_dysregulation", "dysregulations_last_3_days"),
        "gastrointestinal": ("gastrointestinal_latest",),
        "medication": ("medication_adherence_latest",),
        "sensory_profile": ("sensory_profile", "profile_signal_match"),
    }

    def _model_group_importance(self, model: LogisticRiskModel) -> dict[str, float]:
        encoder = model.pipeline.named_steps["one_hot"]
        coefficients = model.pipeline.named_steps["classifier"].coef_[0]
        feature_importance: dict[str, float] = {}
        offset = 0
        for feature, categories in zip(FEATURE_NAMES, encoder.categories_):
            conceptual = feature.removesuffix("_is_missing")
            feature_importance[conceptual] = feature_importance.get(conceptual, 0.0) + float(abs(coefficients[offset:offset + len(categories)]).sum())
            offset += len(categories)
        grouped = {group: sum(feature_importance.get(feature, 0.0) + feature_importance.get(f"{feature}_is_missing", 0.0) for feature in features) for group, features in self.GROUP_FEATURES.items()}
        total = sum(grouped.values()) or 1.0
        return {group: value / total for group, value in grouped.items()}

    def group_importance(self, model: LogisticRiskModel) -> dict[str, float]:
        base = settings.confidence_base_importance
        base_total = sum(base.values()) or 1.0
        normalized_base = {group: base.get(group, 0.0) / base_total for group in self.GROUP_FEATURES}
        derived = self._model_group_importance(model)
        combined = {group: 0.5 * normalized_base[group] + 0.5 * derived[group] for group in self.GROUP_FEATURES}
        total = sum(combined.values()) or 1.0
        return {group: value / total for group, value in combined.items()}

    def _available(self, features: dict, feature: str) -> bool:
        value = features.get(feature, "__MISSING__")
        return value not in (None, "__MISSING__") and features.get(f"{feature}_is_missing") is not True

    def _freshness(self, cutoff: date, latest: date | None) -> float:
        if latest is None:
            return 0.0
        return math.exp(-max((cutoff - latest).days, 0) / 30)

    def _source_dates(self, case: Case, cutoff: date) -> dict[str, date | None]:
        daily = [record for record in case.daily_followups if record.fecha <= cutoff]
        sessions = [record.fecha_sesion for record in case.sessions if record.fecha_sesion <= cutoff]
        events = [record.fecha_hora.date() for record in case.dysregulation_events if record.fecha_hora.date() <= cutoff]
        dates = {
            "sleep": max((record.fecha for record in daily if record.calidad_sueno not in (None, "")), default=None),
            "wake": max((record.fecha for record in daily if record.modo_despertar not in (None, "")), default=None),
            "regulation": max((record.fecha for record in daily if record.nivel_regulacion_general_dia not in (None, "")), default=None),
            "session_alert": max(sessions, default=None),
            "recent_dysregulation": max(events, default=None),
            "gastrointestinal": max((record.fecha for record in daily if record.estado_gastrointestinal not in (None, "")), default=None),
            "medication": max((record.fecha for record in daily if record.adherencia_medicacion not in (None, "")), default=None),
            "sensory_profile": cutoff,
        }
        adaptive_groups = {"sleep_quality": "sleep", "wake_state": "wake", "regulation": "regulation", "gastrointestinal": "gastrointestinal", "medication_adherence": "medication"}
        for response in getattr(case, "adaptive_responses", []):
            if response.recorded_at.date() <= cutoff and response.feature_name in adaptive_groups:
                group = adaptive_groups[response.feature_name]
                dates[group] = max(dates[group] or response.recorded_at.date(), response.recorded_at.date())
        return dates

    def calculate(self, model: LogisticRiskModel, case: Case, cutoff: date, features: dict) -> ConfidenceResult:
        importance = self.group_importance(model)
        group_features = self.GROUP_FEATURES
        coverage_by_group = {group: sum(self._available(features, feature) for feature in names) / len(names) for group, names in group_features.items()}
        data_coverage = sum(importance[group] * coverage for group, coverage in coverage_by_group.items())
        missing = []
        for group, names in group_features.items():
            absent = [feature.removesuffix("_latest") for feature in names if not self._available(features, feature)]
            if absent:
                penalty = importance[group] * (len(absent) / len(names))
                for feature in absent:
                    missing.append({"feature": feature, "coverage_penalty": round(penalty / len(absent), 6), "confidence_penalty": round(penalty / len(absent), 6), "reason": "MISSING_INPUT"})
        source_dates = self._source_dates(case, cutoff)
        recency = sum(importance[group] * self._freshness(cutoff, source_dates[group]) for group in importance)
        days = sum(1 for record in case.daily_followups if record.fecha <= cutoff)
        sessions = sum(1 for record in case.sessions if record.fecha_sesion <= cutoff)
        events = sum(1 for record in case.dysregulation_events if record.fecha_hora.date() <= cutoff)
        history_depth = 0.60 * min(1.0, days / 30.0) + 0.20 * min(1.0, sessions / 10.0) + 0.20 * min(1.0, events / 10.0)
        confidence = settings.confidence_data_coverage_weight * data_coverage + settings.confidence_recency_weight * recency + settings.confidence_history_depth_weight * history_depth
        return ConfidenceResult(round(max(0.0, min(1.0, confidence)), 6), round(data_coverage, 6), round(recency, 6), round(history_depth, 6), sorted(missing, key=lambda item: (-item["coverage_penalty"], item["feature"])))

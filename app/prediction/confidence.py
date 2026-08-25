from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math

from app.models import Case
from app.prediction.explanation import PredictionExplanationService
from app.prediction.risk_model import FEATURE_NAMES, LogisticRiskModel


@dataclass
class ConfidenceResult:
    confidence: float
    weighted_coverage: float
    recency: float
    history_depth: float
    missing_features: list[dict]


class ConfidenceService:
    """Measures input quality; it is intentionally independent from risk probability."""

    def _importance(self, model: LogisticRiskModel) -> dict[str, float]:
        encoder = model.pipeline.named_steps["one_hot"]
        coefficients = model.pipeline.named_steps["classifier"].coef_[0]
        grouped: dict[str, float] = {}
        offset = 0
        naming = PredictionExplanationService()
        for feature, categories in zip(FEATURE_NAMES, encoder.categories_):
            conceptual = naming._conceptual_name(feature)
            grouped[conceptual] = grouped.get(conceptual, 0.0) + float(abs(coefficients[offset:offset + len(categories)]).sum())
            offset += len(categories)
        return grouped

    def calculate(self, model: LogisticRiskModel, case: Case, cutoff: date, features: dict) -> ConfidenceResult:
        importance = self._importance(model)
        total_importance = sum(importance.values()) or 1.0
        missing = []
        base_features = [name for name in FEATURE_NAMES if not name.endswith("_is_missing")]
        missing_importance = 0.0
        for name in base_features:
            value = features.get(name, "__MISSING__")
            if value is None or value == "__MISSING__" or features.get(f"{name}_is_missing") is True:
                conceptual = PredictionExplanationService()._conceptual_name(name)
                penalty = (importance.get(conceptual, 0.0) + importance.get(conceptual + "_missingness", 0.0)) / total_importance
                missing_importance += penalty
                missing.append({"feature": conceptual, "confidence_penalty": round(penalty, 6), "reason": "MISSING_INPUT"})
        weighted_coverage = max(0.0, min(1.0, 1.0 - missing_importance))

        observed_dates = []
        for record in case.daily_followups:
            if record.fecha <= cutoff and any(getattr(record, field) not in (None, "") for field in ("calidad_sueno", "modo_despertar", "adherencia_medicacion", "estado_gastrointestinal", "nivel_regulacion_general_dia")):
                observed_dates.append(record.fecha)
        observed_dates.extend(record.fecha_sesion for record in case.sessions if record.fecha_sesion <= cutoff)
        observed_dates.extend(record.fecha_hora.date() for record in case.dysregulation_events if record.fecha_hora.date() <= cutoff)
        recency = math.exp(-(cutoff - max(observed_dates)).days / 30) if observed_dates else 0.0
        history_count = sum(1 for record in case.daily_followups if record.fecha <= cutoff)
        history_depth = min(1.0, history_count / 30.0)
        confidence = max(0.0, min(1.0, 0.5 * weighted_coverage + 0.3 * recency + 0.2 * history_depth))
        return ConfidenceResult(round(confidence, 6), round(weighted_coverage, 6), round(recency, 6), round(history_depth, 6), sorted(missing, key=lambda item: (-item["confidence_penalty"], item["feature"])))

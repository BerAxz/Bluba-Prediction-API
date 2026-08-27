from __future__ import annotations

from collections.abc import Iterable
from app.models import Prediction, PredictionFactor
from app.services.timezone import as_utc


FEATURE_LABELS = {
    "sleep_quality": "Calidad del sueño",
    "wake_state": "Modo de despertar",
    "regulation": "Regulación general",
    "gastrointestinal": "Estado gastrointestinal",
    "medication_adherence": "Adherencia a la medicación",
    "latest_session_initial_alert": "Alerta inicial de sesión",
    "latest_session_final_alert": "Alerta final de sesión",
    "days_since_last_dysregulation": "Desregulación reciente",
    "dysregulations_last_3_days": "Desregulaciones recientes",
    "regulation_trend_3_days": "Tendencia de regulación",
    "sensory_profile": "Perfil sensorial",
    "profile_signal_match": "Coincidencia con el perfil sensorial",
    "historical_trigger_noise_count": "Detonantes históricos por ruido",
    "historical_trigger_transition_count": "Detonantes históricos por transición",
    "historical_trigger_auditory_count": "Detonantes históricos auditivos",
    "sensory_trigger_history_match": "Coincidencia entre perfil sensorial y detonantes históricos",
}


def feature_label(feature: str) -> str:
    if feature.endswith("_missingness"):
        base = feature.removesuffix("_missingness")
        return f"{FEATURE_LABELS.get(base, base.replace('_', ' ').capitalize())} (información faltante)"
    return FEATURE_LABELS.get(feature, feature.replace("_", " ").capitalize())


def _signed_contribution(factor: PredictionFactor | None) -> float:
    if factor is None:
        return 0.0
    value = float(factor.relative_contribution)
    return value if factor.direction == "INCREASE" else -value


class RiskChangeExplanationService:
    def compare(self, previous: Prediction | None, current: Prediction) -> dict:
        current_snapshot = self._snapshot(current)
        if previous is None:
            return {
                "comparison_supported": False,
                "reason": "NO_PREVIOUS_PREDICTION",
                "current_prediction": current_snapshot,
                "risk_change": {"direction": "STABLE", "delta_probability_points": 0.0},
                "main_changes": [],
            }
        if previous.model_version != current.model_version:
            return {
                "comparison_supported": False,
                "reason": "MODEL_VERSION_CHANGED",
                "previous_prediction": self._snapshot(previous),
                "current_prediction": current_snapshot,
                "risk_change": self._risk_change(previous, current),
                "main_changes": [],
            }
        return {
            "comparison_supported": True,
            "previous_prediction": self._snapshot(previous),
            "current_prediction": current_snapshot,
            "risk_change": self._risk_change(previous, current),
            "main_changes": self._changes(previous.factors, current.factors),
        }

    def _snapshot(self, prediction: Prediction) -> dict:
        return {
            "id": prediction.id,
            "risk_probability": float(prediction.risk_probability),
            "confidence": float(prediction.confidence),
            "created_at": as_utc(prediction.prediction_time),
            "model_version": prediction.model_version,
        }

    def _risk_change(self, previous: Prediction, current: Prediction) -> dict:
        delta = float(current.risk_probability) - float(previous.risk_probability)
        if abs(delta) < 0.0001:
            direction = "STABLE"
        elif delta > 0:
            direction = "INCREASE"
        else:
            direction = "DECREASE"
        return {
            "direction": direction,
            "delta_probability_points": round(delta * 100, 2),
        }

    def _changes(self, previous: Iterable[PredictionFactor], current: Iterable[PredictionFactor]) -> list[dict]:
        previous_by_feature = {item.feature: item for item in previous}
        current_by_feature = {item.feature: item for item in current}
        candidates = []
        for feature in sorted(set(previous_by_feature) | set(current_by_feature)):
            old = previous_by_feature.get(feature)
            new = current_by_feature.get(feature)
            old_value = old.value if old else None
            new_value = new.value if new else None
            delta = _signed_contribution(new) - _signed_contribution(old)
            # Relative contributions are normalized independently for each
            # prediction. A feature can therefore receive a different share
            # even when its actual value did not change. The change endpoint
            # must explain observed feature changes, not normalization noise.
            if old_value == new_value:
                continue
            candidates.append({
                "feature": feature,
                "label": feature_label(feature),
                "previous_value": old_value,
                "current_value": new_value,
                "direction": "INCREASE" if delta > 0 else ("DECREASE" if delta < 0 else "STABLE"),
                "_weight": abs(delta) or 0.000001,
            })
        total = sum(item["_weight"] for item in candidates) or 1.0
        for item in candidates:
            item["relative_change_contribution"] = round(item.pop("_weight") / total, 6)
        return sorted(candidates, key=lambda item: (-item["relative_change_contribution"], item["feature"]))

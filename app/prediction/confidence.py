from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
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
    model_stability: float
    effective_sample_size: float
    interval_lower: float
    interval_upper: float
    missing_features: list[dict]

    @property
    def weighted_coverage(self) -> float:
        """Backward-compatible name for data coverage."""
        return self.data_coverage

    @property
    def components(self) -> dict[str, float]:
        return {
            "data_coverage": self.data_coverage,
            "recency": self.recency,
            "history_depth": self.history_depth,
            "model_stability": self.model_stability,
            "effective_sample_size": self.effective_sample_size,
        }

    @property
    def probability_interval(self) -> dict[str, float]:
        return {"lower": self.interval_lower, "upper": self.interval_upper, "level": 0.95}


class ConfidenceService:
    """Estimates evidence quality separately from the predicted risk level."""

    GROUP_FEATURES = {
        "sleep": ("sleep_quality_latest",),
        "wake": ("wake_state_latest",),
        "regulation": ("regulation_latest", "regulation_trend_3_days"),
        "session_alert": ("latest_session_initial_alert", "latest_session_final_alert"),
        "recent_dysregulation": ("days_since_last_dysregulation", "dysregulations_last_3_days"),
        "gastrointestinal": ("gastrointestinal_latest",),
        "medication": ("medication_adherence_latest",),
        "sensory_profile": ("sensory_profile", "profile_signal_match"),
        "trigger_history": (
            "historical_trigger_noise_count",
            "historical_trigger_transition_count",
            "historical_trigger_auditory_count",
            "sensory_trigger_history_match",
        ),
    }

    def _model_group_importance(self, model: LogisticRiskModel) -> dict[str, float]:
        encoder = model.pipeline.named_steps["one_hot"]
        coefficients = model.pipeline.named_steps["classifier"].coef_[0]
        model_features = tuple(getattr(encoder, "feature_names_in_", FEATURE_NAMES))
        feature_importance: dict[str, float] = {}
        offset = 0
        for feature, categories in zip(model_features, encoder.categories_):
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

    def _source_dates(self, case: Case, cutoff: date | datetime) -> dict[str, date | None]:
        cutoff_date = cutoff.date() if isinstance(cutoff, datetime) else cutoff
        cutoff_datetime = cutoff.astimezone(UTC).replace(tzinfo=None) if isinstance(cutoff, datetime) and cutoff.tzinfo else cutoff
        if isinstance(cutoff_datetime, date) and not isinstance(cutoff_datetime, datetime):
            cutoff_datetime = datetime.combine(cutoff_datetime, time.max)
        daily = [record for record in case.daily_followups if record.fecha <= cutoff_date]
        sessions = [record.fecha_sesion for record in case.sessions if record.fecha_sesion <= cutoff_date]
        events = [record.fecha_hora.date() for record in case.dysregulation_events if record.fecha_hora <= cutoff_datetime]
        dates = {
            "sleep": max((record.fecha for record in daily if record.calidad_sueno not in (None, "")), default=None),
            "wake": max((record.fecha for record in daily if record.modo_despertar not in (None, "")), default=None),
            "regulation": max((record.fecha for record in daily if record.nivel_regulacion_general_dia not in (None, "")), default=None),
            "session_alert": max(sessions, default=None),
            "recent_dysregulation": max(events, default=None),
            "gastrointestinal": max((record.fecha for record in daily if record.estado_gastrointestinal not in (None, "")), default=None),
            "medication": max((record.fecha for record in daily if record.adherencia_medicacion not in (None, "")), default=None),
            "sensory_profile": cutoff_date,
            "trigger_history": max(
                (
                    event.fecha_hora.date()
                    for event in case.dysregulation_events
                    if event.fecha_hora <= cutoff_datetime
                    and (
                        getattr(event, "trigger_report", None) is None
                        or event.trigger_report.recorded_at <= cutoff_datetime
                    )
                ),
                default=None,
            ),
        }
        adaptive_groups = {"sleep_quality": "sleep", "wake_state": "wake", "regulation": "regulation", "gastrointestinal": "gastrointestinal", "medication_adherence": "medication"}
        for response in getattr(case, "adaptive_responses", []):
            if response.recorded_at <= cutoff_datetime and response.feature_name in adaptive_groups:
                group = adaptive_groups[response.feature_name]
                dates[group] = max(dates[group] or response.recorded_at.date(), response.recorded_at.date())
        return dates

    def _effective_sample_size(self, case: Case, cutoff: date | datetime) -> float:
        cutoff_date = cutoff.date() if isinstance(cutoff, datetime) else cutoff
        cutoff_datetime = cutoff.astimezone(UTC).replace(tzinfo=None) if isinstance(cutoff, datetime) and cutoff.tzinfo else cutoff
        if isinstance(cutoff_datetime, date) and not isinstance(cutoff_datetime, datetime):
            cutoff_datetime = datetime.combine(cutoff_datetime, time.max)
        decay = math.log(2) / max(settings.confidence_history_half_life_days, 1.0)
        total = 0.0
        daily_fields = (
            "calidad_sueno", "modo_despertar", "adherencia_medicacion",
            "estado_gastrointestinal", "nivel_regulacion_general_dia",
        )
        for record in case.daily_followups:
            if record.fecha > cutoff_date:
                continue
            coverage = sum(getattr(record, field) not in (None, "") for field in daily_fields) / len(daily_fields)
            total += coverage * math.exp(-decay * max((cutoff_date - record.fecha).days, 0))
        for session in case.sessions:
            if session.fecha_sesion <= cutoff_date:
                total += 0.5 * math.exp(-decay * max((cutoff_date - session.fecha_sesion).days, 0))
        for event in case.dysregulation_events:
            if event.fecha_hora <= cutoff_datetime:
                total += 0.75 * math.exp(-decay * max((cutoff_date - event.fecha_hora.date()).days, 0))
        for response in getattr(case, "adaptive_responses", []):
            if response.recorded_at <= cutoff_datetime:
                total += 0.25 * math.exp(-decay * max((cutoff_date - response.recorded_at.date()).days, 0))
        return total

    def calculate(self, model: LogisticRiskModel, case: Case, cutoff: date | datetime, features: dict, risk_probability: float | None = None) -> ConfidenceResult:
        cutoff_date = cutoff.date() if isinstance(cutoff, datetime) else cutoff
        cutoff_datetime = cutoff.astimezone(UTC).replace(tzinfo=None) if isinstance(cutoff, datetime) and cutoff.tzinfo else cutoff
        if isinstance(cutoff_datetime, date) and not isinstance(cutoff_datetime, datetime):
            cutoff_datetime = datetime.combine(cutoff_datetime, time.max)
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
        recency = sum(importance[group] * self._freshness(cutoff_date, source_dates[group]) for group in importance)
        effective_sample_size = self._effective_sample_size(case, cutoff)
        history_depth = 1 - math.exp(-effective_sample_size / max(settings.confidence_history_reference_size, 1.0))
        probability = model.predict_probability(features) if risk_probability is None else risk_probability
        distribution = model.predict_distribution(features)
        if len(distribution) >= 2:
            model_lower, model_upper = model.predict_interval(features)
            model_stability = 1 - min(1.0, model_upper - model_lower)
            model_mean = sum(distribution) / len(distribution)
            model_variance = sum((value - model_mean) ** 2 for value in distribution) / (len(distribution) - 1)
        else:
            # Without repeated child-level fits, stability is unknown and must
            # not be interpreted as a zero-width/perfect estimate.
            model_stability = 0.0
            model_variance = 0.0
        # Approximate 95% interval: child-cluster bootstrap model variance plus
        # recency-weighted longitudinal evidence variance. The latter shrinks
        # with effective observations, not merely with elapsed calendar time.
        evidence_variance = max(probability * (1 - probability), 0.01) / max(effective_sample_size, 2.0)
        margin = 1.96 * math.sqrt(model_variance + evidence_variance)
        lower, upper = max(0.0, probability - margin), min(1.0, probability + margin)
        weights = (
            settings.confidence_data_coverage_weight,
            settings.confidence_recency_weight,
            settings.confidence_history_depth_weight,
            settings.confidence_model_stability_weight,
        )
        total_weight = sum(weights) or 1.0
        confidence = (
            weights[0] * data_coverage
            + weights[1] * recency
            + weights[2] * history_depth
            + weights[3] * model_stability
        ) / total_weight
        return ConfidenceResult(
            confidence=round(max(0.0, min(1.0, confidence)), 6),
            data_coverage=round(data_coverage, 6),
            recency=round(recency, 6),
            history_depth=round(history_depth, 6),
            model_stability=round(model_stability, 6),
            effective_sample_size=round(effective_sample_size, 6),
            interval_lower=round(max(0.0, lower), 6),
            interval_upper=round(min(1.0, upper), 6),
            missing_features=sorted(missing, key=lambda item: (-item["coverage_penalty"], item["feature"])),
        )

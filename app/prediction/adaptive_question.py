from __future__ import annotations

from datetime import date

from app.models import Case
from app.prediction.confidence import ConfidenceService
from app.prediction.risk_model import LogisticRiskModel
from app.nlp.services import QuestionGenerator, question_generator
from app.services.adaptive_catalog import ADAPTIVE_OPTIONS, options_payload


class AdaptiveQuestionService:
    QUESTIONS = {
        "sleep_quality": "¿Cómo durmió anoche?",
        "wake_state": "¿Cómo se encontraba al despertar?",
        "regulation": "¿Cómo ha estado su regulación durante el día?",
        "gastrointestinal": "¿Ha presentado alguna molestia gastrointestinal?",
        "medication_adherence": "¿Se mantuvo la medicación habitual?",
    }
    SOURCE_FIELDS = {
        "sleep_quality": "calidad_sueno",
        "wake_state": "modo_despertar",
        "regulation": "nivel_regulacion_general_dia",
        "gastrointestinal": "estado_gastrointestinal",
        "medication_adherence": "adherencia_medicacion",
    }
    FEATURE_NAMES = {
        "sleep_quality": "sleep_quality_latest",
        "wake_state": "wake_state_latest",
        "regulation": "regulation_latest",
        "gastrointestinal": "gastrointestinal_latest",
        "medication_adherence": "medication_adherence_latest",
    }
    # The risk range is calculated over exactly the values accepted by POST
    # /adaptive-responses, which prevents the UI and API from disagreeing.
    POSSIBLE_VALUES = {
        feature: tuple(option.label for option in options)
        for feature, options in ADAPTIVE_OPTIONS.items()
    }

    def _latest_date(self, case: Case, field: str, cutoff: date):
        dates = [
            record.fecha
            for record in case.daily_followups
            if record.fecha <= cutoff and getattr(record, field) not in (None, "")
        ]
        return max(dates) if dates else None

    def recommend(
        self,
        model: LogisticRiskModel,
        case: Case,
        cutoff: date,
        features: dict,
        generator: QuestionGenerator | None = None,
    ) -> dict:
        if not isinstance(model, LogisticRiskModel):
            return self._no_question()
        confidence_service = ConfidenceService()
        group_importance = confidence_service.group_importance(model)
        variable_groups = {
            "sleep_quality": "sleep",
            "wake_state": "wake",
            "regulation": "regulation",
            "gastrointestinal": "gastrointestinal",
            "medication_adherence": "medication",
        }
        candidates = []
        for variable, question in self.QUESTIONS.items():
            feature_name = self.FEATURE_NAMES[variable]
            latest = self._latest_date(case, self.SOURCE_FIELDS[variable], cutoff)
            if features.get(feature_name) in (None, "__MISSING__") or features.get(
                f"{feature_name}_is_missing"
            ) is True:
                reason_type = "missing"
            elif latest is not None and (cutoff - latest).days > 1:
                reason_type = "old"
            else:
                continue
            probabilities = []
            for value in self.POSSIBLE_VALUES[variable]:
                scenario = dict(features)
                scenario[feature_name] = value
                scenario[f"{feature_name}_is_missing"] = False
                probabilities.append(model.predict_probability(scenario))
            prediction_range = max(probabilities) - min(probabilities)
            coverage_penalty = next(
                (
                    item["coverage_penalty"]
                    for item in confidence_service.calculate(model, case, cutoff, features).missing_features
                    if item["feature"] == feature_name.removesuffix("_latest")
                ),
                0.0,
            )
            normalized_coverage_penalty = coverage_penalty / max(
                group_importance[variable_groups[variable]], 1e-12
            )
            information_value = 0.7 * prediction_range + 0.3 * normalized_coverage_penalty
            candidates.append(
                (
                    information_value,
                    variable,
                    question,
                    group_importance[variable_groups[variable]],
                    reason_type,
                    min(probabilities),
                    max(probabilities),
                    prediction_range,
                )
            )
        if not candidates:
            return self._no_question()
        (
            information_value,
            variable,
            question,
            importance,
            reason_type,
            minimum,
            maximum,
            prediction_range,
        ) = max(candidates, key=lambda item: (item[0], item[1]))
        generator = generator or question_generator()
        return {
            "needs_more_information": True,
            "feature": variable,
            "importance": round(importance, 6),
            "question": generator.generate(variable, question, {"signals": [variable]}),
            "reason": (
                "Es el dato faltante que más aumentaría la calidad de la estimación."
                if reason_type == "missing"
                else "Es el dato más antiguo de alto valor y actualizarlo mejoraría la calidad de la estimación."
            ),
            "question_id": f"{case.id_caso}:{variable}",
            "information_value": round(information_value, 6),
            "possible_risk_range": {"min": round(minimum, 6), "max": round(maximum, 6)},
            "prediction_range": round(prediction_range, 6),
            "options": options_payload(variable),
        }

    def _no_question(self) -> dict:
        return {
            "needs_more_information": False,
            "feature": None,
            "importance": 0.0,
            "question": None,
            "reason": None,
            "options": [],
        }

from __future__ import annotations

from datetime import date
from pathlib import Path

from app.models import Case
from app.prediction.confidence import ConfidenceService
from app.prediction.risk_model import LogisticRiskModel
from app.nlp.services import QuestionGenerator, question_generator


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
    HIGH_VALUE_THRESHOLD = 0.10
    SUFFICIENT_CONFIDENCE = 0.75

    def _latest_date(self, case: Case, field: str, cutoff: date):
        dates = [record.fecha for record in case.daily_followups if record.fecha <= cutoff and getattr(record, field) not in (None, "")]
        return max(dates) if dates else None

    def recommend(self, model: LogisticRiskModel, case: Case, cutoff: date, features: dict, generator: QuestionGenerator | None = None) -> dict:
        if not isinstance(model, LogisticRiskModel):
            return self._no_question()
        importances = ConfidenceService()._importance(model)
        template_importances = {}
        for variable in self.QUESTIONS:
            base = self.FEATURE_NAMES[variable].removesuffix("_latest")
            template_importances[variable] = importances.get(base, 0.0) + importances.get(base + "_missingness", 0.0)
        maximum = max(template_importances.values(), default=0.0) or 1.0
        candidates = []
        for variable, question in self.QUESTIONS.items():
            feature_name = self.FEATURE_NAMES[variable]
            latest = self._latest_date(case, self.SOURCE_FIELDS[variable], cutoff)
            if features.get(feature_name) in (None, "__MISSING__") or features.get(f"{feature_name}_is_missing") is True:
                missingness_penalty = 1.0
                recency_need = 1.0
                reason_type = "missing"
            elif latest is not None and (cutoff - latest).days > 1:
                age = (cutoff - latest).days
                missingness_penalty = min(1.0, 0.5 + age / 14)
                recency_need = min(1.0, age / 7)
                reason_type = "old"
            else:
                continue
            importance = template_importances[variable] / maximum
            information_value = importance * missingness_penalty * recency_need
            candidates.append((information_value, variable, question, importance, reason_type))
        if not candidates:
            return self._no_question()
        information_value, variable, question, importance, reason_type = max(candidates, key=lambda item: (item[0], item[1]))
        confidence = ConfidenceService().calculate(model, case, cutoff, features).confidence
        if information_value < self.HIGH_VALUE_THRESHOLD and confidence >= self.SUFFICIENT_CONFIDENCE:
            return self._no_question()
        generator = generator or question_generator()
        return {
            "needs_more_information": True,
            "feature": variable,
            "importance": round(importance, 6),
            "question": generator.generate(variable, question, {"signals": [variable]}),
            "reason": "Es el dato faltante que más aumentaría la calidad de la estimación." if reason_type == "missing" else "Es el dato más antiguo de alto valor y actualizarlo mejoraría la calidad de la estimación.",
        }

    def _no_question(self) -> dict:
        return {"needs_more_information": False, "feature": None, "importance": 0.0, "question": None, "reason": None}
